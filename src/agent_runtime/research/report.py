"""Structural citation validation, not semantic entailment verification."""

import html

from agent_runtime.research.models import ResearchReport, Source


def validate_report(
    report: ResearchReport, sources: tuple[Source, ...], read_ids: set[str]
) -> None:
    evidence = {item.evidence_id for source in sources for item in source.evidence}
    for claim in report.claims:
        if not set(claim.evidence_ids) <= (evidence & read_ids):
            raise ValueError("Citation references unknown or unread evidence")


def plain(value: str) -> str:
    # Model/site strings are rendered as text, never arbitrary Markdown/HTML links.
    value = html.escape(value)
    for token in ("\\", "`", "*", "_", "[", "]", "<", ">", "#"):
        value = value.replace(token, "\\" + token)
    return value.replace("\n", " ")


def render_report(report: ResearchReport, sources: tuple[Source, ...], read_ids: set[str]) -> str:
    validate_report(report, sources, read_ids)
    lookup = {e.evidence_id: (s, e) for s in sources for e in s.evidence}
    ids = list(dict.fromkeys(eid for claim in report.claims for eid in claim.evidence_ids))
    numbers = {eid: number for number, eid in enumerate(ids, 1)}
    lines = [f"# {plain(report.title)}", ""]
    for claim in report.claims:
        refs = " ".join(f"[{numbers[eid]}]" for eid in claim.evidence_ids)
        lines.extend([f"{plain(claim.text)} {refs}", ""])
    lines.extend(["## 局限", "", "引用已核验到保存的证据；不代表结论的语义正确性已自动验证。", ""])
    lines.extend(f"- {plain(value)}" for value in report.limitations)
    lines.extend(["", "## 来源与证据", ""])
    for eid in ids:
        source, evidence = lookup[eid]
        lines.extend(
            [
                f"[{numbers[eid]}] {plain(source.title)} — {plain(source.uri)}",
                f"位置：{plain(evidence.locator)}；获取：{source.acquired_at}",
                f"证据：{plain(evidence.text)}",
                "",
            ]
        )
    return "\n".join(lines)
