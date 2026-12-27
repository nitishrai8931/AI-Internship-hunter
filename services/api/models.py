"""Identity persistence only. No authentication workflows."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint as Check
from sqlalchemy import (
    Computed,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped
from sqlalchemy.orm import mapped_column as column

from .base import Base


class Timestamps:
    created_at: Mapped[datetime] = column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class User(Timestamps, Base):
    __tablename__ = "users"
    __table_args__ = (
        Check(
            "email = btrim(email) AND email ~ '^[^[:space:]@]+@[^[:space:]@]+$'",
            name="email",
        ),
        Check("length(btrim(password_hash)) > 0", name="password_hash"),
        Check("role IN ('user','admin')", name="role"),
        Check("status IN ('pending','active','suspended','disabled')", name="status"),
        {"schema": "app"},
    )
    id: Mapped[UUID] = column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    email: Mapped[str] = column(String(320))
    email_normalized: Mapped[str] = column(
        String(320), Computed("lower(btrim(email))", persisted=True), unique=True
    )
    password_hash: Mapped[str] = column(Text, deferred=True)
    role: Mapped[str] = column(String(20), server_default="user")
    status: Mapped[str] = column(String(20), server_default="pending")
    email_verified_at: Mapped[datetime | None] = column(DateTime(timezone=True))
    password_changed_at: Mapped[datetime] = column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_login_at: Mapped[datetime | None] = column(DateTime(timezone=True))


class UserProfile(Timestamps, Base):
    __tablename__ = "user_profiles"
    __table_args__ = (
        Check("length(btrim(full_name)) > 0", name="name"),
        Check("length(bio) <= 3000", name="bio_length"),
        Check("country_code ~ '^[A-Z]{2}$'", name="country_code"),
        Check(
            "experience_level IN ('student','entry','mid','senior','lead')",
            name="experience",
        ),
        Check(
            "preferred_work_mode IN ('remote','hybrid','onsite','flexible')",
            name="work_mode",
        ),
        {"schema": "app"},
    )
    user_id: Mapped[UUID] = column(
        ForeignKey("app.users.id", ondelete="CASCADE"), primary_key=True
    )
    full_name: Mapped[str] = column(String(150))
    headline: Mapped[str | None] = column(String(200))
    bio: Mapped[str | None] = column(Text)
    location: Mapped[str | None] = column(String(150))
    country_code: Mapped[str | None] = column(String(2))
    timezone: Mapped[str | None] = column(String(64))
    experience_level: Mapped[str | None] = column(String(30))
    preferred_work_mode: Mapped[str | None] = column(String(20))
    linkedin_url: Mapped[str | None] = column(String(2048))
    github_url: Mapped[str | None] = column(String(2048))
    portfolio_url: Mapped[str | None] = column(String(2048))


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    __table_args__ = (
        Check("octet_length(token_digest) = 32", name="token_size"),
        Check("octet_length(ip_digest) = 32", name="ip_size"),
        Check(
            "created_at <= last_seen_at AND last_seen_at < idle_expires_at "
            "AND idle_expires_at <= expires_at",
            name="lifetime",
        ),
        Check("revoked_at >= created_at", name="revoked_time"),
        Check("revocation_reason IS NULL OR revoked_at IS NOT NULL", name="reason"),
        Index(
            "ix_auth_sessions_active",
            "user_id",
            "expires_at",
            postgresql_where=text("revoked_at IS NULL"),
        ),
        {"schema": "app"},
    )
    id: Mapped[UUID] = column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[UUID] = column(
        ForeignKey("app.users.id", ondelete="CASCADE"), index=True
    )
    token_digest: Mapped[bytes] = column(LargeBinary, unique=True, deferred=True)
    created_at: Mapped[datetime] = column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_seen_at: Mapped[datetime] = column(
        DateTime(timezone=True), server_default=func.now()
    )
    idle_expires_at: Mapped[datetime] = column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[datetime | None] = column(DateTime(timezone=True))
    revocation_reason: Mapped[str | None] = column(String(50))
    user_agent_summary: Mapped[str | None] = column(String(200))
    ip_digest: Mapped[bytes | None] = column(LargeBinary, deferred=True)


class SecurityEvent(Base):
    __tablename__ = "security_events"
    __table_args__ = (
        Check("event_type ~ '^[a-z][a-z0-9_.]{0,59}$'", name="event_type"),
        Check("outcome IN ('success','failure','denied')", name="outcome"),
        Check(
            "jsonb_typeof(metadata) = 'object' AND "
            "(metadata - 'reason_code') = '{}'::jsonb AND "
            "(NOT (metadata ? 'reason_code') OR "
            "(jsonb_typeof(metadata->'reason_code') = 'string' AND "
            "metadata->>'reason_code' ~ '^[a-z_]{1,48}$'))",
            name="metadata",
        ),
        Index("ix_security_events_user_time", "user_id", "occurred_at"),
        {"schema": "audit"},
    )
    id: Mapped[UUID] = column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[UUID | None] = column(
        ForeignKey("app.users.id", ondelete="SET NULL")
    )
    event_type: Mapped[str] = column(String(60))
    outcome: Mapped[str] = column(String(20))
    request_id: Mapped[UUID] = column(Uuid, index=True)
    occurred_at: Mapped[datetime] = column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    details: Mapped[dict] = column(
        "metadata", JSONB, server_default=text("'{}'::jsonb")
    )


class EmailVerification(Base):
    __tablename__ = "email_verifications"
    __table_args__ = (
        Check("octet_length(token_digest)=32", name="digest"),
        Check("expires_at > created_at", name="expiry"),
        Check("consumed_at IS NULL OR revoked_at IS NULL", name="single_use"),
        Index("ix_email_verifications_user_id", "user_id"),
        {"schema": "app"},
    )
    id: Mapped[UUID] = column(Uuid, primary_key=True, server_default=text("gen_random_uuid()"))
    user_id: Mapped[UUID] = column(ForeignKey("app.users.id", ondelete="CASCADE"))
    token_digest: Mapped[bytes] = column(LargeBinary, unique=True, deferred=True)
    created_at: Mapped[datetime] = column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = column(DateTime(timezone=True))


class EmailOutbox(Base):
    __tablename__ = "email_outbox"
    __table_args__ = (
        Check("attempts BETWEEN 0 AND 5", name="attempts"),
        Check("expires_at > created_at", name="expiry"),
        Check("payload IS NOT NULL OR delivered_at IS NOT NULL OR discarded_at IS NOT NULL", name="payload"),
        Index("ix_email_outbox_ready", "next_attempt_at",
              postgresql_where=text("delivered_at IS NULL AND discarded_at IS NULL")),
        {"schema": "app"},
    )
    id: Mapped[UUID] = column(Uuid, primary_key=True, server_default=text("gen_random_uuid()"))
    verification_id: Mapped[UUID] = column(ForeignKey("app.email_verifications.id", ondelete="CASCADE"), unique=True)
    payload: Mapped[bytes | None] = column(LargeBinary, deferred=True)
    created_at: Mapped[datetime] = column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = column(DateTime(timezone=True))
    next_attempt_at: Mapped[datetime] = column(DateTime(timezone=True), server_default=func.now())
    attempts: Mapped[int] = column(server_default=text("0"))
    lease_id: Mapped[UUID | None] = column(Uuid)
    lease_until: Mapped[datetime | None] = column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = column(DateTime(timezone=True))
    discarded_at: Mapped[datetime | None] = column(DateTime(timezone=True))
