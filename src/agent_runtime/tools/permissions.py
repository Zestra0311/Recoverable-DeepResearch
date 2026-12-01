"""Capability checks; these are admission controls, not an OS sandbox."""

from agent_runtime.tools.schemas import ExecutionContext, RegisteredTool


def is_allowed(tool: RegisteredTool, context: ExecutionContext) -> bool:
    return tool.required_permissions <= context.permissions
