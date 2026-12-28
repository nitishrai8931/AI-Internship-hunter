"""Private offline preparation. There is no delivery or submission path."""

import hashlib
import json
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field, ValidationError
from redis.exceptions import RedisError
from sqlalchemy import func, select, text
from starlette.requests import ClientDisconnect

from . import sessions
from .application_models import drafts, history
from .database import cache
from .discovery import FIXTURE
from .discovery_models import jobs, sources
from .discovery_search import availability
from .extract_api import lookup
from .match_api import fail, get_draft
from .matching import VerifiedFact, match
from .profiles import record
from .registration import LIMIT
from .tailor_api import Input, lock, reply, root, version
from .tailoring import Fact

router = APIRouter(
    prefix="/api/v1/application-drafts", tags=["Offline application preparation"]
)
State = Literal["draft", "needs_review", "approved", "discarded", "invalidated"]


class Create(Input):
    resume_id: UUID
    version_id: UUID
    opportunity: UUID | Literal["practice-python"]


class Decision(Input):
    seq: int = Field(ge=1, le=100, strict=True)


class Revision(Decision):
    claim_ids: list[UUID] = Field(min_length=1, max_length=100)


class Snapshot(Input):
    opportunity: UUID | Literal["practice-python"]
    external_id: str = Field(max_length=120, min_length=1)
    title: str = Field(max_length=200, min_length=1)
    employer: str = Field(max_length=200, min_length=1)
    requirements: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(
        max_length=50
    )
    fingerprint: str | None = None
    source: Literal["synthetic"] = "synthetic"
    attribution: str = FIXTURE.attribution
    status: Literal["practice", "active"]


class Material(Input):
    claims: list[Fact]
    missing: list[str]
    uncertain: list[str]
    supported: list[str]
    unsupported_requirements: bool


def access(
    request: Request,
    identity: Annotated[tuple, Depends(sessions.current_user, scope="function")],
):
    conn, actor = identity
    if request.method != "GET" and not sessions.allowed(
        request, sessions.csrf(sessions.token_from(request))
    ):
        fail(403, "Request forbidden")
    try:
        if cache().eval(LIMIT, 1, f"application:v1:{actor}", str(uuid4()), 90):
            fail(429, "Preparation limit reached")
    except RedisError:
        fail(503, "Preparation unavailable")
    if request.method != "GET":
        lock(conn)
    return identity


Owner = Annotated[tuple, Depends(access, scope="function")]
Page = Annotated[int, Query(ge=1, le=100)]


async def payload(request: Request):
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        fail(415, "JSON required")
    raw = bytearray()
    try:
        async for block in request.stream():
            if len(raw) + len(block) > 8192:
                fail(413, "Request too large")
            raw.extend(block)
        endpoint = request.scope["endpoint"]
        model = (
            Create
            if endpoint is create
            else Revision
            if endpoint is revise
            else Decision
        )
        return model.model_validate_json(raw, strict=True)
    except (ClientDisconnect, ValidationError):
        fail(422, "Invalid preparation request")


def opportunity(conn, key):
    if not FIXTURE.approved or conn.scalar(
        select(sources.c.policy).where(sources.c.name == "synthetic")
    ) != FIXTURE.model_dump(mode="json"):
        fail(409, "Source unavailable")
    if key == "practice-python":
        return Snapshot(
            opportunity=key,
            external_id="practice:python",
            title="[TEST] Python Internship",
            employer="Fictional practice employer",
            requirements=["Python", "Rust"],
            status="practice",
        )
    row = conn.execute(
        select(jobs).where(
            jobs.c.id == key, jobs.c.source == "synthetic", availability() == "active"
        )
    ).first()
    if not row or row.payload.get("synthetic") is not True or ":" in row.external_id:
        fail(409, "Opportunity unavailable")
    p = row.payload
    if p.get("kind") != "internship":
        fail(409, "Opportunity unavailable")
    try:
        return Snapshot(
            opportunity=key,
            external_id=row.external_id,
            employer=p.get("company"),
            title=p.get("title"),
            requirements=p.get("required") or [],
            fingerprint=hashlib.sha256(
                json.dumps(p, sort_keys=True).encode()
            ).hexdigest(),
            status="active",
        )
    except ValidationError:
        fail(409, "Incomplete opportunity")


