from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy import Column as C
from sqlalchemy.dialects.postgresql import JSONB

from .base import Base


def created():
    return C(
        "created_at", DateTime(timezone=True), nullable=False, server_default=func.now()
    )


drafts = Table(
    "application_drafts",
    Base.metadata,
    C("id", Uuid, primary_key=True),
    C("user_id", Uuid, nullable=False),
    C("version_id", Uuid, nullable=False),
    C("source", Text, ForeignKey("app.job_sources.name"), nullable=False),
    C("external_id", Text, nullable=False),
    C("snapshot", JSONB, nullable=False),
    created(),
    C("expires_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["version_id", "user_id"],
        ["app.tailored_versions.id", "app.tailored_versions.user_id"],
        name="fk_application_version",
        ondelete="CASCADE",
    ),
    UniqueConstraint("id", "user_id", name="uq_application_owner"),
    UniqueConstraint(
        "user_id", "source", "external_id", name="uq_application_opportunity"
    ),
    CheckConstraint(
        "source='synthetic' AND expires_at>created_at AND expires_at<=created_at+interval '30 days'",
        name="scope",
    ),
    Index("ix_application_owner", "user_id", "created_at"),
    schema="app",
)
history = Table(
    "application_history",
    Base.metadata,
    C("draft_id", Uuid, primary_key=True),
    C("user_id", Uuid, nullable=False),
    C("seq", Integer, primary_key=True),
    C("state", Text, nullable=False),
    C("content", JSONB, nullable=False),
    created(),
    ForeignKeyConstraint(
        ["draft_id", "user_id"],
        ["app.application_drafts.id", "app.application_drafts.user_id"],
        name="fk_application_owner",
        ondelete="CASCADE",
    ),
    CheckConstraint(
        "seq BETWEEN 1 AND 100 AND state IN ('draft','needs_review','approved','discarded','invalidated')",
        name="state",
    ),
    schema="app",
)
