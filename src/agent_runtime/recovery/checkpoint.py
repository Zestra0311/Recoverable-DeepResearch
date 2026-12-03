"""One atomic snapshot per plan; CAS versions and explicit ownership fencing."""

from pathlib import Path
from uuid import uuid4

from sqlalchemy import Column, Integer, MetaData, String, Table, Text, create_engine, select, update
from sqlalchemy.engine import URL

from agent_runtime.planning.task import Checkpoint


class CheckpointConflict(RuntimeError):
    pass


class CheckpointStore:
    def __init__(self, path: str | Path) -> None:
        self.engine = create_engine(URL.create("sqlite", database=str(path)))
        metadata = MetaData()
        self.table = Table(
            "planning_checkpoints",
            metadata,
            Column("plan_id", String, primary_key=True),
            Column("user_id", String, nullable=False),
            Column("version", Integer, nullable=False),
            Column("owner", String),
            Column("snapshot", Text, nullable=False),
        )
        metadata.create_all(self.engine)

    def close(self) -> None:
        self.engine.dispose()

    def create(self, checkpoint: Checkpoint) -> None:
        if checkpoint.version != 0 or checkpoint.owner is not None:
            raise ValueError("Expected a new checkpoint")
        with self.engine.begin() as conn:
            conn.execute(
                self.table.insert().values(
                    plan_id=checkpoint.plan_id,
                    user_id=checkpoint.user_id,
                    version=0,
                    owner=None,
                    snapshot=checkpoint.model_dump_json(),
                )
            )

    def load(self, plan_id: str, user_id: str) -> Checkpoint:
        with self.engine.connect() as conn:
            raw = conn.execute(
                select(self.table.c.snapshot).where(
                    self.table.c.plan_id == plan_id,
                    self.table.c.user_id == user_id,
                )
            ).scalar_one_or_none()
        if raw is None:
            raise KeyError("Plan not found")
        return Checkpoint.model_validate_json(raw)

    def save(self, checkpoint: Checkpoint, *, owner: str | None) -> None:
        version = checkpoint.version + 1
        value = checkpoint.model_copy(update={"version": version})
        with self.engine.begin() as conn:
            result = conn.execute(
                update(self.table)
                .where(
                    self.table.c.plan_id == checkpoint.plan_id,
                    self.table.c.user_id == checkpoint.user_id,
                    self.table.c.version == checkpoint.version,
                    self.table.c.owner == owner,
                )
                .values(version=version, owner=checkpoint.owner, snapshot=value.model_dump_json())
            )
            if result.rowcount != 1:
                raise CheckpointConflict("Checkpoint changed or owned by another worker")
        checkpoint.version = version

    def claim(
        self,
        plan_id: str,
        user_id: str,
        *,
        abandoned_owner: str | None = None,
    ) -> Checkpoint:
        checkpoint = self.load(plan_id, user_id)
        previous = checkpoint.owner
        if previous is not None and previous != abandoned_owner:
            raise CheckpointConflict("Active owner; confirm old worker stopped before takeover")
        if abandoned_owner is not None and previous != abandoned_owner:
            raise CheckpointConflict("Abandoned owner no longer matches")
        checkpoint.owner = uuid4().hex
        self.save(checkpoint, owner=previous)
        return checkpoint
