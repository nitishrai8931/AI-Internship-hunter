"""Shared listings with no user data. Only the owner can load fixtures."""

from alembic import op

revision = "0012_job_discovery_foundation"
down_revision = "0011_resume_drafts"


def upgrade():
    op.get_bind().exec_driver_sql("""
    CREATE TABLE app.job_sources(name text PRIMARY KEY, policy jsonb NOT NULL);
    INSERT INTO app.job_sources VALUES ('synthetic',
    '{"name":"synthetic","url":null,"approved":true,"access":"offline only","per_minute":30,
    "attribution":"Synthetic test data only","retention":"test lifecycle",
    "terms":"fictional fixtures only","operations":["fetch","normalize"],"reviewed":"2026-12-28"}');
    CREATE TABLE app.job_listings(id uuid PRIMARY KEY,
      source text NOT NULL REFERENCES app.job_sources(name), external_id text NOT NULL,
      status text NOT NULL CONSTRAINT ck_job_listings_status CHECK(status IN ('active','expired','unknown')),
      verified timestamptz NOT NULL,payload jsonb NOT NULL,
      CONSTRAINT uq_job_listings_source_external_id UNIQUE(source,external_id));
    CREATE INDEX ix_jobs_status_verified ON app.job_listings(status,verified);
    REVOKE ALL ON app.job_sources, app.job_listings FROM PUBLIC,hunter_app;
    GRANT SELECT ON app.job_sources, app.job_listings TO hunter_app;
    """)


def downgrade():
    op.get_bind().exec_driver_sql("DROP TABLE app.job_listings, app.job_sources")
