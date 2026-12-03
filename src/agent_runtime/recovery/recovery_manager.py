"""Host-authorized recovery and reconciliation, never inferred from model output."""

from agent_runtime.planning.task import Checkpoint, Status
from agent_runtime.recovery.checkpoint import CheckpointConflict, CheckpointStore
from agent_runtime.tools.schemas import ToolResult


class RecoveryManager:
    def __init__(self, store: CheckpointStore) -> None:
        self.store = store

    def resolve_tool(
        self,
        plan_id: str,
        user_id: str,
        task_id: str,
        result: ToolResult,
        *,
        expected_version: int,
    ) -> Checkpoint:
        checkpoint = self.store.load(plan_id, user_id)
        if checkpoint.owner is not None or checkpoint.version != expected_version:
            raise CheckpointConflict("Reconciliation requires an idle matching checkpoint")
        entry = checkpoint.tasks[task_id].executions[result.call_id]
        if entry.result is not None:
            raise ValueError("Execution already resolved")
        # Host has inspected the external operation and supplies its confirmed outcome.
        entry.result = result
        self.store.save(checkpoint, owner=None)
        return checkpoint

    def cancel(self, plan_id: str, user_id: str, *, expected_version: int) -> Checkpoint:
        checkpoint = self.store.load(plan_id, user_id)
        if checkpoint.owner is not None or checkpoint.version != expected_version:
            raise CheckpointConflict("Cancellation requires an idle matching checkpoint")
        if checkpoint.status == Status.COMPLETED:
            raise ValueError("Completed plans cannot be cancelled")
        for task in checkpoint.tasks.values():
            if task.status != Status.COMPLETED:
                task.status = Status.CANCELLED
        checkpoint.status = Status.CANCELLED
        self.store.save(checkpoint, owner=None)
        return checkpoint
