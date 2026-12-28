"""Private preparation only. Authenticated owners can append, never rewrite."""

from alembic import op

revision = "0017_application_drafts"
down_revision = "0016_discovery_operations"


def upgrade():
    op.execute("""
    CREATE TABLE app.application_drafts(
      id uuid PRIMARY KEY, user_id uuid NOT NULL, version_id uuid NOT NULL,
      source text NOT NULL REFERENCES app.job_sources(name),external_id text NOT NULL,
      snapshot jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), expires_at timestamptz NOT NULL,
      CONSTRAINT fk_application_version FOREIGN KEY(version_id,user_id)
        REFERENCES app.tailored_versions(id,user_id) ON DELETE CASCADE,
      CONSTRAINT uq_application_owner UNIQUE(id,user_id),
      CONSTRAINT uq_application_opportunity UNIQUE(user_id,source,external_id),
      CONSTRAINT ck_application_drafts_scope CHECK(source='synthetic' AND expires_at>created_at
        AND expires_at<=created_at+interval '30 days'));
    CREATE INDEX ix_application_owner ON app.application_drafts(user_id,created_at);
    CREATE TABLE app.application_history(
      draft_id uuid, user_id uuid NOT NULL, seq integer, state text NOT NULL, content jsonb NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(draft_id,seq),
      CONSTRAINT fk_application_owner FOREIGN KEY(draft_id,user_id)
        REFERENCES app.application_drafts(id,user_id) ON DELETE CASCADE,
      CONSTRAINT ck_application_history_state CHECK(seq BETWEEN 1 AND 100 AND
        state IN ('draft','needs_review','approved','discarded','invalidated')));
    ALTER TABLE app.application_drafts ENABLE ROW LEVEL SECURITY;
    ALTER TABLE app.application_drafts FORCE ROW LEVEL SECURITY;
    ALTER TABLE app.application_history ENABLE ROW LEVEL SECURITY;
    ALTER TABLE app.application_history FORCE ROW LEVEL SECURITY;
    CREATE POLICY owner_access ON app.application_drafts TO hunter_owner USING(true);
    CREATE POLICY owner_access ON app.application_history TO hunter_owner USING(true);
    CREATE POLICY private_draft ON app.application_drafts TO hunter_app USING(
      user_id=nullif(current_setting('hunter.user_id',true),'')::uuid AND expires_at>now()
      AND EXISTS(SELECT FROM app.tailored_approvals a WHERE a.version_id=application_drafts.version_id
        AND a.user_id=application_drafts.user_id));
    CREATE POLICY private_history ON app.application_history TO hunter_app USING(
      user_id=nullif(current_setting('hunter.user_id',true),'')::uuid AND EXISTS(
        SELECT FROM app.application_drafts d WHERE d.id=draft_id AND d.user_id=application_history.user_id));
    GRANT SELECT ON app.application_drafts,app.application_history TO hunter_app;
    GRANT INSERT(id,user_id,version_id,source,external_id,snapshot,expires_at) ON app.application_drafts TO hunter_app;
    GRANT INSERT(draft_id,user_id,seq,state,content) ON app.application_history TO hunter_app;
    CREATE FUNCTION app.check_application_event() RETURNS trigger LANGUAGE plpgsql
      SET search_path=pg_catalog,pg_temp AS $$
    DECLARE last_row app.application_history;
    BEGIN
      SELECT * INTO last_row FROM app.application_history WHERE draft_id=NEW.draft_id ORDER BY seq DESC LIMIT 1;
      IF NEW.seq<>coalesce(last_row.seq,0)+1 OR last_row.state IN ('discarded','invalidated')
        OR (NEW.seq=1 AND NEW.state<>'draft')
        OR (NEW.state='approved' AND last_row.state IS DISTINCT FROM 'needs_review')
        OR (NEW.state='needs_review' AND last_row.state IS DISTINCT FROM 'draft')
        OR (NEW.state<>'draft' AND NEW.content IS DISTINCT FROM last_row.content)
        OR (NEW.state='draft' AND NEW.content=last_row.content)
      THEN RAISE EXCEPTION 'invalid preparation transition'; END IF;
      RETURN NEW;
    END $$;
    CREATE TRIGGER application_transition BEFORE INSERT ON app.application_history
      FOR EACH ROW EXECUTE FUNCTION app.check_application_event();
    """)


def downgrade():
    raise RuntimeError("Restore a verified backup")
