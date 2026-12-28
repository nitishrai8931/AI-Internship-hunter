from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    desc,
)
from sqlalchemy.dialects.postgresql import JSONB, insert

from .base import Base
from .discovery import FIXTURE, Adapter

sources = Table(
    "job_sources",
    Base.metadata,
    Column("name", Text, primary_key=True),
    Column("policy", JSONB, nullable=False),
    schema="app",
)
jobs = Table(
    "job_listings",
    Base.metadata,
    Column("id", Uuid, primary_key=True),
    Column("source", Text, ForeignKey("app.job_sources.name"), nullable=False),
    Column("external_id", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("verified", DateTime(timezone=True), nullable=False),
    Column("payload", JSONB, nullable=False),
    UniqueConstraint("source", "external_id"),
    Index("ix_jobs_status_verified", "status", "verified"),
    CheckConstraint("status IN ('active','expired','unknown')", name="status"),
    schema="app",
)


def ingest(connection, adapter: Adapter, now):
    """Caller owns the transaction. Only the offline adapter is enabled."""
    from .discovery import Synthetic

    if type(adapter) is not Synthetic or adapter.source != FIXTURE:
        raise PermissionError("unapproved adapter")
    policy = connection.scalar(
        sources.select()
        .with_only_columns(sources.c.policy)
        .where(sources.c.name == FIXTURE.name)
    )
    if policy != FIXTURE.model_dump(mode="json"):
        raise PermissionError("policy mismatch")
    cursor = 0
    while True:
        page = adapter.fetch(now, cursor)
        for job in page.items:
            data = job.model_dump(
                mode="json",
                exclude={"id", "source", "external_id", "status", "verified"},
            )
            stmt = insert(jobs).values(
                id=job.id,
                source=job.source,
                external_id=job.external_id,
                status=job.status,
                verified=job.verified,
                payload=data,
            )
            connection.execute(
                stmt.on_conflict_do_update(
                    index_elements=["source", "external_id"],
                    set_={
                        "status": job.status,
                        "verified": job.verified,
                        "payload": data,
                    },
                    where=jobs.c.verified < job.verified,
                )
            )
        if page.cursor is None:
            return
        cursor = page.cursor


Index("ix_catalog_order", desc(jobs.c.verified), jobs.c.id)
attempts = Table(
    "job_attempts",
    Base.metadata,
    Column("id", Uuid, primary_key=True),
    Column("source", Text, ForeignKey("app.job_sources.name"), nullable=False),
    Column("observed", DateTime(timezone=True), nullable=False),
    Column("requests", Integer, nullable=False),
    Column("outcome", Text, nullable=False),
    Column("retry_at", DateTime(timezone=True)),
    CheckConstraint(
        "requests BETWEEN 1 AND 5 AND outcome IN ('success','failed','limited')",
        name="limits",
    ),
    Index("ix_attempt_source_time", "source", "observed"),
    schema="app",
)

from sqlalchemy import ForeignKeyConstraint, text

saved = Table(
    "discovery_settings",
    Base.metadata,
    Column("id", Uuid, primary_key=True),
    Column(
        "user_id", Uuid, ForeignKey("app.users.id", ondelete="CASCADE"), nullable=False
    ),
    Column("kind", Text, nullable=False),
    Column("payload", JSONB, nullable=False),
    Column("hours", Integer),
    Column("due", DateTime(timezone=True)),
    Column("expires", DateTime(timezone=True), nullable=False),
    UniqueConstraint("id", "user_id"),
    CheckConstraint(
        "kind IN ('search','preferences') AND (hours IS NULL OR (kind='search' AND hours BETWEEN 1 AND 168))",
        name="kind",
    ),
    Index("ix_settings_due", "due"),
    Index("ix_settings_owner", "user_id", "kind"),
    Index(
        "uq_settings_preferences",
        "user_id",
        unique=True,
        postgresql_where=text("kind='preferences'"),
    ),
    schema="app",
)
runs = Table(
    "discovery_runs",
    Base.metadata,
    Column("search_id", Uuid, primary_key=True),
    Column("scheduled", DateTime(timezone=True), primary_key=True),
    Column("user_id", Uuid, nullable=False),
    Column("lease", Uuid),
    Column("until_at", DateTime(timezone=True)),
    Column("tries", Integer, nullable=False),
    Column("state", Text, nullable=False),
    Column("hits", Integer),
    ForeignKeyConstraint(
        ["search_id", "user_id"],
        ["app.discovery_settings.id", "app.discovery_settings.user_id"],
        ondelete="CASCADE",
    ),
    CheckConstraint(
        "tries BETWEEN 1 AND 3 AND state IN ('running','retry','done','failed','cancelled')",
        name="state",
    ),
    Index("ix_runs_owner", "user_id", "scheduled"),
    schema="app",
)
