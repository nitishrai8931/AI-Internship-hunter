"""Offline discovery. All free text must be rendered as plain text."""

from datetime import datetime, timedelta
from typing import Literal, Protocol
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator


class Contract(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        hide_input_in_errors=True,
        str_strip_whitespace=True,
    )


class Source(Contract):
    name: str
    url: str | None
    approved: bool
    access: str
    per_minute: int
    attribution: str
    retention: str
    terms: str
    operations: tuple[str, ...]
    reviewed: str


FIXTURE = Source(
    name="synthetic",
    url=None,
    approved=True,
    access="offline only",
    per_minute=30,
    attribution="Synthetic test data only",
    retention="test lifecycle",
    terms="fictional fixtures only",
    operations=("fetch", "normalize"),
    reviewed="2026-12-28",
)
REGISTRY = (FIXTURE,)


class Config(Contract):
    source: str
    size: int = Field(default=3, ge=1, le=6, strict=True)


class Listing(Contract):
    id: UUID
    source: str
    external_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")
    title: str = Field(min_length=1, max_length=200)
    company: str | None = None
    description: str | None = Field(default=None, min_length=1, max_length=12000)
    kind: str | None = None
    required: tuple[str, ...] | None = None
    preferred: tuple[str, ...] | None = None
    experience: str | None = None
    location: str | None = None
    mode: Literal["remote", "hybrid", "onsite"] | None = None
    compensation: str | None = None
    stipend: int | None = Field(default=None,strict=True,ge=0,le=10000000)
    duration_months: int | None = Field(default=None,strict=True,ge=1,le=36)
    currency: str | None = Field(default=None, pattern="^[A-Z]{3}$")
    application_url: str | None = Field(
        default=None, pattern=r"^https://fixtures\.invalid/[a-z0-9-]+$"
    )
    published: AwareDatetime | None = None
    expires: AwareDatetime | None = None
    verified: AwareDatetime
    attribution: str
    status: Literal["expired", "unknown", "active"]
    synthetic: Literal[True] = True

    @field_validator("title", "location", "company", "description")
    @classmethod
    def clean(cls, value):
        if value is None:
            return None
        if not value or any(ord(c) < 32 and c not in "\n\r\t" for c in value):
            raise ValueError("invalid text")
        return " ".join(value.split())

    @field_validator("required", "preferred")
    @classmethod
    def skills(cls, value):
        if value is None:
            return None
        return tuple(
            sorted({" ".join(s.casefold().split()) for s in value if s.strip()})
        )


class Page(Contract):
    items: tuple[Listing, ...]
    cursor: int | None
    remaining: int
    reset: AwareDatetime


class Unavailable(Exception):
    pass


class Limited(Unavailable):
    def __init__(self, reset):
        self.reset = reset
        super().__init__("source limited")


class Adapter(Protocol):
    source: Source
    config: Config

    def fetch(self, now: datetime, cursor: int = 0) -> Page: ...
    def normalize(self, row: dict, now: datetime) -> Listing: ...


ROLES = (
    ("backend", "Backend", "SQL"),
    ("mern", "Full-stack MERN", "React"),
    ("python", "Python", "Python"),
    ("linux", "Linux Administration", "Linux"),
    ("swe", "Software Engineering", "Git"),
    ("ml", "Machine Learning", "PyTorch"),
)


class Synthetic:
    source = FIXTURE

    def __init__(self, config: Config):
        if (
            config.source != FIXTURE.name
            or FIXTURE not in REGISTRY
            or not FIXTURE.approved
        ):
            raise PermissionError("source unavailable")
        self.config = config
        self.reset = None
        self.calls = 0

    def normalize(self, row, now):
        expiry = row.get("expires")
        return Listing(
            **row,
            id=uuid5(NAMESPACE_URL, f"synthetic:{row['external_id']}"),
            source=self.source.name,
            verified=now,
            attribution=self.source.attribution,
            status="unknown"
            if expiry is None
            else "expired"
            if expiry <= now
            else "active",
        )

    def fetch(self, now, cursor=0):
        if type(cursor) is not int or not 0 <= cursor < len(ROLES):
            raise ValueError("invalid cursor")
        if self.reset is None or self.reset <= now:
            self.reset = now + timedelta(minutes=1)
            self.calls = 0
        if self.calls >= self.source.per_minute:
            raise Limited(self.reset)
        self.calls += 1
        end = cursor + self.config.size
        items = tuple(
            self.normalize(
                {
                    "external_id": key,
                    "title": f"[TEST] {title} Intern",
                    "description": f"Fictional training project using {skill}.",
                    "company": "Fixture Labs (fictional)",
                    "required": [skill],
                    "kind": "internship",
                    "mode": "remote",
                    "application_url": f"https://fixtures.invalid/{key}",
                },
                now,
            )
            for key, title, skill in ROLES[cursor:end]
        )
        return Page(
            items=items,
            cursor=end if end < len(ROLES) else None,
            remaining=self.source.per_minute - self.calls,
            reset=self.reset,
        )


def possible_duplicate(a: Listing, b: Listing) -> bool:
    if a.source == b.source:
        return a.external_id == b.external_id
    return bool(
        a.application_url
        and a.company
        and a.application_url == b.application_url
        and a.company == b.company
        and a.title == b.title
    )
