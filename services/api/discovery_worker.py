"""Credential-free, one-page offline Greenhouse fixture worker."""

import html
import json
import signal
import socket
import ssl
import sys
from html.parser import HTMLParser
from http.client import HTTPResponse
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field

from .discovery import Unavailable
from .discovery_transport import Response, Row

HOST = "fixtures.invalid"
CAP = 65536


class Plain(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


class BoardJob(BaseModel):
    id: int = Field(strict=True, gt=0)
    title: str = Field(max_length=180, min_length=1)
    location: dict[str, str] | None = None
    content: str | None = None
    first_published: AwareDatetime | None = None
    absolute_url: str = Field(pattern=r"^https://fixtures\.invalid/[0-9]+$")
    metadata: dict[str, str] = Field(default_factory=dict)


class Board(BaseModel):
    jobs: list[BoardJob] = Field(max_length=50)


def normalize(body: bytes) -> Response:
    try:
        if len(body) > CAP:
            raise Unavailable("size")
        rows = []
        for item in Board.model_validate_json(body).jobs:
            if item.absolute_url != f"https://{HOST}/{item.id}":
                raise Unavailable("identifier")
            parser = Plain()
            parser.feed(html.unescape(item.content or ""))
            parser.close()
            row = Row(
                external_id=f"gh-fixture-{item.id}",
                title="[TEST] " + item.title,
                company="Fictional Greenhouse fixture",
                location=(item.location or {}).get("name"),
                description=" ".join(parser.parts).strip() or None,
                kind=item.metadata.get("type"),
                mode=item.metadata.get("mode"),
                published=item.first_published,
                application_url=item.absolute_url,
            )
            rows.append(row.model_dump(mode="json"))
        result = json.dumps(rows).encode()
        if len(result) > CAP:
            raise Unavailable("size")
        return Response(body=result)
    except (ValueError, TypeError):
        raise Unavailable("invalid board") from None


def deadline(*_):
    raise TimeoutError


def receive(channel: socket.socket, ca: str, host: Literal["fixtures.invalid"] = HOST):
    """Only accept a preconnected local Unix socket. No DNS or IP route."""
    if host != HOST or channel.family != socket.AF_UNIX:
        raise Unavailable("destination")
    context = ssl.create_default_context(cadata=ca)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    previous = signal.signal(signal.SIGALRM, deadline)
    try:
        signal.alarm(5)
        channel.settimeout(2)
        with context.wrap_socket(channel, server_hostname=HOST) as peer:
            peer.sendall(
                b"GET /fixture/jobs HTTP/1.1\r\nHost: fixtures.invalid\r\nConnection: close\r\n\r\n"
            )
            with HTTPResponse(peer) as reply:
                reply.begin()
                if reply.status in (429, 503):
                    return Response(
                        body=b"",
                        status=reply.status,
                        retry_after=reply.getheader("Retry-After"),
                    )
                if (
                    reply.status != 200
                    or reply.headers.get_content_type() != "application/json"
                    or reply.getheader("Content-Encoding")
                ):
                    raise Unavailable("response")
                body = bytearray()
                while chunk := reply.read(4096):
                    body.extend(chunk)
                    if len(body) > CAP:
                        raise Unavailable("size")
                if reply.length:
                    raise Unavailable("truncated")
                return normalize(bytes(body))
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


if __name__ == "__main__":
    try:
        signal.signal(signal.SIGALRM, deadline)
        signal.alarm(5)
        page = normalize(sys.stdin.buffer.read(CAP + 1))
        sys.stdout.buffer.write(page.body)
    except (Unavailable, OSError, ValueError, RecursionError):
        sys.exit("fixture rejected")
