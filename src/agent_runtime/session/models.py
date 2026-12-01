"""Public session snapshot."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Session:
    session_id: str
    user_id: str
    created_at: str
    updated_at: str
    objective: str
    constraints: tuple[str, ...]
    active_run: str | None