def evidence(conn, actor, resume, vid):
    if lookup(conn, actor, resume).parse_status != "completed":
        fail(409, "Resume unavailable")
    source = get_draft(conn, actor, resume)
    parent = conn.scalar(
        text("""
      SELECT v.draft_id FROM app.tailored_versions v JOIN app.tailored_resumes t
      ON t.id=v.draft_id AND t.user_id=v.user_id
      JOIN app.candidate_drafts d ON d.id=t.source_draft_id AND d.user_id=t.user_id
      JOIN app.resume_extraction_jobs j ON j.id=d.job_id AND j.user_id=d.user_id
      JOIN app.resume_parse_jobs p ON p.id=j.parse_job_id AND p.user_id=j.user_id
      JOIN app.resume_versions r ON r.id=p.version_id AND r.user_id=p.user_id
      WHERE v.id=:vid AND v.user_id=:actor AND t.source_draft_id=:source
      AND r.resume_id=:resume AND r.status='clean' AND p.status='completed' AND j.status='completed'
    """),
        {"vid": vid, "actor": actor, "source": source.id, "resume": resume},
    )
    if not parent:
        fail(404, "Resume version unavailable")
    v, facts, ids, _doc = version(conn, actor, parent, vid)
    if not v.approved_at:
        fail(409, "Resume review required")
    return (
        root(conn, actor, parent).expires_at,
        {f.id: f for f in facts if f.id in ids},
        ids,
    )


def material(facts, ids, snapshot):
    if len(set(ids)) != len(ids) or not set(ids) <= facts.keys():
        fail(422, "Unsupported evidence selection")
    chosen = [facts[i] for i in ids]
    if any(f.evidence.start < 0 or f.evidence.end <= f.evidence.start for f in chosen):
        fail(409, "Evidence unavailable")
    result = match(
        "Required: " + ", ".join(snapshot.requirements)[:4000],
        [
            VerifiedFact(category=f.category, value=f.value, evidence=f.evidence)
            for f in chosen
        ],
    )
    items = [r for c in result.components.values() for r in c.requirements]
    return Material(
        claims=chosen,
        missing=[r.requirement for r in items if r.state == "missing"],
        uncertain=[r.requirement for r in items if r.state == "uncertain"],
        supported=[r.requirement for r in items if r.state == "matched"],
        unsupported_requirements=result.unsupported_requirements or not items,
    ).model_dump(mode="json")


def latest(conn, actor, key):
    d = conn.execute(
        select(drafts).where(drafts.c.id == key, drafts.c.user_id == actor)
    ).first()
    if not d:
        fail(404, "Application draft not found")
    h = conn.execute(
        select(history)
        .where(history.c.draft_id == key, history.c.user_id == actor)
        .order_by(history.c.seq.desc())
        .limit(1)
    ).one()
    return d, h


def verify(conn, actor, d, h):
    snap = Snapshot.model_validate(d.snapshot["listing"])
    current = opportunity(conn, snap.opportunity)
    if current != snap:
        fail(409, "Opportunity changed")
    _, facts, _ = evidence(conn, actor, UUID(d.snapshot["resume_id"]), d.version_id)
    ids = [UUID(f["id"]) for f in h.content["claims"]]
    if material(facts, ids, snap) != h.content:
        fail(409, "Evidence changed")
    return facts, snap


def view(conn, actor, d, h, brief=False):
    state = h.state
    if state not in ("discarded", "invalidated"):
        try:
            verify(conn, actor, d, h)
        except HTTPException as exc:
            if exc.status_code not in (404, 409, 422):
                raise
            state = "invalidated"
    return {
        "id": str(d.id),
        "seq": h.seq,
        "state": state,
        "version_id": str(d.version_id),
        "created": d.created_at.isoformat(),
        "updated": h.created_at.isoformat(),
        "expires": d.expires_at.isoformat(),
        **d.snapshot,
        **({} if brief else {"material": h.content}),
    }


