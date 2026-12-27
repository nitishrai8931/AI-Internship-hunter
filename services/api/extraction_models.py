"""Database metadata for private, versioned extraction results."""
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from . import parse_models, resume_models  # noqa: F401
from .base import Base

CATS = "'technical_skills','education','work_experience','internships','certifications','projects'"


def ident():
    from sqlalchemy import Column
    return Column("id", Uuid, primary_key=True, server_default=text("gen_random_uuid()"))


def col(name, typ, **kw):
    from sqlalchemy import Column
    return Column(name, typ, **kw)


def table(name, *parts):
    from sqlalchemy import Table
    return Table(name, Base.metadata, ident(), *parts, schema="app")


def fk(cols, refs, name):
    return ForeignKeyConstraint(cols, ["app." + r for r in refs], name=name, ondelete="CASCADE")


def ck(expr, name):
    return CheckConstraint(expr, name=name)


def uq(*cols, name):
    return UniqueConstraint(*cols, name=name)


def uid():
    return col("user_id", Uuid, nullable=False)


def stamp(name, default=False):
    return col(name, DateTime(timezone=True), nullable=not default, server_default=func.now() if default else None)


Base.metadata.tables["app.resume_text_blocks"].append_constraint(
    uq("id", "user_id", name="uq_text_blocks_id_user")
)
jobs = table("resume_extraction_jobs",
    col("parse_job_id", Uuid, nullable=False), uid(),
    col("extractor_version", String(20), nullable=False, server_default="1"),
    col("status", String(20), nullable=False, server_default="pending"),
    col("attempts", Integer, nullable=False, server_default="0"),
    col("lease_id", Uuid), stamp("lease_until"), stamp("next_attempt_at", True),
    col("failure_code", String(20)), stamp("created_at", True), stamp("finished_at"),
    fk(["parse_job_id","user_id"], ["resume_parse_jobs.id","resume_parse_jobs.user_id"], "fk_extract_jobs_parse"),
    uq("parse_job_id","extractor_version", name="uq_extract_jobs_version"),
    uq("id","user_id", name="uq_extract_jobs_id_user"),
    ck("extractor_version='1'", "version"),
    ck("status IN ('pending','running','completed','failed','expired')", "status"),
    ck("attempts BETWEEN 0 AND 3", "attempts"),
    ck("failure_code IS NULL OR failure_code IN ('invalid','retry','timeout')", "failure"),
    Index("ix_extract_jobs_claim", "status","next_attempt_at","created_at"),
)
drafts = table("candidate_drafts",
    col("job_id", Uuid, nullable=False), uid(), col("missing", JSONB, nullable=False),
    col("uncertain", JSONB, nullable=False), stamp("created_at", True),
    fk(["job_id","user_id"], ["resume_extraction_jobs.id","resume_extraction_jobs.user_id"], "fk_drafts_job"),
    uq("job_id", name="uq_drafts_job"), uq("id","user_id", name="uq_drafts_id_user"),
    ck("jsonb_typeof(missing)='array' AND jsonb_typeof(uncertain)='array' AND "
       "jsonb_array_length(missing)<=6 AND jsonb_array_length(uncertain)<=6", "arrays"),
)
claims = table("resume_extraction_claims",
    col("draft_id", Uuid, nullable=False), uid(), col("ordinal", Integer, nullable=False),
    col("category", String(30), nullable=False), col("value", String(300), nullable=False),
    fk(["draft_id","user_id"], ["candidate_drafts.id","candidate_drafts.user_id"], "fk_claims_draft"),
    uq("draft_id","ordinal", name="uq_claims_ordinal"), uq("id","user_id", name="uq_claims_id_user"),
    ck("category IN (" + CATS + ")", "category"), ck("char_length(value) BETWEEN 1 AND 300", "value"),
    ck("ordinal BETWEEN 1 AND 300", "ordinal"),
)
evidence = table("resume_extraction_evidence",
    col("claim_id", Uuid, nullable=False), uid(), col("block_id", Uuid, nullable=False),
    col("start_offset", Integer, nullable=False), col("end_offset", Integer, nullable=False),
    *(col(n, Integer) for n in ("page","paragraph","table_no","row_no","cell_no")),
    fk(["claim_id","user_id"], ["resume_extraction_claims.id","resume_extraction_claims.user_id"], "fk_evidence_claim"),
    fk(["block_id","user_id"], ["resume_text_blocks.id","resume_text_blocks.user_id"], "fk_evidence_block"),
    uq("claim_id", name="uq_evidence_claim"),
    ck("start_offset>=0 AND end_offset<=12000 AND end_offset>start_offset AND end_offset-start_offset<=300", "span"),
    Index("ix_evidence_block","block_id","user_id"),
)
