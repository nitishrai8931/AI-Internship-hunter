"""Forward-only offline ingestion ledger."""

from alembic import op

revision = "0014_job_ingestion"
down_revision = "0013_catalog_rls"


def upgrade():
    op.execute("""
    CREATE TABLE app.job_attempts (
      id uuid PRIMARY KEY, source text NOT NULL REFERENCES app.job_sources(name),
      observed timestamptz NOT NULL, requests integer NOT NULL,
      outcome text NOT NULL, retry_at timestamptz,
      CONSTRAINT ck_job_attempts_limits CHECK(requests BETWEEN 1 AND 5 AND outcome IN ('success','failed','limited'))
    );
    CREATE INDEX ix_attempt_source_time ON app.job_attempts(source,observed);
    CREATE INDEX ix_catalog_order ON app.job_listings(verified DESC,id);
    ALTER TABLE app.job_attempts ENABLE ROW LEVEL SECURITY;
    ALTER TABLE app.job_attempts FORCE ROW LEVEL SECURITY;
    REVOKE ALL ON app.job_attempts FROM PUBLIC,hunter_app;
    GRANT USAGE ON SCHEMA app TO hunter_ingest;
    GRANT SELECT ON app.job_sources TO hunter_ingest;
    GRANT SELECT,INSERT ON app.job_attempts TO hunter_ingest;
    GRANT SELECT,INSERT,UPDATE(status,verified,payload) ON app.job_listings TO hunter_ingest;
    CREATE POLICY ingestion_source ON app.job_sources FOR SELECT TO hunter_ingest USING(name='synthetic');
    CREATE POLICY ingestion_rows ON app.job_listings TO hunter_ingest USING(source='synthetic')
      WITH CHECK(source='synthetic' AND payload->>'synthetic'='true');
    CREATE POLICY ingestion_history ON app.job_attempts TO hunter_ingest USING(source='synthetic')
      WITH CHECK(source='synthetic');
    CREATE POLICY owner_history ON app.job_attempts TO hunter_owner USING(true) WITH CHECK(true);
    """)


def downgrade():
    raise RuntimeError("Forward only. Restore a verified backup.")
