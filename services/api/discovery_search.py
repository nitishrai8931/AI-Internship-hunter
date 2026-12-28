"""Authenticated shared catalog. Live source registry intentionally empty."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, func, select, text

from . import sessions
from .discovery_models import jobs

router = APIRouter()
LIVE: tuple[str, ...] = ()
Term = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[^\x00-\x1f]+$")]


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: Term | None = None
    location: Term | None = None
    mode: Literal["remote", "hybrid", "onsite"] | None = None
    kind: Term = "internship"
    skill: Term | None = None
    experience: Term | None = None
    page: int = Field(default=1, ge=1, le=100)
    size: int = Field(default=20, ge=1, le=50)


def availability():
    expiry = text("(payload->>'expires')::timestamptz <= now()")
    return case(
        (jobs.c.status == "expired", "expired"),
        (expiry, "expired"),
        (jobs.c.status == "unknown", "unknown"),
        (
            (jobs.c.source == "synthetic")
            & (jobs.c.verified <= func.now() - text("interval '24 hours'")),
            "stale",
        ),
        (
            (jobs.c.source == "synthetic")
            & (jobs.c.payload["expires"].astext.is_not(None)),
            "active",
        ),
        else_="unknown",
    )


def search(conn, filters, *, fixtures=False):
    p = jobs.c.payload
    query = select(jobs.c.id, jobs.c.source, jobs.c.external_id, p).where(
        jobs.c.source.in_(("synthetic",) if fixtures else LIVE),
        p["synthetic"].as_boolean() == fixtures,
        availability() == "active",
    )
    for key in ("title", "location", "experience"):
        value = getattr(filters, key)
        if value:
            query = query.where(p[key].astext.icontains(value, autoescape=True))
    for key in ("mode", "kind"):
        value = getattr(filters, key)
        if value:
            query = query.where(p[key].astext == value)
    if filters.skill:
        query = query.where(p["required"].contains([filters.skill.casefold()]))
    return [
        {**row, "id": str(row["id"])}
        for row in conn.execute(
            query.order_by(jobs.c.verified.desc(), jobs.c.id)
            .offset((filters.page - 1) * filters.size)
            .limit(filters.size)
        ).mappings()
    ]


@router.get("/api/v1/internships", tags=["Discovery"])
def internships(
    identity: Annotated[tuple, Depends(sessions.current_user, scope="function")],
    filters: Annotated[Filters, Query()],
):
    return JSONResponse(
        {"live_sources_configured": bool(LIVE), "items": search(identity[0], filters)},
        headers=sessions.NO_STORE,
    )
