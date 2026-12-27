"""Authenticated, private match computation and context-specific suggestions."""
import asyncio
import json
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from . import extract_api, sessions
from .database import cache
from .matching import (
    MatchInput,
    MatchResult,
    Reference,
    VerifiedFact,
    fingerprint,
    match,
    requirements,
)
from .registration import LIMIT

router = APIRouter(prefix="/api/v1/resumes", tags=["Resume intelligence"])
Identity = extract_api.Identity


class MatchResponse(BaseModel):
    match_id: UUID
    result: MatchResult


class Improvements(BaseModel):
    match_id: UUID
    suggestions: list[dict]


def fail(status, message, extra=None):
    raise HTTPException(status, message, headers={**sessions.NO_STORE, **(extra or {})})


@router.get("/{resume_id}/profile-draft", response_model=extract_api.ReviewDraft)
def profile_draft(resume_id: UUID, identity: Identity):
    return extract_api.draft(resume_id, identity)


def get_draft(conn, actor, resume_id):
    row = extract_api.lookup(conn, actor, resume_id)
    if row.status != "completed":
        fail(409, "Verified draft not available")
    d = conn.execute(text("SELECT id,uncertain FROM app.candidate_drafts WHERE job_id=:job AND user_id=:actor"),
                     {"job": row.job_id, "actor": actor}).first()
    if d is None:
        fail(409, "Verified draft not available")
    return d


def compute(conn, actor, resume_id, description):
    d = get_draft(conn, actor, resume_id)
    reqs, unsupported = requirements(description)
    if not any(reqs.values()):
        fail(422, "No supported requirements identified")
    digest = fingerprint(reqs, unsupported)
    # Serialize duplicate requests and per-user quota checks in the request transaction.
    conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(CAST(:actor AS text),73104))"),
                 {"actor": str(actor)})
    params = {"draft": d.id, "actor": actor, "version": "1", "digest": digest}
    existing = conn.execute(text("""
        SELECT id,result FROM app.resume_matches WHERE draft_id=:draft AND user_id=:actor
          AND algorithm_version=:version AND input_digest=:digest
    """), params).first()
    if existing:
        return MatchResponse(match_id=existing.id, result=MatchResult.model_validate_json(json.dumps(existing.result)))
    count = conn.scalar(text("SELECT count(*) FROM app.resume_matches WHERE user_id=:actor"), {"actor": actor})
    if count >= 100:
        fail(409, "Match storage limit reached")
    rows = conn.execute(text("""
        SELECT c.category,c.value,e.block_id,e.start_offset,e.end_offset
        FROM app.resume_extraction_claims c JOIN app.resume_extraction_evidence e
          ON e.claim_id=c.id AND e.user_id=c.user_id
        WHERE c.draft_id=:draft AND c.user_id=:actor ORDER BY c.ordinal
    """), {"draft": d.id, "actor": actor})
    facts = [VerifiedFact(category=r.category, value=r.value, evidence=Reference(
        block_id=r.block_id, start=r.start_offset, end=r.end_offset)) for r in rows]
    result = match(description, facts, d.uncertain)
    params["result"] = result.model_dump_json()
    mid = conn.scalar(text("""
        INSERT INTO app.resume_matches(draft_id,user_id,algorithm_version,input_digest,result)
        VALUES(:draft,:actor,:version,:digest,CAST(:result AS jsonb)) RETURNING id
    """), params)
    return MatchResponse(match_id=mid, result=result)


@router.post("/{resume_id}/matches", response_model=MatchResponse, openapi_extra={
    "requestBody": {"required": True, "content": {"application/json": {"schema": MatchInput.model_json_schema()}}}
})
async def create_match(resume_id: UUID, request: Request, identity: Identity):
    conn, actor = identity
    if not sessions.allowed(request, sessions.csrf(sessions.token_from(request))):
        fail(403, "Request forbidden")
    try:
        wait = await asyncio.to_thread(lambda: int(cache().eval(LIMIT, 1, f"match:v1:{actor}", str(uuid4()), 20)))
    except (RedisError, OSError, ValueError):
        fail(503, "Matching temporarily unavailable")
    if wait:
        fail(429, "Too many requests", {"Retry-After": str(wait)})
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        fail(415, "JSON required")
    body = bytearray()
    try:
        async with asyncio.timeout(10):
            async for chunk in request.stream():
                if len(body) + len(chunk) > 65000:
                    fail(413, "Request too large")
                body.extend(chunk)
        data = MatchInput.model_validate(json.loads(body))
    except (ValueError, UnicodeError, ValidationError, TimeoutError, ClientDisconnect, RecursionError):
        fail(422, "Invalid match request")
    try:
        result = await run_in_threadpool(compute, conn, actor, resume_id, data.job_description)
    except SQLAlchemyError:
        fail(503, "Matching temporarily unavailable")
    return JSONResponse(result.model_dump(mode="json"), headers=sessions.NO_STORE)


@router.get("/{resume_id}/improvements", response_model=Improvements)
def improvements(resume_id: UUID, identity: Identity, match_id: Annotated[UUID, Query()]):
    conn, actor = identity
    d = get_draft(conn, actor, resume_id)
    row = conn.execute(text("""
        SELECT result FROM app.resume_matches WHERE id=:id AND draft_id=:draft AND user_id=:actor
    """), {"id": match_id, "draft": d.id, "actor": actor}).first()
    if row is None:
        fail(404, "Match not found")
    result = MatchResult.model_validate_json(json.dumps(row.result))
    response = Improvements(match_id=match_id, suggestions=[s.model_dump(mode="json") for s in result.suggestions])
    return JSONResponse(response.model_dump(mode="json"), headers=sessions.NO_STORE)
