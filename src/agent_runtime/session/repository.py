"""Short SQLite transactions; never hold a DB transaction across model/tool awaits."""

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import Column, Integer, MetaData, String, Table, Text, create_engine, select, update
from sqlalchemy.engine import URL, Connection

from agent_runtime.llm.models import Message
from agent_runtime.session.events import EventType, SessionEvent
from agent_runtime.session.models import Session


class SessionBusyError(RuntimeError):
    """An active or interrupted run requires host attention."""


def _now() -> str:
    return datetime.now(UTC).isoformat()


class SessionRepository:
    def __init__(self, path: str | Path) -> None:
        self._engine = create_engine(URL.create("sqlite", database=str(path)))
        metadata = MetaData()
        self._sessions = Table(
            "sessions",
            metadata,
            Column("session_id", String, primary_key=True),
            Column("user_id", String, nullable=False),
            Column("created_at", String, nullable=False),
            Column("updated_at", String, nullable=False),
            Column("objective", Text, nullable=False),
            Column("constraints", Text, nullable=False),
            Column("active_run", String),
            Column("sequence", Integer, nullable=False),
        )
        self._events = Table(
            "session_events",
            metadata,
            Column("session_id", String, primary_key=True),
            Column("sequence", Integer, primary_key=True),
            Column("event_json", Text, nullable=False),
        )
        metadata.create_all(self._engine)

    def close(self) -> None:
        self._engine.dispose()

    def create(
        self, user_id: str, *, objective: str = "", constraints: Sequence[str] = ()
    ) -> Session:
        if not user_id.strip():
            raise ValueError("user_id must be nonempty")
        session_id, now = uuid4().hex, _now()
        with self._engine.begin() as conn:
            conn.execute(
                self._sessions.insert().values(
                    session_id=session_id,
                    user_id=user_id,
                    created_at=now,
                    updated_at=now,
                    objective=objective,
                    constraints=json.dumps(list(constraints)),
                    sequence=0,
                )
            )
        return self.get(session_id, user_id)

    def get(self, session_id: str, user_id: str) -> Session:
        with self._engine.connect() as conn:
            row = (
                conn.execute(
                    select(self._sessions).where(
                        self._sessions.c.session_id == session_id,
                        self._sessions.c.user_id == user_id,
                    )
                )
                .mappings()
                .first()
            )
        if row is None:
            raise KeyError("Session not found")
        return Session(
            row["session_id"],
            row["user_id"],
            row["created_at"],
            row["updated_at"],
            row["objective"],
            tuple(json.loads(row["constraints"])),
            row["active_run"],
        )

    def events(self, session_id: str, user_id: str) -> tuple[SessionEvent, ...]:
        self.get(session_id, user_id)
        with self._engine.connect() as conn:
            rows: Sequence[str] = (
                conn.execute(
                    select(self._events.c.event_json)
                    .where(
                        self._events.c.session_id == session_id,
                    )
                    .order_by(self._events.c.sequence)
                )
                .scalars()
                .all()
            )
        return tuple(SessionEvent.model_validate_json(row) for row in rows)

    def _append(
        self,
        conn: Connection,
        session_id: str,
        run_id: str,
        entries: Sequence[tuple[EventType, dict[str, object]]],
    ) -> None:
        # A write lock is acquired by the caller before the sequence is read.
        sequence: int = conn.execute(
            select(self._sessions.c.sequence).where(
                self._sessions.c.session_id == session_id,
            )
        ).scalar_one()
        for kind, payload in entries:
            sequence += 1
            event = SessionEvent(
                event_id=uuid4().hex,
                session_id=session_id,
                sequence=sequence,
                run_id=run_id,
                kind=kind,
                payload=payload,
                created_at=_now(),
            )
            conn.execute(
                self._events.insert().values(
                    session_id=session_id,
                    sequence=sequence,
                    event_json=event.model_dump_json(),
                )
            )
        conn.execute(
            update(self._sessions)
            .where(
                self._sessions.c.session_id == session_id,
            )
            .values(sequence=sequence, updated_at=_now())
        )

    def start(self, session_id: str, user_id: str) -> str:
        self.get(session_id, user_id)
        run_id = uuid4().hex
        with self._engine.begin() as conn:
            result = conn.execute(
                update(self._sessions)
                .where(
                    self._sessions.c.session_id == session_id,
                    self._sessions.c.user_id == user_id,
                    self._sessions.c.active_run.is_(None),
                )
                .values(active_run=run_id)
            )
            if result.rowcount != 1:
                raise SessionBusyError("Session already has an active run")
            self._append(conn, session_id, run_id, [("task_started", {})])
        return run_id

    def _guard(self, conn: Connection, session_id: str, user_id: str, run_id: str) -> None:
        result = conn.execute(
            update(self._sessions)
            .where(
                self._sessions.c.session_id == session_id,
                self._sessions.c.user_id == user_id,
                self._sessions.c.active_run == run_id,
            )
            .values(updated_at=_now())
        )
        if result.rowcount != 1:
            raise SessionBusyError("Run does not own this session")

    def record(self, session_id: str, user_id: str, run_id: str, message: Message) -> None:
        kinds: dict[str, EventType] = {
            "user": "user_message",
            "assistant": "assistant_message",
            "tool": "tool_result",
        }
        if message.role not in kinds:
            raise ValueError("System instructions are not conversation events")
        entries: list[tuple[EventType, dict[str, object]]] = [
            (kinds[message.role], {"message": message.model_dump(mode="json")}),
        ]
        entries.extend(("tool_call", call.model_dump(mode="json")) for call in message.tool_calls)
        with self._engine.begin() as conn:
            self._guard(conn, session_id, user_id, run_id)
            self._append(conn, session_id, run_id, entries)

    def finish(self, session_id: str, user_id: str, run_id: str, status: str) -> None:
        if status not in {"completed", "failed", "max_steps", "cancelled", "abandoned"}:
            raise ValueError("Invalid terminal status")
        with self._engine.begin() as conn:
            self._guard(conn, session_id, user_id, run_id)
            self._append(conn, session_id, run_id, [("task_completed", {"status": status})])
            conn.execute(
                update(self._sessions)
                .where(
                    self._sessions.c.session_id == session_id,
                )
                .values(active_run=None)
            )

    def history(self, session_id: str, user_id: str) -> tuple[Message, ...]:
        events = self.events(session_id, user_id)
        completed = {
            e.run_id
            for e in events
            if e.kind == "task_completed" and e.payload.get("status") == "completed"
        }
        return tuple(
            Message.model_validate_json(json.dumps(e.payload["message"]))
            for e in events
            if e.run_id in completed and "message" in e.payload
        )
