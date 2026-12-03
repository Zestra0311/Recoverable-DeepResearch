"""Internal fresh-process evaluation worker."""

import asyncio
import json
import sys
from pathlib import Path

from agent_runtime.evaluation.recovery_cases import resume
from agent_runtime.observability.logger import JsonlSink
from agent_runtime.observability.tracer import Tracer


def main() -> None:
    directory, plan_id, count, trace_id, parent_span_id, session_id = sys.argv[1:]
    tracer = Tracer(JsonlSink(Path(directory) / "worker.jsonl"))
    with tracer.trace(trace_id=trace_id, parent_span_id=parent_span_id, session_id=session_id):
        requests = asyncio.run(resume(Path(directory), plan_id, int(count)))
    print(json.dumps({"requests": requests}))


if __name__ == "__main__":
    main()
