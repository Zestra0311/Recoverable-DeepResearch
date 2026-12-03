"""Bounded text extraction. PDF extraction is not OCR or a security sandbox."""

import hashlib
import io
from html.parser import HTMLParser
from pathlib import Path

from pypdf import PdfReader

from agent_runtime.research.models import Evidence, Source

MAX_BYTES = 2_000_000
MAX_TEXT = 200_000


class TextHTML(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hidden = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript"}:
            self.hidden += 1
        if tag in {"p", "div", "br", "li", "h1", "h2", "h3"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript"}:
            self.hidden = max(0, self.hidden - 1)
        if tag in {"p", "div", "li"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.parts.append(data)


def extract(data: bytes, media_type: str, uri: str) -> Source:
    if len(data) > MAX_BYTES:
        raise ValueError("Document exceeds byte limit")
    digest = hashlib.sha256(data).hexdigest()
    sid = "s" + hashlib.sha256((uri + digest).encode()).hexdigest()[:24]
    pages: list[tuple[str, str]] = []
    kind = media_type.split(";", 1)[0].strip().lower()
    if kind == "application/pdf":
        pdf = PdfReader(io.BytesIO(data))
        if pdf.is_encrypted or len(pdf.pages) > 100:
            raise ValueError("Encrypted PDF or page limit exceeded")
        for number, page in enumerate(pdf.pages, 1):
            pages.append((f"page {number}", page.extract_text() or ""))
            if sum(len(text) for _, text in pages) > MAX_TEXT:
                raise ValueError("Document exceeds text limit")
    elif kind in {"text/plain", "text/markdown", "text/html", "application/xhtml+xml"}:
        text = data.decode("utf-8-sig", errors="replace")
        if kind in {"text/html", "application/xhtml+xml"}:
            parser = TextHTML()
            parser.feed(text)
            text = "".join(parser.parts)
        pages.append(("text", text))
    else:
        raise ValueError("Unsupported document media type")
    if sum(len(text) for _, text in pages) > MAX_TEXT:
        raise ValueError("Document exceeds text limit")
    evidence: list[Evidence] = []
    for location, text in pages:
        for paragraph, line in enumerate(text.splitlines(), 1):
            line = line.strip()
            for start in range(0, len(line), 2000):
                if len(evidence) >= 2000:
                    raise ValueError("Document exceeds evidence chunk limit")
                evidence.append(
                    Evidence(
                        evidence_id=f"{sid}:{len(evidence) + 1}",
                        source_id=sid,
                        locator=f"{location}, paragraph {paragraph}, offset {start}",
                        text=line[start : start + 2000],
                    )
                )
    if not evidence:
        raise ValueError("No readable text (scanned PDF requires OCR)")
    return Source(
        source_id=sid,
        uri=uri,
        title=uri.rsplit("/", 1)[-1] or uri,
        content_hash=digest,
        evidence=tuple(evidence),
    )


def read_local(root: Path, relative_path: str) -> Source:
    root = root.resolve(strict=True)
    target = (root / relative_path).resolve(strict=True)
    if not target.is_relative_to(root) or not target.is_file():
        raise ValueError("Document must be a file inside the configured root")
    kinds = {".txt": "text/plain", ".md": "text/markdown", ".pdf": "application/pdf"}
    if target.suffix.lower() not in kinds:
        raise ValueError("Supported local documents: txt, md, pdf")
    with target.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    return extract(data, kinds[target.suffix.lower()], target.as_uri())
