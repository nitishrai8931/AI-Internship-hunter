"""Metadata for private immutable tailored resume versions."""
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from . import matching_models  # noqa: F401
from .base import Base
from .extraction_models import col, table, uid

Base.metadata.tables["app.resume_matches"].append_constraint(
    UniqueConstraint("id","draft_id","user_id",name="uq_matches_source_owner")
)
drafts = table("tailored_resumes",
    uid(), col("match_id", Uuid, nullable=False), col("source_draft_id", Uuid, nullable=False),
    col("generator_version", String(20), nullable=False, server_default="1"),
    col("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    col("expires_at", DateTime(timezone=True), nullable=False, server_default=text("(now()+interval '30 days')")),
    ForeignKeyConstraint(["match_id","source_draft_id","user_id"],
        ["app.resume_matches.id","app.resume_matches.draft_id","app.resume_matches.user_id"],
        name="fk_tailored_match",ondelete="CASCADE"),
    UniqueConstraint("match_id","generator_version",name="uq_tailored_match"),
    UniqueConstraint("id","user_id",name="uq_tailored_owner"),
    CheckConstraint("generator_version='1'",name="version"),
    CheckConstraint("expires_at>created_at AND expires_at<=created_at+interval '30 days'",name="expiry"),
    Index("ix_tailored_owner","user_id","created_at"),
)
versions = table("tailored_versions",
    col("draft_id", Uuid, nullable=False), uid(), col("version_no", Integer, nullable=False),
    col("claim_ids", JSONB, nullable=False), col("content_digest", LargeBinary, nullable=False),
    col("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    ForeignKeyConstraint(["draft_id","user_id"],["app.tailored_resumes.id","app.tailored_resumes.user_id"],
                         name="fk_tailored_version_draft",ondelete="CASCADE"),
    UniqueConstraint("draft_id","version_no",name="uq_tailored_version_no"),
    UniqueConstraint("draft_id","content_digest",name="uq_tailored_version_digest"),
    UniqueConstraint("id","user_id",name="uq_tailored_version_owner"),
    CheckConstraint("version_no BETWEEN 1 AND 50",name="no"),
    CheckConstraint("jsonb_typeof(claim_ids)='array' AND jsonb_array_length(claim_ids) BETWEEN 1 AND 100",name="ids"),
    CheckConstraint("octet_length(content_digest)=32",name="digest"),
)

from sqlalchemy import Table

approvals = Table("tailored_approvals", Base.metadata,
    col("version_id", Uuid, primary_key=True), uid(),
    col("approved_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    ForeignKeyConstraint(["version_id","user_id"],["app.tailored_versions.id","app.tailored_versions.user_id"],
                         name="fk_tailored_approval_version",ondelete="CASCADE"), schema="app")