def append(conn, actor, key, seq, state: State, content):
    conn.execute(
        history.insert().values(
            draft_id=key, user_id=actor, seq=seq, state=state, content=content
        )
    )
    record(conn, actor, "application." + state)
    return reply({"id": str(key), "seq": seq, "state": state})


@router.post("")
def create(identity: Owner, data: Annotated[Create, Depends(payload)]):
    conn, actor = identity
    snap = opportunity(conn, data.opportunity)
    expiry, facts, ids = evidence(conn, actor, data.resume_id, data.version_id)
    snapshot = {
        "resume_id": str(data.resume_id),
        "listing": snap.model_dump(mode="json"),
    }
    existing = conn.execute(
        select(drafts).where(
            drafts.c.user_id == actor,
            drafts.c.source == snap.source,
            drafts.c.external_id == snap.external_id,
        )
    ).first()
    if existing:
        if existing.version_id != data.version_id or existing.snapshot != snapshot:
            fail(409, "Opportunity already prepared")
        d, h = latest(conn, actor, existing.id)
        return reply(
            {
                "id": str(d.id),
                "seq": h.seq,
                "state": view(conn, actor, d, h, True)["state"],
            }
        )
    if (
        conn.scalar(
            select(func.count()).select_from(drafts).where(drafts.c.user_id == actor)
        )
        >= 50
    ):
        fail(409, "Draft limit reached")
    key = uuid4()
    conn.execute(
        drafts.insert().values(
            id=key,
            user_id=actor,
            version_id=data.version_id,
            source=snap.source,
            external_id=snap.external_id,
            snapshot=snapshot,
            expires_at=expiry,
        )
    )
    return append(conn, actor, key, 1, "draft", material(facts, ids, snap))


@router.get("")
def index(identity: Owner, page: Page = 1):
    conn, actor = identity
    keys = conn.scalars(
        select(drafts.c.id)
        .where(drafts.c.user_id == actor)
        .order_by(drafts.c.created_at.desc(), drafts.c.id)
        .limit(10)
        .offset((page - 1) * 10)
    ).all()
    return reply([view(conn, actor, *latest(conn, actor, k), True) for k in keys])


@router.get("/{key}")
def read(key: UUID, identity: Owner):
    return reply(view(*identity, *latest(*identity, key)))


@router.get("/{key}/history")
def versions(key: UUID, identity: Owner, page: Page = 1):
    conn, actor = identity
    latest(conn, actor, key)
    events = conn.execute(
        select(history)
        .where(history.c.draft_id == key, history.c.user_id == actor)
        .order_by(history.c.seq.desc())
        .limit(10)
        .offset((page - 1) * 10)
    )
    return reply(
        [
            {
                "seq": r.seq,
                "state": r.state,
                "at": r.created_at.isoformat(),
                "material": r.content,
            }
            for r in events
        ]
    )


def transition(identity, key, data, state):
    conn, actor = identity
    d, h = latest(conn, actor, key)
    if (
        h.seq != data.seq
        or h.state in ("invalidated", "discarded")
        or (h.seq >= 97 and state == "draft")
    ):
        fail(409, "Revision conflict")
    content = h.content
    if state != "discarded":
        try:
            facts, snap = verify(conn, actor, d, h)
        except HTTPException as exc:
            if exc.status_code not in (404, 409, 422):
                raise
            return append(conn, actor, key, h.seq + 1, "invalidated", content)
        if state == "draft":
            content = material(facts, data.claim_ids, snap)
            if content == h.content:
                fail(409, "Selection unchanged")
        elif (h.state, state) not in (
            ("draft", "needs_review"),
            ("needs_review", "approved"),
        ):
            fail(409, "Review required")
    return append(conn, actor, key, h.seq + 1, state, content)


@router.post("/{key}/versions")
def revise(key: UUID, identity: Owner, data: Annotated[Revision, Depends(payload)]):
    return transition(identity, key, data, "draft")


@router.post("/{key}/{action}")
def decide(
    key: UUID,
    action: Literal["review", "approve", "discard"],
    identity: Owner,
    data: Annotated[Decision, Depends(payload)],
):
    return transition(
        identity,
        key,
        data,
        {"review": "needs_review", "approve": "approved", "discard": "discarded"}[
            action
        ],
    )
