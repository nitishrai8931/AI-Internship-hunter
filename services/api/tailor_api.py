"""Private versioned resume draft API. Approval never changes source documents."""
import asyncio
import hashlib
import json
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from . import extract_api, sessions
from .database import cache
from .match_api import fail, get_draft
from .matching import MatchResult, Reference
from .registration import LIMIT
from .tailoring import GENERATOR, DeterministicProvider, Fact, render

router = APIRouter(tags=["Tailored resumes"])
Identity = extract_api.Identity


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class Create(Input):
    match_id: UUID


class Revision(Input):
    claim_ids: Annotated[list[UUID], Field(min_length=1, max_length=100)]


def reply(value):
    return JSONResponse(value, headers=sessions.NO_STORE)


def lock(conn):
    conn.execute(text("SELECT app.prune_tailored()"))


def context(conn, actor, source_id, match_id):
    row = conn.execute(text("""
        SELECT m.result,d.missing,d.uncertain FROM app.resume_matches m
        JOIN app.candidate_drafts d ON d.id=m.draft_id AND d.user_id=m.user_id
        WHERE m.id=:m AND m.draft_id=:d AND m.user_id=:u
    """), {"m": match_id, "d": source_id, "u": actor}).first()
    if row is None:
        fail(404, "Match not found")
    facts = conn.execute(text("""
        SELECT c.id,c.category,c.value,e.block_id,e.start_offset,e.end_offset
        FROM app.resume_extraction_claims c JOIN app.resume_extraction_evidence e
        ON e.claim_id=c.id AND e.user_id=c.user_id
        WHERE c.draft_id=:d AND c.user_id=:u ORDER BY c.ordinal
    """), {"d": source_id, "u": actor})
    facts = [Fact(id=r.id, category=r.category, value=r.value, evidence=Reference(
        block_id=r.block_id, start=r.start_offset, end=r.end_offset)) for r in facts]
    result = MatchResult.model_validate_json(json.dumps(row.result))
    missing = list(dict.fromkeys([*row.missing, *(r.requirement for c in result.components.values()
        for r in c.requirements if r.state == "missing")]))
    uncertain = list(dict.fromkeys([*row.uncertain, *(r.requirement for c in result.components.values()
        for r in c.requirements if r.state == "uncertain")]))
    return facts, result, missing, uncertain


def root(conn, actor, draft_id):
    row = conn.execute(text("""
        SELECT id,match_id,source_draft_id,created_at,expires_at FROM app.tailored_resumes
        WHERE id=:d AND user_id=:u
    """), {"d": draft_id, "u": actor}).first()
    if row is None:
        fail(404, "Draft not found")
    return row


def version(conn, actor, draft_id, version_id):
    d = root(conn, actor, draft_id)
    v = conn.execute(text("""
        SELECT v.id,v.version_no,v.claim_ids,a.approved_at FROM app.tailored_versions v
        LEFT JOIN app.tailored_approvals a ON a.version_id=v.id AND a.user_id=v.user_id
        WHERE v.id=:v AND v.draft_id=:d AND v.user_id=:u
    """), {"v": version_id, "d": draft_id, "u": actor}).first()
    if v is None:
        fail(404, "Version not found")
    facts, result, missing, uncertain = context(conn, actor, d.source_draft_id, d.match_id)
    try:
        ids = [UUID(i) for i in v.claim_ids]
        doc = render(facts, ids, result, missing, uncertain)
    except (ValueError, TypeError):
        fail(409, "Draft evidence unavailable")
    return v, facts, ids, doc


