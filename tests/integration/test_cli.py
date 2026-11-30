"""Check installed module startup in a fresh process."""

import os
import subprocess
import sys

import pytest


@pytest.mark.integration
def test_module_entrypoint() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "agent_runtime"],
        env={**os.environ, "AGENT_LOG_LEVEL": "INFO"},
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "Phase 1 ready" in result.stdout


@pytest.mark.integration
def test_offline_example_and_budget() -> None:
    from pathlib import Path

    example = Path(__file__).resolve().parents[2] / "examples" / "basic_agent.py"
    for limit, status, code in [(3, "completed", 0), (1, "max_steps", 1)]:
        result = subprocess.run(
            [sys.executable, str(example), "--offline", "--max-steps", str(limit)],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        assert result.returncode == code, result.stderr
        assert f"status={status}" in result.stdout
        assert f"model_calls={limit}" in result.stdout
