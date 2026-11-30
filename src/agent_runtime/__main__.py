"""Offline startup check; runnable agent examples live in examples/basic_agent.py."""

import logging
import os


def main() -> int:
    """Validate startup configuration without contacting a model provider."""
    level = os.environ.get("AGENT_LOG_LEVEL", "INFO").upper()
    if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        raise ValueError("AGENT_LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR or CRITICAL")
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("agent_runtime").debug("Startup configuration validated")
    print(
        "Recoverable DeepResearch: Phase 1 ready; run examples/basic_agent.py for the Agent Loop."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
