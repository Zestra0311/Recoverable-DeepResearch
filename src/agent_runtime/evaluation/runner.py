"""Run offline cases independently and retain machine-readable failures."""

import argparse
import asyncio
import json
from collections.abc import Sequence
from pathlib import Path
from tempfile import TemporaryDirectory

from agent_runtime.evaluation.cases import CASES, execute_case
from agent_runtime.evaluation.models import EvaluationCase, EvaluationResult
from agent_runtime.observability.logger import JsonlSink
from agent_runtime.observability.metrics import summarize
from agent_runtime.observability.tracer import Tracer


async def run_suite(output: Path, cases: Sequence[EvaluationCase] = CASES) -> dict[str, object]:
    if output.exists():
        raise FileExistsError("Choose a new output directory to avoid mixing runs")
    output.mkdir(parents=True)
    results: list[EvaluationResult] = []
    for case in cases:
        tracer = Tracer(JsonlSink(output / f"{case.case_id}.jsonl"))
        failure = None
        with TemporaryDirectory() as temporary, tracer.trace(task_id=case.case_id) as context:
            try:
                async with asyncio.timeout(30):
                    await execute_case(case, Path(temporary))
            except Exception as exc:
                failure = f"{type(exc).__name__}: {exc}"[:1000]
        results.append(
            EvaluationResult(
                case_id=case.case_id,
                category=case.category,
                passed=failure is None,
                trace_id=context.trace_id,
                failure=failure,
                metrics=summarize(tracer.events),
                telemetry_complete=not (tracer.dropped_events or tracer.sink_errors),
            )
        )
    count = len(results)
    tools = sum(r.metrics.tool_calls for r in results)
    recovery = [r for r in results if r.category == "recovery"]
    report: dict[str, object] = {
        "schema_version": 1,
        "mode": "offline_scripted",
        "total": count,
        "passed": sum(r.passed for r in results),
        "task_success_rate": sum(r.passed for r in results) / count if count else None,
        "tool_success_rate": sum(r.metrics.tool_successes for r in results) / tools
        if tools
        else None,
        "recovery_success_rate": sum(r.passed for r in recovery) / len(recovery)
        if recovery
        else None,
        "average_steps": sum(r.metrics.model_calls for r in results) / count if count else None,
        "average_tool_calls": tools / count if count else None,
        "results": [r.model_dump(mode="json") for r in results],
        "failures": [r.model_dump(mode="json") for r in results if not r.passed],
    }
    (output / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Deterministic runtime evaluation (no API calls)")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = asyncio.run(run_suite(args.output))
    print(json.dumps({k: report[k] for k in ("mode", "total", "passed")}))
    raise SystemExit(0 if report["total"] == report["passed"] else 1)


if __name__ == "__main__":
    main()
