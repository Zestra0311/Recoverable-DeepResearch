"""Atomic SQLite writes with tenant isolation and optimistic concurrency."""

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import Column, Integer, MetaData, String, Table, Text, create_engine, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.engine import URL

from agent_runtime.memory.models import MemoryCandidate, MemoryConflictError, MemoryRecord


class MemoryStore:
    def __init__(self, path: str | Path) -> None:
        self._engine = create_engine(URL.create("sqlite", database=str(path)))
        metadata = MetaData()
        self._table = Table(
            "memories",
            metadata,
            Column("user_id", String, primary_key=True),
            Column("key", String, primary_key=True),
            Column("version", Integer, nullable=False),
            Column("record", Text, nullable=False),
        )
        metadata.create_all(self._engine)

    def close(self) -> None:
        self._engine.dispose()

    def list(self, user_id: str) -> tuple[MemoryRecord, ...]:
        with self._engine.connect() as conn:
            rows: Sequence[str] = (
                conn.execute(
                    select(self._table.c.record)
                    .where(self._table.c.user_id == user_id)
                    .order_by(self._table.c.key)
                )
                .scalars()
                .all()
            )
        return tuple(MemoryRecord.model_validate_json(row) for row in rows)

    def get(self, user_id: str, key: str) -> MemoryRecord:
        with self._engine.connect() as conn:
            row = conn.execute(
                select(self._table.c.record).where(
                    self._table.c.user_id == user_id, self._table.c.key == key
                )
            ).scalar_one_or_none()
        if row is None:
            raise KeyError("Memory not found")
        return MemoryRecord.model_validate_json(row)

    def add(self, user_id: str, session_id: str, candidate: MemoryCandidate) -> MemoryRecord:
        if not user_id.strip() or not session_id.strip() or not candidate.durable:
            raise ValueError("Memory requires an owner, source session and durable information")
        now = datetime.now(UTC).isoformat()
        record = MemoryRecord(
            **candidate.model_dump(),
            memory_id=uuid4().hex,
            user_id=user_id,
            source_session_id=session_id,
            version=1,
            created_at=now,
            updated_at=now,
        )
        with self._engine.begin() as conn:
            conn.execute(
                insert(self._table)
                .values(
                    user_id=user_id, key=candidate.key, version=1, record=record.model_dump_json()
                )
                .on_conflict_do_nothing(index_elements=["user_id", "key"])
            )
            raw: str = conn.execute(
                select(self._table.c.record).where(
                    self._table.c.user_id == user_id, self._table.c.key == candidate.key
                )
            ).scalar_one()
            stored = MemoryRecord.model_validate_json(raw)
            if (stored.category, stored.content) != (candidate.category, candidate.content):
                raise MemoryConflictError("Different value for existing memory key")
            return stored

    def update(
        self,
        user_id: str,
        key: str,
        candidate: MemoryCandidate,
        *,
        expected_version: int,
        expected_memory_id: str,
        session_id: str,
    ) -> MemoryRecord:
        if candidate.key != key or not candidate.durable or not session_id.strip():
            raise ValueError("Update must preserve key and provide a durable source")
        old = self.get(user_id, key)
        if old.memory_id != expected_memory_id:
            raise MemoryConflictError("Memory was replaced; reload before resolving")
        record = MemoryRecord(
            **candidate.model_dump(),
            memory_id=old.memory_id,
            user_id=user_id,
            source_session_id=session_id,
            version=old.version + 1,
            created_at=old.created_at,
            updated_at=datetime.now(UTC).isoformat(),
        )
        with self._engine.begin() as conn:
            result = conn.execute(
                self._table.update()
                .where(
                    self._table.c.user_id == user_id,
                    self._table.c.key == key,
                    self._table.c.version == expected_version,
                    self._table.c.record == old.model_dump_json(),
                )
                .values(version=record.version, record=record.model_dump_json())
            )
            if result.rowcount != 1:
                raise MemoryConflictError("Memory changed; reload before resolving")
        return record

    def delete(
        self, user_id: str, key: str, *, expected_version: int, expected_memory_id: str
    ) -> None:
        old = self.get(user_id, key)
        if old.memory_id != expected_memory_id:
            raise MemoryConflictError("Memory was replaced; reload before deleting")
        with self._engine.begin() as conn:
            result = conn.execute(
                self._table.delete().where(
                    self._table.c.user_id == user_id,
                    self._table.c.key == key,
                    self._table.c.version == expected_version,
                    self._table.c.record == old.model_dump_json(),
                )
            )
            if result.rowcount != 1:
                raise MemoryConflictError("Memory missing or changed; reload before deleting")