def append_version(conn, actor, draft_id, ids, facts, result, missing, uncertain):
    try:
        render(facts, ids, result, missing, uncertain)
    except ValueError:
        fail(422, "Selection contains unsupported claims")
    encoded = json.dumps([str(i) for i in ids], separators=(",", ":"))
    digest = hashlib.sha256(encoded.encode()).digest()
    params = {"d": draft_id, "u": actor, "digest": digest}
    old = conn.execute(text("""
        SELECT id,version_no FROM app.tailored_versions WHERE draft_id=:d AND user_id=:u AND content_digest=:digest
    """), params).first()
    if old:
        return {"version_id": str(old.id), "version": old.version_no}
    number = conn.scalar(text("""
        SELECT coalesce(max(version_no),0)+1 FROM app.tailored_versions WHERE draft_id=:d AND user_id=:u
    """), params)
    if number > 50:
        fail(409, "Version limit reached")
    params.update(n=number, ids=encoded)
    vid = conn.scalar(text("""
        INSERT INTO app.tailored_versions(draft_id,user_id,version_no,claim_ids,content_digest)
        VALUES(:d,:u,:n,CAST(:ids AS jsonb),:digest) RETURNING id
    """), params)
    return {"version_id": str(vid), "version": number}


def create(conn, actor, resume_id, data):
    lock(conn)
    source = get_draft(conn, actor, resume_id)
    facts, result, missing, uncertain = context(conn, actor, source.id, data.match_id)
    ids = DeterministicProvider().select(facts, result)
    if not ids:
        fail(409, "No supported evidence available")
    params = {"u": actor, "m": data.match_id, "s": source.id, "g": GENERATOR}
    existing = conn.scalar(text("""
        SELECT id FROM app.tailored_resumes WHERE match_id=:m AND user_id=:u AND generator_version=:g
    """), params)
    if existing:
        did = existing
    else:
        count = conn.scalar(text("SELECT count(*) FROM app.tailored_resumes WHERE user_id=:u"), params)
        if count >= 100:
            fail(409, "Draft limit reached")
        did = conn.scalar(text("""
            INSERT INTO app.tailored_resumes(user_id,match_id,source_draft_id,generator_version)
            VALUES(:u,:m,:s,:g) RETURNING id
        """), params)
    return {"draft_id": str(did), **append_version(conn, actor, did, ids, facts, result, missing, uncertain)}


def revise(conn, actor, draft_id, data):
    lock(conn)
    d = root(conn, actor, draft_id)
    facts, result, missing, uncertain = context(conn, actor, d.source_draft_id, d.match_id)
    return {"draft_id": str(d.id), **append_version(conn, actor, d.id, data.claim_ids,
                                                   facts, result, missing, uncertain)}


def approve(conn, actor, draft_id, version_id):
    lock(conn)
    v, _, _, _ = version(conn, actor, draft_id, version_id)
    conn.execute(text("""
        INSERT INTO app.tailored_approvals(version_id,user_id) VALUES(:v,:u)
        ON CONFLICT (version_id) DO NOTHING
    """), {"v": v.id, "u": actor})
    return {"version_id": str(v.id), "approved": True}


def remove(conn, actor, draft_id):
    lock(conn)
    if not conn.scalar(text("SELECT app.delete_tailored(:d)"), {"d": draft_id}):
        fail(404, "Draft not found")
    return {"deleted": True}


async def mutate(request, identity, operation, args, schema=None):
    conn, actor = identity
    if not sessions.allowed(request, sessions.csrf(sessions.token_from(request))):
        fail(403, "Request forbidden")
    try:
        wait = await asyncio.to_thread(lambda: int(cache().eval(LIMIT, 1, f"tailor:v1:{actor}", str(uuid4()), 20)))
    except (RedisError, OSError, ValueError):
        fail(503, "Draft service temporarily unavailable")
    if wait:
        fail(429, "Too many requests", {"Retry-After": str(wait)})
    if schema:
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            fail(415, "JSON required")
        body = bytearray()
        try:
            async with asyncio.timeout(10):
                async for chunk in request.stream():
                    if len(body) + len(chunk) > 16000:
                        fail(413, "Request too large")
                    body.extend(chunk)
            data = schema.model_validate_json(body)
        except (ValidationError, ValueError, TimeoutError, ClientDisconnect, RecursionError):
            fail(422, "Invalid draft request")
        args = (*args, data)
    try:
        result = await run_in_threadpool(operation, conn, actor, *args)
    except SQLAlchemyError:
        fail(503, "Draft service temporarily unavailable")
    return reply(result)


