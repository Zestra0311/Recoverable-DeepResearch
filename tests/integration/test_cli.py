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
    assert "Phase 0 scaffold ready" in result.stdout
