"""Identity tables, generated normalization and lifecycle constraints."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002_identity"
down_revision = "0001_foundation"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "users",
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column(
            "email_normalized",
            sa.String(length=320),
            sa.Computed("lower(btrim(email))", persisted=True),
            nullable=False,
        ),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("role", sa.String(length=20), server_default="user", nullable=False),
        sa.Column(
            "status", sa.String(length=20), server_default="pending", nullable=False
        ),
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "password_changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "email = btrim(email) AND email ~ '^[^[:space:]@]+@[^[:space:]@]+$'",
            name=op.f("ck_users_email"),
        ),
        sa.CheckConstraint("role IN ('user','admin')", name=op.f("ck_users_role")),
        sa.CheckConstraint(
            "status IN ('pending','active','suspended','disabled')",
            name=op.f("ck_users_status"),
        ),
        sa.CheckConstraint(
            "length(btrim(password_hash)) > 0", name=op.f("ck_users_password_hash")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email_normalized", name=op.f("uq_users_email_normalized")),
        schema="app",
    )
    op.create_table(
        "auth_sessions",
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_digest", sa.LargeBinary(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("idle_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revocation_reason", sa.String(length=50), nullable=True),
        sa.Column("user_agent_summary", sa.String(length=200), nullable=True),
        sa.Column("ip_digest", sa.LargeBinary(), nullable=True),
        sa.CheckConstraint(
            "created_at <= last_seen_at AND last_seen_at < idle_expires_at AND idle_expires_at <= expires_at",
            name=op.f("ck_auth_sessions_lifetime"),
        ),
        sa.CheckConstraint(
            "octet_length(ip_digest) = 32", name=op.f("ck_auth_sessions_ip_size")
        ),
        sa.CheckConstraint(
            "octet_length(token_digest) = 32", name=op.f("ck_auth_sessions_token_size")
        ),
        sa.CheckConstraint(
            "revocation_reason IS NULL OR revoked_at IS NOT NULL",
            name=op.f("ck_auth_sessions_reason"),
        ),
        sa.CheckConstraint(
            "revoked_at >= created_at", name=op.f("ck_auth_sessions_revoked_time")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app.users.id"],
            name=op.f("fk_auth_sessions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auth_sessions")),
        sa.UniqueConstraint("token_digest", name=op.f("uq_auth_sessions_token_digest")),
        schema="app",
    )
    op.create_index(
        "ix_auth_sessions_active",
        "auth_sessions",
        ["user_id", "expires_at"],
        unique=False,
        schema="app",
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.create_index(
        op.f("ix_auth_sessions_expires_at"),
        "auth_sessions",
        ["expires_at"],
        unique=False,
        schema="app",
    )
    op.create_index(
        op.f("ix_auth_sessions_user_id"),
        "auth_sessions",
        ["user_id"],
        unique=False,
        schema="app",
    )
    op.create_table(
        "user_profiles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column("headline", sa.String(length=200), nullable=True),
        sa.Column("bio", sa.Text(), nullable=True),
        sa.Column("location", sa.String(length=150), nullable=True),
        sa.Column("country_code", sa.String(length=2), nullable=True),
        sa.Column("timezone", sa.String(length=64), nullable=True),
        sa.Column("experience_level", sa.String(length=30), nullable=True),
        sa.Column("preferred_work_mode", sa.String(length=20), nullable=True),
        sa.Column("linkedin_url", sa.String(length=2048), nullable=True),
        sa.Column("github_url", sa.String(length=2048), nullable=True),
        sa.Column("portfolio_url", sa.String(length=2048), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "country_code ~ '^[A-Z]{2}$'", name=op.f("ck_user_profiles_country_code")
        ),
        sa.CheckConstraint(
            "experience_level IN ('student','entry','mid','senior','lead')",
            name=op.f("ck_user_profiles_experience"),
        ),
        sa.CheckConstraint(
            "preferred_work_mode IN ('remote','hybrid','onsite','flexible')",
            name=op.f("ck_user_profiles_work_mode"),
        ),
        sa.CheckConstraint(
            "length(bio) <= 3000", name=op.f("ck_user_profiles_bio_length")
        ),
        sa.CheckConstraint(
            "length(btrim(full_name)) > 0", name=op.f("ck_user_profiles_name")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app.users.id"],
            name=op.f("fk_user_profiles_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_user_profiles")),
        schema="app",
    )
    op.create_table(
        "security_events",
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("event_type", sa.String(length=60), nullable=False),
        sa.Column("outcome", sa.String(length=20), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "event_type ~ '^[a-z][a-z0-9_.]{0,59}$'",
            name=op.f("ck_security_events_event_type"),
        ),
        sa.CheckConstraint(
            "jsonb_typeof(metadata) = 'object' AND (metadata - 'reason_code') = '{}'::jsonb AND (NOT (metadata ? 'reason_code') OR (jsonb_typeof(metadata->'reason_code') = 'string' AND metadata->>'reason_code' ~ '^[a-z_]{1,48}$'))",
            name=op.f("ck_security_events_metadata"),
        ),
        sa.CheckConstraint(
            "outcome IN ('success','failure','denied')",
            name=op.f("ck_security_events_outcome"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app.users.id"],
            name=op.f("fk_security_events_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_security_events")),
        schema="audit",
    )
    op.create_index(
        op.f("ix_security_events_occurred_at"),
        "security_events",
        ["occurred_at"],
        unique=False,
        schema="audit",
    )
    op.create_index(
        op.f("ix_security_events_request_id"),
        "security_events",
        ["request_id"],
        unique=False,
        schema="audit",
    )
    op.create_index(
        "ix_security_events_user_time",
        "security_events",
        ["user_id", "occurred_at"],
        unique=False,
        schema="audit",
    )

    # Context is transaction-local. A pooled connection can return an empty
    # setting after commit, which must behave like an absent identity.
    actor = "NULLIF(current_setting('hunter.user_id', true), '')::uuid"
    for table, key in (
        ("app.users", "id"),
        ("app.user_profiles", "user_id"),
        ("app.auth_sessions", "user_id"),
        ("audit.security_events", "user_id"),
    ):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        if table == "audit.security_events":
            op.execute(
                f"CREATE POLICY append_event ON {table} FOR INSERT TO hunter_app "
                f"WITH CHECK ({key} IS NOT DISTINCT FROM {actor})"
            )
        else:
            op.execute(
                f"CREATE POLICY own_rows ON {table} TO hunter_app "
                f"USING ({key} = {actor}) WITH CHECK ({key} = {actor})"
            )

    op.execute(
        "GRANT SELECT (id, email, email_normalized, role, status, email_verified_at, "
        "password_changed_at, last_login_at, created_at, updated_at) ON app.users TO hunter_app"
    )
    op.execute(
        "GRANT SELECT, UPDATE (full_name, headline, bio, location, country_code, "
        "timezone, experience_level, preferred_work_mode, linkedin_url, github_url, "
        "portfolio_url, updated_at) ON app.user_profiles TO hunter_app"
    )
    op.execute(
        "GRANT SELECT (id, user_id, created_at, last_seen_at, idle_expires_at, "
        "expires_at, revoked_at, revocation_reason, user_agent_summary) "
        "ON app.auth_sessions TO hunter_app"
    )
    op.execute("GRANT USAGE ON SCHEMA audit TO hunter_app")
    op.execute(
        "GRANT INSERT (user_id, event_type, outcome, request_id, metadata) "
        "ON audit.security_events TO hunter_app"
    )


def downgrade():
    op.execute("REVOKE USAGE ON SCHEMA audit FROM hunter_app")
    op.drop_table("security_events", schema="audit")
    op.drop_table("user_profiles", schema="app")
    op.drop_table("auth_sessions", schema="app")
    op.drop_table("users", schema="app")
