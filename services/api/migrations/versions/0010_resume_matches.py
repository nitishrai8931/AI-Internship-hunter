"""Private, idempotent evidence-grounded resume matches."""
from alembic import op

revision = "0010_resume_matches"
down_revision = "0009_resume_extraction"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE app.resume_matches (
            id uuid CONSTRAINT pk_resume_matches PRIMARY KEY DEFAULT gen_random_uuid(),
            draft_id uuid NOT NULL, user_id uuid NOT NULL, algorithm_version varchar(20) NOT NULL,
            input_digest bytea NOT NULL, result jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT fk_matches_draft FOREIGN KEY(draft_id,user_id)
                REFERENCES app.candidate_drafts(id,user_id) ON DELETE CASCADE,
            CONSTRAINT uq_matches_input UNIQUE(draft_id,algorithm_version,input_digest),
            CONSTRAINT ck_resume_matches_version CHECK(algorithm_version='1'),
            CONSTRAINT ck_resume_matches_digest CHECK(octet_length(input_digest)=32),
            CONSTRAINT ck_resume_matches_result CHECK(jsonb_typeof(result)='object' AND octet_length(result::text)<=100000)
        );
        CREATE INDEX ix_matches_user_created ON app.resume_matches(user_id,created_at);
        ALTER TABLE app.resume_matches ENABLE ROW LEVEL SECURITY;
        ALTER TABLE app.resume_matches FORCE ROW LEVEL SECURITY;
        CREATE POLICY owner_operations ON app.resume_matches TO hunter_owner USING (true) WITH CHECK (true);
        CREATE POLICY own_rows ON app.resume_matches TO hunter_app
            USING (user_id=nullif(current_setting('hunter.user_id',true),'')::uuid)
            WITH CHECK (user_id=nullif(current_setting('hunter.user_id',true),'')::uuid);
        GRANT SELECT ON app.resume_matches TO hunter_app;
        GRANT INSERT(draft_id,user_id,algorithm_version,input_digest,result) ON app.resume_matches TO hunter_app;
    """)


def downgrade():
    raise RuntimeError("Forward-only migration. Restore a verified backup for recovery.")
