"""Boundary tests for acquisition and citation contracts."""

import io
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from agent_runtime.research.fetch import canonical_url, fetch_sync, public_address
from agent_runtime.research.models import Claim, ResearchReport
from agent_runtime.research.reader import MAX_BYTES, extract, read_local
from agent_runtime.research.report import render_report, validate_report
from agent_runtime.research.search import BraveSearch


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com",
        "https://u:p@host/",
        "https://host:8080/",
        "https://host:0/",
        "https://host/\nsecret",
    ],
)
def test_invalid_urls(url: str) -> None:
    with pytest.raises(ValueError):
        canonical_url(url)


def test_canonical_url() -> None:
    assert canonical_url("https://EXAMPLE.com:443/a?q=1#x") == "https://example.com/a?q=1"


@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1",
        "10.0.0.1",
        "169.254.169.254",
        "::1",
        "fc00::1",
        "::ffff:127.0.0.1",
        "0.0.0.0",
        "224.0.0.1",
    ],
)
def test_private_dns(ip: str) -> None:
    with patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", (ip, 80))]):
        with pytest.raises(ValueError):
            public_address("example.com", 80)


def test_public_dns_mixed_answer_rejected() -> None:
    with patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("8.8.8.8", 80))]):
        assert public_address("example.com", 80) == "8.8.8.8"
    with patch(
        "socket.getaddrinfo",
        return_value=[(2, 1, 6, "", ("8.8.8.8", 80)), (2, 1, 6, "", ("127.0.0.1", 80))],
    ):
        with pytest.raises(ValueError):
            public_address("example.com", 80)


@pytest.mark.parametrize("failure", ["redirect", "large", "status", "encoding", "timeout", "ok"])
def test_pinned_fetch_and_cleanup(failure: str) -> None:
    response = MagicMock()
    headers = {"Content-Type": "text/plain"}
    response.status = 200
    response.read1.side_effect = [b"hello", b""]
    if failure == "redirect":
        response.status = 302
        headers["Location"] = "http://127.0.0.1/private"
    elif failure == "large":
        response.read1.side_effect = [b"x" * (MAX_BYTES + 1)]
    elif failure == "status":
        response.status = 500
    elif failure == "encoding":
        headers["Content-Encoding"] = "gzip"
    elif failure == "timeout":
        response.read1.side_effect = TimeoutError()
    response.getheader.side_effect = lambda name, default=None: headers.get(name, default)
    connection = MagicMock()
    connection.getresponse.return_value = response
    sock = MagicMock()
    with (
        patch(
            "agent_runtime.research.fetch.public_address",
            side_effect=["8.8.8.8", ValueError("denied")],
        ),
        patch("socket.create_connection", return_value=sock) as connect,
        patch("http.client.HTTPConnection", return_value=connection),
    ):
        if failure == "ok":
            assert fetch_sync("http://example.com/").data == b"hello"
        else:
            with pytest.raises((ValueError, TimeoutError)):
                fetch_sync("http://example.com/")
        connect.assert_called_once_with(("8.8.8.8", 80), timeout=10)
        connection.close.assert_called_once()
        sock.close.assert_called_once()


def test_reader_html_and_limits(tmp_path: Path) -> None:
    source = extract(
        b"<h1>Title</h1><script>secret</script><p>Evidence</p>", "text/html", "https://a/"
    )
    assert "secret" not in " ".join(e.text for e in source.evidence)
    assert any("Evidence" in e.text for e in source.evidence)
    for data, kind in [
        (b"x" * (MAX_BYTES + 1), "text/plain"),
        (b"", "text/plain"),
        (b"x", "image/png"),
        (b"x" * 200001, "text/plain"),
    ]:
        with pytest.raises(ValueError):
            extract(data, kind, "https://a/")
    root = tmp_path / "docs"
    root.mkdir()
    (root / "a.md").write_text("Citation text", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("secret")
    assert read_local(root, "a.md").evidence[0].text == "Citation text"
    with pytest.raises(ValueError):
        read_local(root, "../secret.txt")


def test_pdf_page_locator_and_scanned_rejection() -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=300)
    blank = io.BytesIO()
    writer.write(blank)
    with pytest.raises(ValueError, match="No readable"):
        extract(blank.getvalue(), "application/pdf", "https://a/file.pdf")
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 20 200 Td (PDF evidence) Tj ET")
    page[NameObject("/Contents")] = content
    buffer = io.BytesIO()
    writer.write(buffer)
    source = extract(buffer.getvalue(), "application/pdf", "https://a/file.pdf")
    assert source.evidence[0].text == "PDF evidence"
    assert source.evidence[0].locator.startswith("page 1")


def test_citations_require_read_and_escape_markup() -> None:
    source = extract(b"Evidence", "text/plain", "https://a/")
    eid = source.evidence[0].evidence_id
    report = ResearchReport(
        title="<script>x</script>", claims=(Claim(text="Claim", evidence_ids=(eid,)),)
    )
    with pytest.raises(ValueError):
        validate_report(report, (source,), set())
    with pytest.raises(ValueError):
        validate_report(report, (), {eid})
    output = render_report(report, (source,), {eid})
    assert "<script>" not in output and "Evidence" in output and "[1]" in output


@pytest.mark.asyncio
async def test_brave_protocol_dedup_and_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["X-Subscription-Token"] == "test-key"
        assert request.url.params["q"] == "runtime"
        return httpx.Response(
            200,
            json={
                "web": {
                    "results": [
                        {"title": "One", "url": "https://example.com/#a"},
                        {"title": "Duplicate", "url": "https://example.com/#b"},
                    ]
                }
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        search = BraveSearch(http, "test-key")
        result = await search.search("runtime")
        assert len(result) == 1 and result[0].url == "https://example.com/"
        with pytest.raises(ValueError):
            await search.search(" ")
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(429))
    ) as http:
        with pytest.raises(httpx.HTTPStatusError):
            await BraveSearch(http, "test-key").search("runtime")
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, content="{"))
    ) as http:
        with pytest.raises(json.JSONDecodeError):
            await BraveSearch(http, "test-key").search("runtime")
