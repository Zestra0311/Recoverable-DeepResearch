import json
from pathlib import Path

import pytest

from agent_runtime.evaluation.cases import CASES
from agent_runtime.evaluation.models import EvaluationCase
from agent_runtime.evaluation.runner import run_suite


@pytest.mark.asyncio
@pytest.mark.evaluation
async def test_offline_suite(tmp_path: Path) -> None:
    assert len(CASES) == len({case.case_id for case in CASES}) == 36
    report = await run_suite(tmp_path / "report")
    assert report["passed"] == 36, report["failures"]
    assert report["recovery_success_rate"] == 1.0
    results = report["results"]
    assert isinstance(results, list)
    for result in results:
        assert result["telemetry_complete"]
        if result["category"] == "recovery":
            assert result["metrics"]["recovery_attempts"] == 1
            assert result["metrics"]["recovery_successes"] == 1
    for path in (tmp_path / "report").glob("*.jsonl"):
        events = [json.loads(line) for line in path.read_text().splitlines()]
        spans = {e["context"]["span_id"] for e in events}
        assert all(e["context"]["parent_span_id"] in spans | {None} for e in events)
    assert json.loads((tmp_path / "report/report.json").read_text())["failures"] == []


@pytest.mark.asyncio
async def test_failure_artifact(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def fail(case: EvaluationCase, directory: Path) -> None:
        raise AssertionError("expected failure")

    monkeypatch.setattr("agent_runtime.evaluation.runner.execute_case", fail)
    report = await run_suite(tmp_path / "report", CASES[:2])
    assert report["passed"] == 0
    failures = report["failures"]
    assert isinstance(failures, list) and len(failures) == 2
    with pytest.raises(FileExistsError):
        await run_suite(tmp_path / "report")
