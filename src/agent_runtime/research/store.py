"""Immutable per-run sources and durable records of evidence exposed to the model."""

from collections.abc import Sequence
from pathlib import Path

from sqlalchemy import Column, MetaData, String, Table, Text, create_engine, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.engine import URL

from agent_runtime.research.models import Source


class SourceStore:
    def __init__(self, path: Path) -> None:
        self.engine = create_engine(URL.create("sqlite", database=str(path)))
        meta = MetaData()
        self.sources = Table(
            "research_sources",
            meta,
            Column("run_id", String, primary_key=True),
            Column("user_id", String, primary_key=True),
            Column("uri", String, primary_key=True),
            Column("snapshot", Text, nullable=False),
        )
        self.views = Table(
            "research_evidence_views",
            meta,
            Column("run_id", String, primary_key=True),
            Column("user_id", String, primary_key=True),
            Column("evidence_id", String, primary_key=True),
        )
        meta.create_all(self.engine)

    def close(self) -> None:
        self.engine.dispose()

    def list(self, run_id: str, user_id: str) -> tuple[Source, ...]:
        with self.engine.connect() as conn:
            rows: Sequence[str] = (
                conn.execute(
                    select(self.sources.c.snapshot).where(
                        self.sources.c.run_id == run_id,
                        self.sources.c.user_id == user_id,
                    )
                )
                .scalars()
                .all()
            )
        return tuple(Source.model_validate_json(row) for row in rows)

    def find(self, run_id: str, user_id: str, uri: str) -> Source | None:
        with self.engine.connect() as conn:
            raw = conn.execute(
                select(self.sources.c.snapshot).where(
                    self.sources.c.run_id == run_id,
                    self.sources.c.user_id == user_id,
                    self.sources.c.uri == uri,
                )
            ).scalar_one_or_none()
        return Source.model_validate_json(raw) if raw else None

    def put(self, run_id: str, user_id: str, uri: str, source: Source) -> Source:
        # First acquired snapshot wins. Replay cannot replace previously cited content.
        with self.engine.begin() as conn:
            conn.execute(
                insert(self.sources)
                .values(
                    run_id=run_id,
                    user_id=user_id,
                    uri=uri,
                    snapshot=source.model_dump_json(),
                )
                .on_conflict_do_nothing()
            )
        stored = self.find(run_id, user_id, uri)
        assert stored is not None
        return stored

    def mark_read(self, run_id: str, user_id: str, ids: tuple[str, ...]) -> None:
        with self.engine.begin() as conn:
            for evidence_id in ids:
                conn.execute(
                    insert(self.views)
                    .values(
                        run_id=run_id,
                        user_id=user_id,
                        evidence_id=evidence_id,
                    )
                    .on_conflict_do_nothing()
                )

    def read_ids(self, run_id: str, user_id: str) -> set[str]:
        with self.engine.connect() as conn:
            return set(
                conn.execute(
                    select(self.views.c.evidence_id).where(
                        self.views.c.run_id == run_id,
                        self.views.c.user_id == user_id,
                    )
                ).scalars()
            )
