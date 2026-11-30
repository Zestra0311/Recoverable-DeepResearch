"""Exercise the startup boundary and reject invalid configuration."""

import pytest

from agent_runtime.__main__ import main


def test_offline_startup(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("AGENT_LOG_LEVEL", raising=False)
    assert main() == 0
    assert "Agent Loop is not implemented" in capsys.readouterr().out


@pytest.mark.parametrize("level", ["debug", "INFO", "WARNING", "ERROR", "CRITICAL"])
def test_supported_log_levels(monkeypatch: pytest.MonkeyPatch, level: str) -> None:
    monkeypatch.setenv("AGENT_LOG_LEVEL", level)
    assert main() == 0


@pytest.mark.parametrize("level", ["", "verbose", "credential-like-sensitive-value"])
def test_invalid_log_level(monkeypatch: pytest.MonkeyPatch, level: str) -> None:
    monkeypatch.setenv("AGENT_LOG_LEVEL", level)
    with pytest.raises(ValueError, match="AGENT_LOG_LEVEL") as error:
        main()
    assert level == "" or level not in str(error.value)
