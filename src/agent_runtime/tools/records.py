"""Bounded in-memory records, confined to one executor and one event loop.

Reservations contain no await: concurrent asyncio callers cannot both become owner.
Records (including uncertain outcomes) are retained for this store's lifetime.
"""

import asyncio
from dataclasses import dataclass

from agent_runtime.tools.schemas import ToolResult


@dataclass(frozen=True)
class ExecutionRecord:
    fingerprint: str
    completion: asyncio.Future[ToolResult]


class RecordConflict(Exception):
    pass


class RecordCapacityError(Exception):
    pass


class ExecutionStore:
    def __init__(self, max_records: int = 1024) -> None:
        if type(max_records) is not int or max_records < 1:
            raise ValueError("max_records must be a positive integer")
        self._max_records = max_records
        self._records: dict[tuple[str, str], ExecutionRecord] = {}

    def reserve(self, scope: str, key: str, fingerprint: str) -> tuple[ExecutionRecord, bool]:
        identity = (scope, key)
        existing = self._records.get(identity)
        if existing is not None:
            if existing.fingerprint != fingerprint:
                raise RecordConflict
            return existing, False
        if len(self._records) >= self._max_records:
            raise RecordCapacityError
        record = ExecutionRecord(fingerprint, asyncio.get_running_loop().create_future())
        self._records[identity] = record
        return record, True
