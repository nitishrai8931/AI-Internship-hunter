"""Private resume intake and restricted scanner queue."""
from alembic import op

revision = "0007_resume_intake"
down_revision = "0006_email_verification"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE app.resumes (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id uuid NOT NULL REFERENCES app.users(id) ON DELETE CASCADE,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_resumes_id_user_id UNIQUE(id,user_id)
        );
        CREATE INDEX ix_resumes_user_created ON app.resumes(user_id,created_at);
        CREATE TABLE app.resume_versions (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            resume_id uuid NOT NULL,
            user_id uuid NOT NULL,
            object_key uuid NOT NULL,
            sha256 bytea NOT NULL,
            byte_size integer NOT NULL,
            media_type varchar(150) NOT NULL,
            status varchar(20) NOT NULL DEFAULT 'quarantined',
            attempts integer NOT NULL DEFAULT 0,
            lease_id uuid,
            lease_until timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT fk_resume_versions_resume_id_user_id_resumes
                FOREIGN KEY(resume_id,user_id) REFERENCES app.resumes(id,user_id) ON DELETE CASCADE,
            CONSTRAINT uq_resume_versions_object_key UNIQUE(object_key),
            CONSTRAINT uq_resume_versions_user_hash UNIQUE(user_id,sha256),
            CONSTRAINT ck_resume_versions_digest CHECK(octet_length(sha256)=32),
            CONSTRAINT ck_resume_versions_size CHECK(byte_size BETWEEN 1 AND 10485760),
            CONSTRAINT ck_resume_versions_media CHECK(media_type IN
                ('application/pdf','application/vnd.openxmlformats-officedocument.wordprocessingml.document')),
            CONSTRAINT ck_resume_versions_status CHECK(status IN
                ('quarantined','scanning','clean','rejected','failed')),
            CONSTRAINT ck_resume_versions_attempts CHECK(attempts BETWEEN 0 AND 3)
        );
        CREATE INDEX ix_resume_versions_scan ON app.resume_versions(status,created_at);
    """)
    # Explicit names align with the ORM naming convention.
    op.execute("""
        ALTER TABLE app.resumes RENAME CONSTRAINT resumes_pkey TO pk_resumes;
        ALTER TABLE app.resumes RENAME CONSTRAINT resumes_user_id_fkey TO fk_resumes_user_id_users;
        ALTER TABLE app.resume_versions RENAME CONSTRAINT resume_versions_pkey TO pk_resume_versions;
    """)
    for table in ("resumes", "resume_versions"):
        op.execute(f"ALTER TABLE app.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE app.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY owner_operations ON app.{table} TO hunter_owner USING (true) WITH CHECK (true)")
        actor = "nullif(current_setting('hunter.user_id',true),'')::uuid"
        op.execute(f"CREATE POLICY own_rows ON app.{table} FOR SELECT TO hunter_app USING (user_id={actor})")
    op.execute("""
        GRANT SELECT ON app.resumes TO hunter_app;
        GRANT SELECT(id,resume_id,user_id,byte_size,media_type,status,created_at)
            ON app.resume_versions TO hunter_app;
        GRANT USAGE ON SCHEMA app TO hunter_scan;
    """)
    op.execute("""
        CREATE FUNCTION app.create_resume(rid uuid, vid uuid, obj uuid, digest bytea,
            bytes integer, media text) RETURNS text
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp SET row_security=on AS $fn$
        DECLARE actor uuid := nullif(current_setting('hunter.user_id',true),'')::uuid;
            used bigint; amount bigint;
        BEGIN
            IF actor IS NULL OR rid IS NULL OR vid IS NULL OR obj IS NULL THEN
                RAISE EXCEPTION 'Invalid context';
            END IF;
            PERFORM pg_advisory_xact_lock(hashtextextended(actor::text, 73103));
            IF EXISTS(SELECT 1 FROM app.resume_versions WHERE user_id=actor AND sha256=digest) THEN
                RETURN 'duplicate';
            END IF;
            SELECT coalesce(sum(byte_size),0),count(*) INTO used,amount
                FROM app.resume_versions WHERE user_id=actor;
            IF used+bytes > 104857600 OR amount >= 20 THEN RETURN 'quota'; END IF;
            INSERT INTO app.resumes(id,user_id) VALUES(rid,actor);
            INSERT INTO app.resume_versions(id,resume_id,user_id,object_key,sha256,byte_size,media_type)
                VALUES(vid,rid,actor,obj,digest,bytes,media);
            RETURN 'created';
        END $fn$;
    """)
    op.execute("""
        CREATE FUNCTION app.claim_resume() RETURNS TABLE(version_id uuid, object_key uuid,
            digest bytea, lease uuid)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp SET row_security=on AS $fn$
        DECLARE item uuid; lid uuid := gen_random_uuid();
        BEGIN
            UPDATE app.resume_versions SET status='failed',lease_id=NULL,lease_until=NULL
                WHERE status='scanning' AND lease_until<=clock_timestamp() AND attempts>=3;
            SELECT id INTO item FROM app.resume_versions
                WHERE (status='quarantined' OR (status='scanning' AND lease_until<=clock_timestamp()))
                  AND attempts<3 ORDER BY created_at,id FOR UPDATE SKIP LOCKED LIMIT 1;
            IF item IS NULL THEN RETURN; END IF;
            RETURN QUERY UPDATE app.resume_versions v SET status='scanning',attempts=v.attempts+1,
                lease_id=lid,lease_until=clock_timestamp()+interval '120 seconds'
                WHERE v.id=item RETURNING v.id,v.object_key,v.sha256,lid;
        END $fn$;
    """)
    op.execute("""
        CREATE FUNCTION app.finish_resume(vid uuid, lid uuid, result text) RETURNS boolean
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp SET row_security=on AS $fn$
        BEGIN
            IF result IS NULL OR result NOT IN ('clean','rejected','retry') THEN RAISE EXCEPTION 'Invalid result'; END IF;
            UPDATE app.resume_versions SET status=CASE WHEN result<>'retry' THEN result
                WHEN attempts>=3 THEN 'failed' ELSE 'quarantined' END,lease_id=NULL,lease_until=NULL
                WHERE id=vid AND lease_id=lid AND status='scanning' AND lease_until>clock_timestamp();
            RETURN FOUND;
        END $fn$;
    """)
    op.execute("""
        CREATE FUNCTION app.resume_object_referenced(obj uuid) RETURNS boolean
        LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp SET row_security=on
        AS $fn$ SELECT EXISTS(SELECT 1 FROM app.resume_versions WHERE object_key=obj) $fn$;
    """)
    for signature, role in (
        ("app.create_resume(uuid,uuid,uuid,bytea,integer,text)", "hunter_app"),
        ("app.claim_resume()", "hunter_scan"),
        ("app.finish_resume(uuid,uuid,text)", "hunter_scan"),
        ("app.resume_object_referenced(uuid)", "hunter_scan"),
    ):
        op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO {role}")


def downgrade():
    raise RuntimeError("Forward-only migration. Restore a verified backup for recovery.")
