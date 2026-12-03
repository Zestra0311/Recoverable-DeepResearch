"""Real runtime, storage and citations with deterministic model/network fixtures."""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agent_runtime.applications.research_agent import ResearchAgent
from agent_runtime.recovery.checkpoint import CheckpointConflict
from agent_runtime.research.offline import OfflineClient, OfflineFetcher, OfflineSearch
from agent_runtime.research.sources import ResearchTools


@pytest.mark.asyncio
async def test_profile_and_empty_question(tmp_path: Path) -> None:
    client = OfflineClient()
    app = ResearchAgent(tmp_path, client, OfflineSearch(), OfflineFetcher(), profile="live")
    try:
        with pytest.raises(ValueError):
            await app.create(" ", "alice")
        assert client.calls == 0
        run = await app.create("Recovery", "alice")
        app.profile = "offline"
        with pytest.raises(ValueError, match="profile"):
            await app.run(run.run_id, "alice")
    finally:
        app.close()


@pytest.mark.asyncio
async def test_failed_fetch_does_not_publish_report(tmp_path: Path) -> None:
    from agent_runtime.research.fetch import Fetched

    class FailedFetcher:
        async def fetch(self, url: str) -> Fetched:
            raise TimeoutError("provider unavailable")

    app = ResearchAgent(tmp_path, OfflineClient(), OfflineSearch(), FailedFetcher())
    try:
        run = await app.create("Recovery", "alice")
        result = await app.run(run.run_id, "alice")
        assert result.status != "COMPLETED" and result.report is None
        assert not app.sources.list(run.run_id, "alice")
    finally:
        app.close()


@pytest.mark.asyncio
async def test_long_local_document_paged_and_immutable(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    document = docs / "long.txt"
    document.write_text("Evidence " * 10000)
    app = ResearchAgent(tmp_path / "data", OfflineClient(), OfflineSearch(), OfflineFetcher())
    try:
        tools = ResearchTools(app.sources, "r", "alice", OfflineSearch(), OfflineFetcher(), docs)
        value = json.loads(await tools.document_tool({"path": "long.txt"}))
        assert value["chunks"] == 45
        chunks = json.loads(await tools.read_tool({"source_id": value["source_id"]}))
        assert chunks["next_offset"] == 3 and len(chunks["evidence"]) == 3
        document.write_text("Changed content")
        assert json.loads(await tools.document_tool({"path": "long.txt"})) == value
        assert len(app.sources.read_ids("r", "alice")) == 3
    finally:
        app.close()


@pytest.mark.asyncio
async def test_research_reopen_and_history(tmp_path: Path) -> None:
    fetcher = OfflineFetcher()
    app = ResearchAgent(tmp_path, OfflineClient(), OfflineSearch(), fetcher)
    run = await app.create("Explain recovery", "alice")
    try:
        paused = await app.run(run.run_id, "alice", interrupt_after="gather")
        assert paused.status == "INTERRUPTED"
        assert fetcher.calls == 1
        with pytest.raises(KeyError):
            app.get(run.run_id, "bob")
        assert not app.history("bob")
    finally:
        app.close()
    client = OfflineClient()
    app = ResearchAgent(tmp_path, client, OfflineSearch(), fetcher)
    try:
        done = await app.run(run.run_id, "alice")
        assert done.status == "COMPLETED" and done.report
        assert fetcher.calls == 1 and client.calls == 2
        assert "Confirmed results" in app.markdown(run.run_id, "alice")
        assert app.history("alice")[0].run_id == run.run_id
        await app.run(run.run_id, "alice")
        assert client.calls == 2
        events = [
            json.loads(line)
            for line in (tmp_path / f"trace-{run.run_id}.jsonl").read_text().splitlines()
        ]
        assert all(e["context"]["trace_id"] == run.run_id for e in events)
    finally:
        app.close()


def test_new_process_resume(tmp_path: Path) -> None:
    command = [sys.executable, "-m", "agent_runtime.research.cli", "--data", str(tmp_path)]
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src")}
    first = subprocess.run(
        [*command, "--interrupt-after", "gather"],
        env=env,
        text=True,
        capture_output=True,
        timeout=30,
        check=True,
    )
    run_id = next(
        line.split("=", 1)[1] for line in first.stdout.splitlines() if line.startswith("run_id=")
    )
    second = subprocess.run(
        [*command, "--resume", run_id],
        env=env,
        text=True,
        capture_output=True,
        timeout=30,
        check=True,
    )
    assert '"status":"COMPLETED"' in second.stdout
    assert "Confirmed results" in second.stdout


@pytest.mark.asyncio
async def test_duplicate_fetch_and_paging(tmp_path: Path) -> None:
    from agent_runtime.research.offline import URL

    fetcher = OfflineFetcher()
    app = ResearchAgent(tmp_path, OfflineClient(), OfflineSearch(), fetcher)
    try:
        run = await app.create("Recovery", "alice")
        tools = ResearchTools(app.sources, run.run_id, "alice", OfflineSearch(), fetcher, None)
        one = await tools.fetch_tool({"url": URL})
        assert one == await tools.fetch_tool({"url": URL + "#fragment"})
        assert fetcher.calls == 1
        sid = json.loads(one)["source_id"]
        read = json.loads(await tools.read_tool({"source_id": sid}))
        assert len(read["evidence"]) == 2 and read["next_offset"] is None
        with pytest.raises(ValueError):
            await tools.read_tool({"source_id": sid, "offset": 999})
        isolated = ResearchTools(app.sources, run.run_id, "bob", OfflineSearch(), fetcher, None)
        with pytest.raises(ValueError):
            await isolated.read_tool({"source_id": sid})
    finally:
        app.close()


@pytest.mark.asyncio
async def test_concurrent_runs_and_owner(tmp_path: Path) -> None:
    app = ResearchAgent(tmp_path, OfflineClient(), OfflineSearch(), OfflineFetcher())
    try:
        a = await app.create("A", "alice")
        b = await app.create("B", "bob")
        results = await asyncio.gather(app.run(a.run_id, "alice"), app.run(b.run_id, "bob"))
        assert all(r.status == "COMPLETED" for r in results)
        held = app.checkpoints.claim(a.run_id, "alice")
        with pytest.raises(CheckpointConflict):
            await app.run(a.run_id, "alice")
        await app.run(a.run_id, "alice", abandoned_owner=held.owner)
    finally:
        app.close()


@pytest.mark.asyncio
async def test_invalid_citation_is_not_success(tmp_path: Path) -> None:
    app = ResearchAgent(tmp_path, OfflineClient(), OfflineSearch(), OfflineFetcher())
    try:
        run = await app.create("Recovery", "alice")
        await app.run(run.run_id, "alice")
        snapshot = app.checkpoints.claim(run.run_id, "alice")
        snapshot.tasks["research_report"].output = json.dumps(
            {"title": "Bad", "claims": [{"text": "Invented", "evidence_ids": ["fake"]}]}
        )
        owner = snapshot.owner
        snapshot.owner = None
        app.checkpoints.save(snapshot, owner=owner)
        assert app.get(run.run_id, "alice").status == "INVALID_REPORT"
        with pytest.raises(ValueError):
            app.markdown(run.run_id, "alice")
    finally:
        app.close()