@router.post("/api/v1/resumes/{resume_id}/tailored-drafts", openapi_extra={"requestBody": {"required": True, "content": {"application/json": {"schema": Create.model_json_schema()}}}})
async def create_draft(resume_id: UUID, request: Request, identity: Identity):
    return await mutate(request, identity, create, (resume_id,), Create)


@router.get("/api/v1/resumes/{resume_id}/tailored-drafts")
def list_drafts(resume_id: UUID, identity: Identity):
    conn, actor = identity
    source = get_draft(conn, actor, resume_id)
    rows = conn.execute(text("""
        SELECT id,match_id,created_at,expires_at FROM app.tailored_resumes
        WHERE source_draft_id=:s AND user_id=:u ORDER BY created_at DESC
    """), {"s": source.id, "u": actor})
    return reply({"drafts": [{"id": str(r.id), "match_id": str(r.match_id),
        "created_at": r.created_at.isoformat(), "expires_at": r.expires_at.isoformat()} for r in rows]})


@router.get("/api/v1/tailored-drafts/{draft_id}")
def get_versions(draft_id: UUID, identity: Identity):
    conn, actor = identity
    d = root(conn, actor, draft_id)
    rows = conn.execute(text("""
        SELECT v.id,v.version_no,a.approved_at FROM app.tailored_versions v
        LEFT JOIN app.tailored_approvals a ON a.version_id=v.id AND a.user_id=v.user_id
        WHERE v.draft_id=:d AND v.user_id=:u ORDER BY v.version_no
    """), {"d": draft_id, "u": actor})
    return reply({"id": str(d.id), "match_id": str(d.match_id), "expires_at": d.expires_at.isoformat(),
        "versions": [{"id": str(v.id), "version": v.version_no,
                      "approved": v.approved_at is not None} for v in rows]})


@router.post("/api/v1/tailored-drafts/{draft_id}/versions", openapi_extra={"requestBody": {"required": True, "content": {"application/json": {"schema": Revision.model_json_schema()}}}})
async def new_version(draft_id: UUID, request: Request, identity: Identity):
    return await mutate(request, identity, revise, (draft_id,), Revision)


@router.get("/api/v1/tailored-drafts/{draft_id}/versions/{version_id}")
def get_version(draft_id: UUID, version_id: UUID, identity: Identity):
    conn, actor = identity
    v, _, _, doc = version(conn, actor, draft_id, version_id)
    return reply({"id": str(v.id), "version": v.version_no, "approved": v.approved_at is not None,
                  "document": doc.model_dump(mode="json")})


@router.get("/api/v1/tailored-drafts/{draft_id}/versions/{version_id}/comparison")
def compare(draft_id: UUID, version_id: UUID, identity: Identity):
    conn, actor = identity
    _, facts, ids, _ = version(conn, actor, draft_id, version_id)
    return reply({"selected": [str(i) for i in ids], "omitted": [f.model_dump(mode="json") for f in facts if f.id not in ids],
                  "basis": "Extracted source claims. Original file formatting is not compared."})


@router.get("/api/v1/tailored-drafts/{draft_id}/versions/{version_id}/quality")
def quality(draft_id: UUID, version_id: UUID, identity: Identity):
    conn, actor = identity
    _, _, _, doc = version(conn, actor, draft_id, version_id)
    return reply(doc.quality.model_dump(mode="json"))


@router.post("/api/v1/tailored-drafts/{draft_id}/versions/{version_id}/approve")
async def approve_version(draft_id: UUID, version_id: UUID, request: Request, identity: Identity):
    return await mutate(request, identity, approve, (draft_id, version_id))


@router.delete("/api/v1/tailored-drafts/{draft_id}")
async def delete_draft(draft_id: UUID, request: Request, identity: Identity):
    return await mutate(request, identity, remove, (draft_id,))
