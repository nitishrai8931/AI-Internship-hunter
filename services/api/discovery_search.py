from datetime import date
from typing import Annotated, Literal
from uuid import UUID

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
    company: Term | None = None
    preferred_skill: Term | None = None
    published_since: date | None = None
    verified_hours: int = Field(default=24, ge=1, le=24)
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
    for key in ("title", "company", "location", "experience"):
        value = getattr(filters, key)
        if value:
            query = query.where(p[key].astext.icontains(value, autoescape=True))
    for key in ("mode", "kind"):
        value = getattr(filters, key)
        if value:
            query = query.where(p[key].astext == value)
    query = query.where(
        jobs.c.verified
        > func.now() - func.make_interval(0, 0, 0, 0, filters.verified_hours)
    )
    if filters.published_since:
        query = query.where(
            func.substr(p["published"].astext, 1, 10)
            >= filters.published_since.isoformat()
        )
    if filters.preferred_skill:
        query = query.where(
            p["preferred"].contains([filters.preferred_skill.casefold()])
        )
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


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    location: Term | None = None
    mode: Literal["remote", "hybrid", "onsite"] | None = None
    kind: Term | None = None


def rank(rows, facts, uncertain, prefs):
    from .matching import match

    results = []
    memo = {}
    for row in rows:
        p = row["payload"]
        description = "\n".join(
            [
                p.get("description") or "",
                p.get("experience") or "",
                "Required: " + ", ".join(p.get("required") or []),
                "Preferred: " + ", ".join(p.get("preferred") or []),
            ]
        )[:8000]
        if description not in memo:
            memo[description] = match(description, facts, uncertain)
        result = memo[description]
        factors = {}
        for key, value in prefs.model_dump(exclude_none=True).items():
            factors[key] = (
                None if not p.get(key) else value.casefold() == p[key].casefold()
            )
        known = [v for v in factors.values() if v is not None]
        score = result.score
        if score is not None and known:
            score = round(0.8 * score + 20 * sum(known) / len(known), 2)
        results.append(
            {
                "id": row["id"],
                "score": score,
                "preferences": factors,
                "evidence": result.model_dump(mode="json", exclude={"suggestions"}),
            }
        )
    return sorted(
        results, key=lambda r: (r["score"] is None, -(r["score"] or 0), r["id"])
    )


@router.get("/api/v1/resumes/{resume_id}/internships", tags=["Discovery"])
def recommendations(
    resume_id: UUID,
    identity: Annotated[tuple, Depends(sessions.current_user, scope="function")],
    preferences: Annotated[Preferences, Query()],
):
    from .match_api import get_draft
    from .matching import Reference, VerifiedFact

    conn, actor = identity
    draft = get_draft(conn, actor, resume_id)
    rows = search(conn, Filters(size=50))
    facts = []
    if rows:
        evidence = conn.execute(
            text("""
            SELECT c.category,c.value,e.block_id,e.start_offset,e.end_offset
            FROM app.resume_extraction_claims c JOIN app.resume_extraction_evidence e
            ON e.claim_id=c.id AND e.user_id=c.user_id
            WHERE c.draft_id=:draft AND c.user_id=:actor AND e.start_offset>=0
              AND e.end_offset>e.start_offset ORDER BY c.ordinal,e.block_id,e.start_offset LIMIT 500
        """),
            {"draft": draft.id, "actor": actor},
        )
        facts = [
            VerifiedFact(
                category=r.category,
                value=r.value,
                evidence=Reference(
                    block_id=r.block_id, start=r.start_offset, end=r.end_offset
                ),
            )
            for r in evidence
        ]
    return JSONResponse(
        {
            "version": "relevance-1",
            "live_sources_configured": bool(LIVE),
            "items": rank(rows, facts, draft.uncertain, preferences),
        },
        headers=sessions.NO_STORE,
    )
