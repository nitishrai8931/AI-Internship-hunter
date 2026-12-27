"""Metadata for private match results."""
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB

from . import extraction_models  # noqa: F401
from .extraction_models import col, table, uid

matches = table("resume_matches",
    col("draft_id", Uuid, nullable=False), uid(),
    col("algorithm_version", String(20), nullable=False),
    col("input_digest", LargeBinary, nullable=False), col("result", JSONB, nullable=False),
    col("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    ForeignKeyConstraint(["draft_id","user_id"], ["app.candidate_drafts.id","app.candidate_drafts.user_id"],
                         name="fk_matches_draft", ondelete="CASCADE"),
    UniqueConstraint("draft_id","algorithm_version","input_digest",name="uq_matches_input"),
    CheckConstraint("algorithm_version='1'",name="version"),
    CheckConstraint("octet_length(input_digest)=32",name="digest"),
    CheckConstraint("jsonb_typeof(result)='object' AND octet_length(result::text)<=100000",name="result"),
    Index("ix_matches_user_created","user_id","created_at"),
)
