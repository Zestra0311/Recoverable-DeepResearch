import pytest

from agent_runtime.context.assembler import split_turns
from agent_runtime.context.manager import ContextManager
from agent_runtime.context.token_budget import ContextBudgetError, TokenBudget
from agent_runtime.llm.models import Message, ToolCall
from agent_runtime.tools.schemas import ToolDefinition


def test_compaction_preserves_task_and_tool_pairs() -> None:
    history = [Message(role="system", content="system")]
    for i in range(12):
        history.extend(
            [
                Message(role="user", content=f"old question {i} " + "文" * 200),
                Message(role="assistant", content="old answer"),
            ]
        )
    history.extend(
        [
            Message(role="user", content="continue"),
            Message(
                role="assistant",
                tool_calls=(
                    ToolCall(
                        call_id="1",
                        name="test",
                        arguments_json="{}",
                    ),
                ),
            ),
            Message(role="tool", tool_call_id="1", content="result"),
        ]
    )
    original = tuple(history)
    manager = ContextManager(TokenBudget(3000, 200, 100), "Find facts", ("cite sources",))
    result = manager.assemble(history, [])
    assert manager.budget.estimate(result, []) <= manager.budget.input_limit
    assert "Find facts" in str(result) and "cite sources" in str(result)
    assert "Lossy history excerpt" in str(result)
    assert result[-3:] == tuple(history[-3:])
    assert tuple(history) == original
    split_turns(result[1:])


def test_tools_and_current_turn_cannot_be_silently_truncated() -> None:
    manager = ContextManager(TokenBudget(1000, 100, 100))
    messages = [Message(role="system", content="system"), Message(role="user", content="hello")]
    tool = ToolDefinition(name="large", description="x" * 2000, parameters={})
    with pytest.raises(ContextBudgetError):
        manager.assemble(messages, [tool])
    with pytest.raises(ContextBudgetError):
        manager.assemble([messages[0], Message(role="user", content="文" * 1000)], [])


@pytest.mark.parametrize("window,reserve,margin", [(0, 0, 0), (10, 10, 0), (10, -1, 0)])
def test_invalid_budget(window: int, reserve: int, margin: int) -> None:
    with pytest.raises(ValueError):
        TokenBudget(window, reserve, margin)


def test_reject_orphan_and_missing_tool_results() -> None:
    user = Message(role="user", content="question")
    call = Message(
        role="assistant",
        tool_calls=(
            ToolCall(
                call_id="1",
                name="test",
                arguments_json="{}",
            ),
        ),
    )
    with pytest.raises(ValueError):
        split_turns([user, Message(role="tool", tool_call_id="1", content="orphan")])
    with pytest.raises(ValueError):
        split_turns([user, call])
    with pytest.raises(ValueError):
        split_turns([user, call, user])


def test_short_context_and_memory_input() -> None:
    messages = [Message(role="system", content="s"), Message(role="user", content="u")]
    assert ContextManager().assemble(messages, []) == tuple(messages)
    assert "fact" in str(ContextManager(memories=("fact",)).assemble(messages, []))
