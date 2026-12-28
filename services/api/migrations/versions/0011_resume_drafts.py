"""Private, immutable and evidence-linked tailored resume versions."""
from alembic import op

revision = "0011_resume_drafts"
down_revision = "0010_resume_matches"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE app.resume_matches ADD CONSTRAINT uq_matches_source_owner UNIQUE(id,draft_id,user_id);
        CREATE TABLE app.tailored_resumes (
            id uuid CONSTRAINT pk_tailored_resumes PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id uuid NOT NULL, match_id uuid NOT NULL, source_draft_id uuid NOT NULL,
            generator_version varchar(20) NOT NULL DEFAULT '1',
            created_at timestamptz NOT NULL DEFAULT now(),
            expires_at timestamptz NOT NULL DEFAULT (now()+interval '30 days'),
            CONSTRAINT fk_tailored_match FOREIGN KEY(match_id,source_draft_id,user_id)
                REFERENCES app.resume_matches(id,draft_id,user_id) ON DELETE CASCADE,
            CONSTRAINT uq_tailored_match UNIQUE(match_id,generator_version),
            CONSTRAINT uq_tailored_owner UNIQUE(id,user_id),
            CONSTRAINT ck_tailored_version CHECK(generator_version='1'),
            CONSTRAINT ck_tailored_expiry CHECK(expires_at>created_at AND expires_at<=created_at+interval '30 days')
        );
        CREATE INDEX ix_tailored_owner ON app.tailored_resumes(user_id,created_at);
        CREATE TABLE app.tailored_versions (
            id uuid CONSTRAINT pk_tailored_versions PRIMARY KEY DEFAULT gen_random_uuid(),
            draft_id uuid NOT NULL, user_id uuid NOT NULL, version_no integer NOT NULL,
            claim_ids jsonb NOT NULL, content_digest bytea NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT fk_tailored_version_draft FOREIGN KEY(draft_id,user_id)
                REFERENCES app.tailored_resumes(id,user_id) ON DELETE CASCADE,
            CONSTRAINT uq_tailored_version_no UNIQUE(draft_id,version_no),
            CONSTRAINT uq_tailored_version_digest UNIQUE(draft_id,content_digest),
            CONSTRAINT uq_tailored_version_owner UNIQUE(id,user_id),
            CONSTRAINT ck_tailored_version_no CHECK(version_no BETWEEN 1 AND 50),
            CONSTRAINT ck_tailored_version_ids CHECK(jsonb_typeof(claim_ids)='array'
                AND jsonb_array_length(claim_ids) BETWEEN 1 AND 100),
            CONSTRAINT ck_tailored_version_digest CHECK(octet_length(content_digest)=32)
        );
        CREATE TABLE app.tailored_approvals (
            version_id uuid CONSTRAINT pk_tailored_approvals PRIMARY KEY, user_id uuid NOT NULL,
            approved_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT fk_tailored_approval_version FOREIGN KEY(version_id,user_id)
                REFERENCES app.tailored_versions(id,user_id) ON DELETE CASCADE
        );
    """)
    actor = "nullif(current_setting('hunter.user_id',true),'')::uuid"
    for table in ("tailored_resumes", "tailored_versions", "tailored_approvals"):
        op.execute(f"ALTER TABLE app.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE app.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY owner_operations ON app.{table} TO hunter_owner USING (true) WITH CHECK (true)")
    op.execute(f"""
        CREATE POLICY own_rows ON app.tailored_resumes TO hunter_app
            USING (user_id={actor} AND expires_at>now()) WITH CHECK (user_id={actor});
        CREATE POLICY own_rows ON app.tailored_versions TO hunter_app
            USING (user_id={actor} AND EXISTS(SELECT 1 FROM app.tailored_resumes d
                WHERE d.id=draft_id AND d.user_id=tailored_versions.user_id))
            WITH CHECK (user_id={actor} AND EXISTS(SELECT 1 FROM app.tailored_resumes d
                WHERE d.id=draft_id AND d.user_id=tailored_versions.user_id));
        CREATE POLICY own_rows ON app.tailored_approvals TO hunter_app
            USING (user_id={actor} AND EXISTS(SELECT 1 FROM app.tailored_versions v
                WHERE v.id=version_id AND v.user_id=tailored_approvals.user_id))
            WITH CHECK (user_id={actor} AND EXISTS(SELECT 1 FROM app.tailored_versions v
                WHERE v.id=version_id AND v.user_id=tailored_approvals.user_id));
        GRANT SELECT ON app.tailored_resumes,app.tailored_versions,app.tailored_approvals TO hunter_app;
        GRANT INSERT(user_id,match_id,source_draft_id,generator_version) ON app.tailored_resumes TO hunter_app;
        GRANT INSERT(draft_id,user_id,version_no,claim_ids,content_digest) ON app.tailored_versions TO hunter_app;
        GRANT INSERT(version_id,user_id) ON app.tailored_approvals TO hunter_app;
    """)
    op.execute("""
        CREATE FUNCTION app.validate_tailored_claims() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp SET row_security=on AS $fn$
        DECLARE source_id uuid; item jsonb; claim uuid; seen uuid[]:=ARRAY[]::uuid[];
        BEGIN
            SELECT source_draft_id INTO source_id FROM app.tailored_resumes
                WHERE id=NEW.draft_id AND user_id=NEW.user_id AND expires_at>clock_timestamp();
            IF NOT FOUND OR jsonb_typeof(NEW.claim_ids) IS DISTINCT FROM 'array'
                OR jsonb_array_length(NEW.claim_ids) NOT BETWEEN 1 AND 100 THEN
                RAISE EXCEPTION 'Invalid draft'; END IF;
            FOR item IN SELECT * FROM jsonb_array_elements(NEW.claim_ids) LOOP
                IF jsonb_typeof(item)<>'string' THEN RAISE EXCEPTION 'Invalid claim'; END IF;
                claim:=(item #>> '{}')::uuid;
                IF claim=ANY(seen) OR NOT EXISTS(
                    SELECT 1 FROM app.resume_extraction_claims c
                    JOIN app.resume_extraction_evidence e ON e.claim_id=c.id AND e.user_id=c.user_id
                    WHERE c.id=claim AND c.draft_id=source_id AND c.user_id=NEW.user_id
                ) THEN RAISE EXCEPTION 'Invalid claim'; END IF;
                seen:=array_append(seen,claim);
            END LOOP;
            RETURN NEW;
        END $fn$;
        CREATE TRIGGER validate_tailored_claims BEFORE INSERT ON app.tailored_versions
            FOR EACH ROW EXECUTE FUNCTION app.validate_tailored_claims();
        CREATE FUNCTION app.delete_tailored(target uuid) RETURNS boolean
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp SET row_security=on AS $fn$
        DECLARE actor uuid:=nullif(current_setting('hunter.user_id',true),'')::uuid;
        BEGIN
            IF actor IS NULL THEN RETURN false; END IF;
            PERFORM pg_advisory_xact_lock(hashtextextended(actor::text,73105));
            DELETE FROM app.tailored_resumes WHERE id=target AND user_id=actor;
            RETURN FOUND;
        END $fn$;
        CREATE FUNCTION app.prune_tailored() RETURNS void
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp SET row_security=on AS $fn$
        DECLARE actor uuid:=nullif(current_setting('hunter.user_id',true),'')::uuid;
        BEGIN
            IF actor IS NULL THEN RETURN; END IF;
            PERFORM pg_advisory_xact_lock(hashtextextended(actor::text,73105));
            DELETE FROM app.tailored_resumes WHERE user_id=actor AND expires_at<=clock_timestamp();
        END $fn$;
    """)
    for sig in ("app.validate_tailored_claims()", "app.delete_tailored(uuid)", "app.prune_tailored()"):
        op.execute(f"REVOKE ALL ON FUNCTION {sig} FROM PUBLIC")
    for sig in ("app.delete_tailored(uuid)", "app.prune_tailored()"):
        op.execute(f"GRANT EXECUTE ON FUNCTION {sig} TO hunter_app")


def downgrade():
    raise RuntimeError("Forward-only migration. Restore a verified backup for recovery.")
