"""Closed offline transport. There is deliberately no socket or provider credential."""

from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from ipaddress import ip_address
from typing import Literal

from pydantic import AwareDatetime, Field, TypeAdapter, ValidationError

from .discovery import Config, Contract, Synthetic, Unavailable


class Endpoint(Contract):
    url: Literal["https://fixtures.invalid/jobs"]
    timeout: int = Field(default=3, ge=1, le=5, strict=True)
    max_pages: int = Field(default=5, ge=1, le=5, strict=True)


def pinned(answers: tuple[str, ...]):
    """Validate all simulated DNS answers once. Never resolve again at connect time."""
    ips = tuple(ip_address(s) for s in answers)
    if not ips or any(not i.is_global or i.is_multicast or i.version != 4 for i in ips):
        raise Unavailable("destination rejected")
    return ips[0]


class Row(Contract):
    external_id: str
    title: str
    company: str | None = None
    description: str | None = None
    location: str | None = None
    kind: Literal["internship"] | None = None
    stipend: int | None = None
    currency: str | None = None
    duration_months: int | None = None
    application_url: str | None = None
    required: tuple[str, ...] | None = None
    preferred: tuple[str, ...] | None = None
    experience: str | None = None
    mode: Literal["remote", "hybrid", "onsite"] | None = None
    published: AwareDatetime | None = None
    expires: AwareDatetime | None = None


class Response(Contract):
    body: bytes
    status: int = 200
    media: str = "application/json"
    elapsed: float = Field(default=0, ge=0)
    retry_after: str | None = None
    addresses: tuple[str, ...] = ("8.8.8.8",)
    peer: str = "8.8.8.8"


class Retry(Unavailable):
    def __init__(self, until):
        self.until = until
        super().__init__("retry later")


def decode(response: Response, now: datetime, endpoint: Endpoint):
    try:
        if (
            pinned(response.addresses) != ip_address(response.peer)
            or response.elapsed > endpoint.timeout
        ):
            raise Unavailable("transport rejected")
        if response.status in (429, 503):
            value = response.retry_after or "60"
            until = (
                now + timedelta(seconds=int(value))
                if value.isdecimal()
                else parsedate_to_datetime(value)
            )
            raise Retry(max(now + timedelta(seconds=1), until))
        if (
            response.status != 200
            or len(response.body) > 65536
            or response.media.split(";")[0].lower() != "application/json"
        ):
            raise Unavailable("response rejected")
        rows = TypeAdapter(list[Row]).validate_json(response.body, strict=True)
        if len(rows) > 50:
            raise Unavailable("page too large")
        adapter = Synthetic(Config(source="synthetic"))
        return [adapter.normalize(row.model_dump(), now) for row in rows]
    except (ValidationError, ValueError, TypeError, OverflowError):
        raise Unavailable("invalid fixture") from None
