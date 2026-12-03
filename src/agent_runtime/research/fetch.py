"""Public-web fetch with pinned DNS, TLS hostname checks and bounded responses."""

import asyncio
import http.client
import ipaddress
import socket
import ssl
from dataclasses import dataclass
from time import monotonic
from typing import Protocol
from urllib.parse import urljoin, urlsplit, urlunsplit

from agent_runtime.research.reader import MAX_BYTES


@dataclass(frozen=True)
class Fetched:
    url: str
    media_type: str
    data: bytes


class Fetcher(Protocol):
    async def fetch(self, url: str) -> Fetched: ...


def canonical_url(url: str) -> str:
    if len(url) > 4096 or any(ord(char) <= 32 for char in url):
        raise ValueError("Invalid URL")
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username is not None:
        raise ValueError("Only public HTTP(S) URLs without credentials are supported")
    port = parts.port if parts.port is not None else (443 if parts.scheme == "https" else 80)
    if port != (443 if parts.scheme == "https" else 80):
        raise ValueError("Nonstandard port denied")
    host = parts.hostname.encode("idna").decode().lower()
    if ":" in host:
        host = f"[{host}]"
    return urlunsplit((parts.scheme, host, parts.path or "/", parts.query, ""))


def public_address(host: str, port: int) -> str:
    addresses = {str(row[4][0]) for row in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
    if not addresses or any(
        not ipaddress.ip_address(ip).is_global
        or ipaddress.ip_address(ip).is_multicast
        or ipaddress.ip_address(ip).is_reserved
        for ip in addresses
    ):
        raise ValueError("Non-public network destination denied")
    return sorted(addresses)[0]


def fetch_sync(url: str) -> Fetched:
    deadline = monotonic() + 40
    for _ in range(4):
        url = canonical_url(url)
        parts = urlsplit(url)
        assert parts.hostname is not None
        port = 443 if parts.scheme == "https" else 80
        address = public_address(parts.hostname, port)
        # Install the connected socket before request(): no second DNS resolution.
        connection = http.client.HTTPConnection(parts.hostname, port, timeout=10)
        sock = socket.create_connection((address, port), timeout=10)
        try:
            if parts.scheme == "https":
                sock = ssl.create_default_context().wrap_socket(
                    sock, server_hostname=parts.hostname
                )
            connection.sock = sock
            connection.request(
                "GET",
                urlunsplit(("", "", parts.path, parts.query, "")),
                headers={
                    "User-Agent": "RecoverableDeepResearch/0.1",
                    "Accept-Encoding": "identity",
                },
            )
            response = connection.getresponse()
            if response.status in {301, 302, 303, 307, 308}:
                location = response.getheader("Location")
                if not location:
                    raise ValueError("Redirect has no destination")
                url = urljoin(url, location)
                continue
            if response.status != 200:
                raise ValueError(f"Fetch HTTP status {response.status}")
            if response.getheader("Content-Encoding", "identity") != "identity":
                raise ValueError("Encoded response unsupported")
            data = bytearray()
            while True:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise TimeoutError("Fetch deadline exceeded")
                sock.settimeout(min(10, remaining))
                chunk = response.read1(min(65536, MAX_BYTES + 1 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
                if len(data) > MAX_BYTES:
                    raise ValueError("Response exceeds byte limit")
            return Fetched(url, response.getheader("Content-Type", ""), bytes(data))
        finally:
            connection.close()
            sock.close()
    raise ValueError("Redirect limit exceeded")


class WebFetcher:
    async def fetch(self, url: str) -> Fetched:
        async with asyncio.timeout(45):
            return await asyncio.to_thread(fetch_sync, url)
