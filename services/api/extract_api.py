"""Private, read-only extraction status and explicitly requested review drafts."""
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text

from . import sessions
from .extraction import Category

router = APIRouter(prefix="/api/v1/resumes", tags=["resume extraction"])
Identity = Annotated[tuple, Depends(sessions.current_user, scope="function")]


class Evidence(BaseModel):
    block_id: UUID
    start: int
    end: int
    page: int | None
    paragraph: int | None
    table: int | None
    row: int | None
    cell: int | None


class Fact(BaseModel):
    category: Category
    value: str
    evidence: Evidence


class ReviewDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str
    requires_review: Literal[True] = True
    claims: list[Fact]
    missing: list[Category]
    uncertain: list[Category]


class ExtractionStatus(BaseModel):
    status: Literal["not_ready", "pending", "running", "completed", "failed", "expired"]
    version: str = "1"


def lookup(conn, actor, resume_id):
    row = conn.execute(text("""
        SELECT p.status AS parse_status,j.status,j.id AS job_id
        FROM app.resumes r JOIN app.resume_versions v ON v.resume_id=r.id AND v.user_id=r.user_id
        LEFT JOIN app.resume_parse_jobs p ON p.version_id=v.id AND p.user_id=r.user_id AND p.parser_version='1'
        LEFT JOIN app.resume_extraction_jobs j ON j.parse_job_id=p.id AND j.user_id=r.user_id
            AND j.extractor_version='1'
        WHERE r.id=:id AND r.user_id=:actor
    """), {"id": resume_id, "actor": actor}).first()
    if row is None:
        raise HTTPException(404, "Resume not found", headers=sessions.NO_STORE)
    return row


@router.get("/{resume_id}/extraction", response_model=ExtractionStatus)
def status(resume_id: UUID, identity: Identity):
    conn, actor = identity
    row = lookup(conn, actor, resume_id)
    state = ("expired" if row.parse_status == "expired" else
             (row.status or "pending") if row.parse_status == "completed" else "not_ready")
    return JSONResponse(ExtractionStatus(status=state).model_dump(mode="json"), headers=sessions.NO_STORE)


@router.get("/{resume_id}/draft", response_model=ReviewDraft)
def draft(resume_id: UUID, identity: Identity):
    conn, actor = identity
    row = lookup(conn, actor, resume_id)
    if row.status != "completed":
        raise HTTPException(404, "Draft not available", headers=sessions.NO_STORE)
    d = conn.execute(text("SELECT id,missing,uncertain FROM app.candidate_drafts WHERE job_id=:job AND user_id=:actor"),
                     {"job": row.job_id, "actor": actor}).first()
    if d is None:
        raise HTTPException(404, "Draft not available", headers=sessions.NO_STORE)
    rows = conn.execute(text("""
        SELECT c.category,c.value,e.block_id,e.start_offset,e.end_offset,e.page,e.paragraph,
            e.table_no,e.row_no,e.cell_no FROM app.resume_extraction_claims c
        JOIN app.resume_extraction_evidence e ON e.claim_id=c.id AND e.user_id=c.user_id
        WHERE c.draft_id=:draft AND c.user_id=:actor ORDER BY c.ordinal
    """), {"draft": d.id, "actor": actor})
    facts = [Fact(category=r.category, value=r.value, evidence=Evidence(
        block_id=r.block_id, start=r.start_offset, end=r.end_offset, page=r.page,
        paragraph=r.paragraph, table=r.table_no, row=r.row_no, cell=r.cell_no)) for r in rows]
    result = ReviewDraft(version="1", claims=facts, missing=d.missing, uncertain=d.uncertain)
    return JSONResponse(result.model_dump(mode="json"), headers=sessions.NO_STORE)
