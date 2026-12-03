"""Bounded research contracts; evidence is immutable after acquisition."""

from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SearchResult(Record):
    title: str = Field(max_length=1000)
    url: str = Field(max_length=4096)
    snippet: str = Field(default="", max_length=4000)


class Evidence(Record):
    evidence_id: str
    source_id: str
    locator: str
    text: str = Field(min_length=1, max_length=2000)


class Source(Record):
    source_id: str
    uri: str
    title: str
    content_hash: str
    acquired_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    evidence: tuple[Evidence, ...]


class Claim(Record):
    text: str = Field(min_length=1, max_length=4000)
    evidence_ids: tuple[str, ...] = Field(min_length=1, max_length=10)


class ResearchReport(Record):
    title: str = Field(min_length=1, max_length=300)
    claims: tuple[Claim, ...] = Field(min_length=1, max_length=30)
    limitations: tuple[str, ...] = Field(default=(), max_length=20)


class ResearchRun(Record):
    run_id: str
    user_id: str
    session_id: str
    question: str
    status: str
    trace_id: str
    report: ResearchReport | None = None
