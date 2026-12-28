from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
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
    minimum_stipend: int | None = Field(default=None, ge=0, le=10000000)
    currency: str | None = Field(default=None, pattern="^[A-Z]{3}$")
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


def search(conn, filters, *, fixtures=False, skill_hints=()):
    from sqlalchemy.dialects.postgresql import array

    p = jobs.c.payload
    query = select(
        jobs.c.id,
        jobs.c.source,
        jobs.c.external_id,
        p,
        func.extract("epoch", func.now() - jobs.c.verified).label("age"),
    ).where(
        jobs.c.source.in_(("synthetic",) if fixtures else LIVE),
        p["synthetic"].as_boolean() == fixtures,
        availability() == "active",
    )
    if filters.minimum_stipend is not None:
        query = query.where(
            p["currency"].astext == filters.currency,
            p["stipend"].as_integer() >= filters.minimum_stipend,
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
    ordering = [jobs.c.verified.desc(), jobs.c.id]
    if skill_hints:
        overlap = p["required"].has_any(array(list(skill_hints[:16])))
        ordering.insert(0, overlap.desc().nullslast())
    return [
        {**row, "id": str(row["id"]), "age": float(row["age"])}
        for row in conn.execute(
            query.order_by(*ordering)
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
    search_id: UUID | None = None
    page: int = Field(default=1, ge=1, le=10)
    model_config = ConfigDict(extra="forbid")
    location: Term | None = None
    mode: Literal["remote", "hybrid", "onsite"] | None = None
    kind: Term | None = None


def rank(rows, facts, uncertain, prefs, choices=None):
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
        for key, value in prefs.model_dump(
            exclude_none=True, exclude={"search_id", "page"}
        ).items():
            factors[key] = (
                None if not p.get(key) else value.casefold() == p[key].casefold()
            )
        if choices:
            if choices.get("mode") and not prefs.mode:
                factors["mode"] = (
                    None if not p.get("mode") else p["mode"] == choices["mode"]
                )
            for field, key in (
                ("roles", "title"),
                ("locations", "location"),
                ("categories", "kind"),
            ):
                if choices.get(field):
                    factors[field] = (
                        None
                        if not p.get(key)
                        else any(
                            v.casefold() in p[key].casefold() for v in choices[field]
                        )
                    )
            if choices.get("technologies"):
                skills = (p.get("required") or []) + (p.get("preferred") or [])
                factors["technologies"] = (
                    None
                    if not skills
                    else any(t.casefold() in skills for t in choices["technologies"])
                )
            if choices.get("duration_months"):
                factors["duration"] = (
                    None
                    if not p.get("duration_months")
                    else p["duration_months"] == choices["duration_months"]
                )
            if choices.get("minimum_stipend") is not None:
                factors["stipend"] = (
                    None
                    if p.get("stipend") is None
                    or choices["currency"] != p.get("currency")
                    else p["stipend"] >= choices["minimum_stipend"]
                )
        known = [v for v in factors.values() if v is not None]
        score = result.score
        if score is not None and known:
            score = round(0.8 * score + 20 * sum(known) / len(known), 2)
        freshness = max(0, min(1, 1 - row.get("age", 0) / 86400))
        if score is not None and "age" in row:
            score = round(0.95 * score + 5 * freshness, 2)
        results.append(
            {
                "id": row["id"],
                "score": score,
                "preferences": factors,
                "freshness": round(freshness, 4),
                "evidence": result.model_dump(mode="json", exclude={"suggestions"}),
            }
        )
    return sorted(
        results, key=lambda r: (r["score"] is None, -(r["score"] or 0), r["id"])
    )


@router.get("/api/v1/resumes/{resume_id}/internships", tags=["Discovery"])
def recommendations(
    request: Request,
    resume_id: UUID,
    identity: Annotated[tuple, Depends(sessions.current_user, scope="function")],
    preferences: Annotated[Preferences, Query()],
):
    from .match_api import get_draft
    from .matching import Reference, VerifiedFact

    conn, actor = identity
    draft = get_draft(conn, actor, resume_id)
    from .discovery_models import saved
    from .discovery_private import guard, lookup, owned

    guard(request, identity)
    choices = conn.scalar(select(saved.c.payload).where(owned(actor, "preferences")))
    filters = Filters()
    if preferences.search_id:
        filters = Filters.model_validate(
            lookup(conn, actor, preferences.search_id).payload
        )
    window = filters.model_copy(update={"page": 1, "size": 200})
    facts = []
    if LIVE:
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
    hints = sorted(
        {
            f.value.strip().casefold()
            for f in facts
            if f.category == "technical_skills" and len(f.value) <= 80
        }
    )
    rows = search(conn, window, skill_hints=hints)
    return JSONResponse(
        {
            "version": "relevance-2",
            "retrieval": "skills-first-1",
            "live_sources_configured": bool(LIVE),
            "items": rank(rows, facts, draft.uncertain, preferences, choices)[
                (preferences.page - 1) * 20 : preferences.page * 20
            ],
        },
        headers=sessions.NO_STORE,
    )
