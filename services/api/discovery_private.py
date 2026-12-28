"""Private, replaceable settings and offline schedule inspection."""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from redis.exceptions import RedisError
from sqlalchemy import delete, func, select, text, update
from starlette.requests import ClientDisconnect

from . import sessions
from .database import cache
from .discovery_models import runs, saved
from .discovery_search import Filters, Term, search
from .profiles import record
from .registration import LIMIT

router = APIRouter(prefix="/api/v1/discovery", tags=["Private discovery"])


class Choices(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    technologies: list[Term] = Field(default_factory=list, max_length=12)
    roles: list[Term] = Field(default_factory=list, max_length=8)
    locations: list[Term] = Field(default_factory=list, max_length=8)
    categories: list[Term] = Field(default_factory=list, max_length=8)
    mode: Literal["remote", "hybrid", "onsite"] | None = None
    duration_months: int | None = Field(default=None, ge=1, le=36)
    minimum_stipend: int | None = Field(default=None, ge=0, le=10000000)
    currency: str | None = Field(default=None, pattern="^[A-Z]{3}$")


class Saved(Filters):
    hours: int | None = Field(default=None, ge=1, le=168, strict=True)


def fail(code):
    raise HTTPException(code, "Discovery request rejected", headers=sessions.NO_STORE)


def guard(
    request: Request,
    identity: Annotated[tuple, Depends(sessions.current_user, scope="function")],
):
    conn, actor = identity
    if request.method != "GET" and not sessions.allowed(
        request, sessions.csrf(sessions.token_from(request))
    ):
        fail(403)
    try:
        if cache().eval(LIMIT, 1, f"discovery:v1:{actor}", str(uuid4()), 120):
            fail(429)
    except RedisError:
        fail(503)
    if request.method != "GET":
        conn.execute(
            text(
                "SELECT pg_advisory_xact_lock(hashtextextended(CAST(:id AS text),4402))"
            ),
            {"id": str(actor)},
        )
        conn.execute(
            delete(saved).where(saved.c.user_id == actor, saved.c.expires <= func.now())
        )
    return identity


Private = Annotated[tuple, Depends(guard, scope="function")]
Page = Annotated[int, Query(ge=1, le=100)]


async def body(request: Request):
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        fail(415)
    data = bytearray()
    try:
        async for chunk in request.stream():
            if len(data) + len(chunk) > 8192:
                fail(413)
            data.extend(chunk)
        model = Choices if request.url.path.endswith("/preferences") else Saved
        value = model.model_validate_json(data, strict=True)
        if (value.minimum_stipend is None) != (value.currency is None):
            fail(422)
        return value
    except (ValidationError, ClientDisconnect):
        fail(422)


def reply(data):
    return JSONResponse(data, headers=sessions.NO_STORE)


def owned(actor, kind="search"):
    return (
        (saved.c.user_id == actor)
        & (saved.c.kind == kind)
        & (saved.c.expires > func.now())
    )


def lookup(conn, actor, key):
    item = conn.execute(select(saved).where(owned(actor), saved.c.id == key)).first()
    if item is None:
        fail(404)
    return item


@router.get("/preferences")
def preferences(identity: Private):
    conn, actor = identity
    return reply(
        conn.scalar(select(saved.c.payload).where(owned(actor, "preferences"))) or {}
    )


@router.put("/preferences")
def replace_preferences(identity: Private, value: Annotated[Choices, Depends(body)]):
    conn, actor = identity
    conn.execute(delete(saved).where(owned(actor, "preferences")))
    conn.execute(
        saved.insert().values(
            id=uuid4(),
            user_id=actor,
            kind="preferences",
            payload=value.model_dump(),
            expires=datetime.now(UTC) + timedelta(days=180),
        )
    )
    record(conn, actor, "discovery.preferences")
    return reply(value.model_dump())


@router.delete("/preferences")
def remove_preferences(identity: Private):
    conn, actor = identity
    conn.execute(delete(saved).where(owned(actor, "preferences")))
    record(conn, actor, "discovery.preferences_deleted")
    return Response(status_code=204, headers=sessions.NO_STORE)


@router.get("/searches")
def searches(identity: Private, page: Page = 1):
    conn, actor = identity
    rows = conn.execute(
        select(saved)
        .where(owned(actor))
        .order_by(saved.c.id)
        .limit(10)
        .offset((page - 1) * 10)
    )
    return reply(
        [
            {
                "id": str(r.id),
                "filters": r.payload,
                "hours": r.hours,
                "expires": r.expires.isoformat(),
            }
            for r in rows
        ]
    )


def values(value):
    now = datetime.now(UTC)
    return {
        "payload": value.model_dump(mode="json", exclude={"hours"}),
        "hours": value.hours,
        "due": now + timedelta(hours=value.hours) if value.hours else None,
        "expires": now + timedelta(days=180),
    }


@router.post("/searches")
def create(identity: Private, value: Annotated[Saved, Depends(body)]):
    conn, actor = identity
    if conn.scalar(select(func.count()).select_from(saved).where(owned(actor))) >= 10:
        fail(409)
    key = uuid4()
    conn.execute(
        saved.insert().values(id=key, user_id=actor, kind="search", **values(value))
    )
    record(conn, actor, "discovery.created")
    return reply({"id": str(key)})


@router.put("/searches/{key}")
def replace(key: UUID, identity: Private, value: Annotated[Saved, Depends(body)]):
    conn, actor = identity
    lookup(conn, actor, key)
    conn.execute(
        update(saved).where(owned(actor), saved.c.id == key).values(**values(value))
    )
    conn.execute(delete(runs).where(runs.c.search_id == key, runs.c.user_id == actor))
    record(conn, actor, "discovery.replaced")
    return reply({"id": str(key)})


@router.delete("/searches/{key}")
def remove(key: UUID, identity: Private):
    conn, actor = identity
    lookup(conn, actor, key)
    conn.execute(delete(saved).where(owned(actor), saved.c.id == key))
    record(conn, actor, "discovery.deleted")
    return Response(status_code=204, headers=sessions.NO_STORE)


@router.get("/searches/{key}/run")
def execute(key: UUID, identity: Private, page: Page = 1):
    conn, actor = identity
    filters = Filters.model_validate(lookup(conn, actor, key).payload)
    return reply(search(conn, filters.model_copy(update={"page": page})))


@router.get("/searches/{key}/status")
def status(key: UUID, identity: Private, page: Page = 1):
    conn, actor = identity
    item = lookup(conn, actor, key)
    rows = conn.execute(
        select(runs.c.scheduled, runs.c.state, runs.c.tries, runs.c.hits)
        .where(
            runs.c.user_id == actor,
            runs.c.search_id == key,
            runs.c.scheduled > func.now() - text("interval '30 days'"),
        )
        .order_by(runs.c.scheduled.desc())
        .limit(10)
        .offset((page - 1) * 10)
    )
    return reply(
        {
            "next": item.due.isoformat() if item.due else None,
            "offline": True,
            "history": [
                {
                    "scheduled": r.scheduled.isoformat(),
                    "state": r.state,
                    "tries": r.tries,
                    "hits": r.hits,
                }
                for r in rows
            ],
        }
    )
