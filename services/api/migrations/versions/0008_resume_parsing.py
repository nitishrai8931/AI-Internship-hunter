"""Private, versioned resume parsing jobs and bounded text blocks."""
from alembic import op

revision = "0008_resume_parsing"
down_revision = "0007_resume_intake"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE app.resume_versions ADD CONSTRAINT uq_resume_versions_id_user UNIQUE(id,user_id);
        CREATE TABLE app.resume_parse_jobs (
            id uuid CONSTRAINT pk_resume_parse_jobs PRIMARY KEY DEFAULT gen_random_uuid(),
            version_id uuid NOT NULL, user_id uuid NOT NULL,
            parser_version varchar(20) NOT NULL DEFAULT '1',
            status varchar(20) NOT NULL DEFAULT 'pending', attempts integer NOT NULL DEFAULT 0,
            lease_id uuid, lease_until timestamptz, failure_code varchar(20),
            created_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz,
            CONSTRAINT fk_resume_parse_jobs_version_id_user_id_resume_versions
                FOREIGN KEY(version_id,user_id) REFERENCES app.resume_versions(id,user_id) ON DELETE CASCADE,
            CONSTRAINT uq_parse_jobs_version_parser UNIQUE(version_id,parser_version),
            CONSTRAINT uq_parse_jobs_id_user UNIQUE(id,user_id),
            CONSTRAINT ck_resume_parse_jobs_status CHECK(status IN
                ('pending','running','completed','partial','unsupported','failed','expired')),
            CONSTRAINT ck_resume_parse_jobs_attempts CHECK(attempts BETWEEN 0 AND 3),
            CONSTRAINT ck_resume_parse_jobs_parser CHECK(parser_version='1'),
            CONSTRAINT ck_resume_parse_jobs_failure CHECK(failure_code IS NULL OR
                failure_code IN ('retry','integrity','timeout','invalid'))
        );
        CREATE INDEX ix_parse_jobs_claim ON app.resume_parse_jobs(status,created_at);
        CREATE TABLE app.resume_text_blocks (
            id uuid CONSTRAINT pk_resume_text_blocks PRIMARY KEY DEFAULT gen_random_uuid(),
            job_id uuid NOT NULL, user_id uuid NOT NULL, ordinal integer NOT NULL,
            kind varchar(20) NOT NULL, content text NOT NULL, page integer, paragraph integer,
            table_no integer, row_no integer, cell_no integer,
            CONSTRAINT fk_resume_text_blocks_job_id_user_id_resume_parse_jobs
                FOREIGN KEY(job_id,user_id) REFERENCES app.resume_parse_jobs(id,user_id) ON DELETE CASCADE,
            CONSTRAINT uq_text_blocks_job_ordinal UNIQUE(job_id,ordinal),
            CONSTRAINT ck_resume_text_blocks_ordinal CHECK(ordinal BETWEEN 1 AND 2000),
            CONSTRAINT ck_resume_text_blocks_content CHECK(char_length(content) BETWEEN 1 AND 12000),
            CONSTRAINT ck_resume_text_blocks_kind CHECK(kind IN ('text','paragraph','table_cell')),
            CONSTRAINT ck_resume_text_blocks_page CHECK(page IS NULL OR page BETWEEN 1 AND 100),
            CONSTRAINT ck_resume_text_blocks_paragraph CHECK(paragraph IS NULL OR paragraph BETWEEN 1 AND 100000),
            CONSTRAINT ck_resume_text_blocks_table_ref CHECK(
                (table_no IS NULL AND row_no IS NULL AND cell_no IS NULL) OR
                (table_no IS NOT NULL AND row_no IS NOT NULL AND cell_no IS NOT NULL
                 AND table_no>0 AND row_no>0 AND cell_no>0))
        );
    """)
    for table in ("resume_parse_jobs", "resume_text_blocks"):
        op.execute(f"ALTER TABLE app.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE app.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY owner_operations ON app.{table} TO hunter_owner USING (true) WITH CHECK (true)")
    actor = "nullif(current_setting('hunter.user_id',true),'')::uuid"
    op.execute(f"CREATE POLICY own_rows ON app.resume_parse_jobs FOR SELECT TO hunter_app USING (user_id={actor})")
    op.execute("""
        GRANT SELECT(version_id,user_id,parser_version,status,created_at,finished_at)
            ON app.resume_parse_jobs TO hunter_app;
        GRANT USAGE ON SCHEMA app TO hunter_parse;
    """)
    op.execute("""
        CREATE FUNCTION app.claim_parse() RETURNS TABLE(job uuid, version_id uuid, object_key uuid,
            digest bytea, media text, lease uuid)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp SET row_security=on AS $fn$
        DECLARE item uuid; lid uuid := gen_random_uuid();
        BEGIN
            DELETE FROM app.resume_text_blocks b USING app.resume_parse_jobs j
                WHERE b.job_id=j.id AND j.finished_at < clock_timestamp()-interval '30 days'
                  AND j.status IN ('completed','partial');
            UPDATE app.resume_parse_jobs SET status='expired',failure_code=NULL
                WHERE finished_at < clock_timestamp()-interval '30 days' AND status IN ('completed','partial');
            UPDATE app.resume_parse_jobs SET status='failed',failure_code='timeout',
                finished_at=clock_timestamp(),lease_id=NULL,lease_until=NULL
                WHERE status='running' AND lease_until<=clock_timestamp() AND attempts>=3;
            INSERT INTO app.resume_parse_jobs(version_id,user_id,parser_version)
                SELECT v.id,v.user_id,'1' FROM app.resume_versions v
                WHERE v.status='clean' AND NOT EXISTS (SELECT 1 FROM app.resume_parse_jobs j
                    WHERE j.version_id=v.id AND j.parser_version='1')
                ON CONFLICT ON CONSTRAINT uq_parse_jobs_version_parser DO NOTHING;
            SELECT j.id INTO item FROM app.resume_parse_jobs j
                JOIN app.resume_versions v ON v.id=j.version_id AND v.user_id=j.user_id
                WHERE v.status='clean' AND j.attempts<3 AND
                    (j.status='pending' OR (j.status='running' AND j.lease_until<=clock_timestamp()))
                ORDER BY j.created_at,j.id FOR UPDATE OF j SKIP LOCKED LIMIT 1;
            IF item IS NULL THEN RETURN; END IF;
            UPDATE app.resume_parse_jobs SET status='running',attempts=attempts+1,
                lease_id=lid,lease_until=clock_timestamp()+interval '120 seconds',failure_code=NULL
                WHERE id=item;
            RETURN QUERY SELECT j.id,j.version_id,v.object_key,v.sha256,v.media_type::text,lid
                FROM app.resume_parse_jobs j JOIN app.resume_versions v ON v.id=j.version_id
                WHERE j.id=item AND v.status='clean';
        END $fn$;
    """)
    op.execute("""
        CREATE FUNCTION app.finish_parse(jid uuid, lid uuid, outcome text, parts jsonb, reason text)
        RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp
        SET row_security=on AS $fn$
        DECLARE actor uuid; tries integer;
        BEGIN
            IF outcome IS NULL OR outcome NOT IN ('completed','partial','unsupported','retry','integrity')
                OR parts IS NULL OR jsonb_typeof(parts)<>'array' OR jsonb_array_length(parts)>2000
                OR (reason IS NOT NULL AND reason NOT IN ('retry','integrity','timeout','invalid')) THEN
                RAISE EXCEPTION 'Invalid result';
            END IF;
            SELECT user_id,attempts INTO actor,tries FROM app.resume_parse_jobs
                WHERE id=jid AND lease_id=lid AND status='running' AND lease_until>clock_timestamp()
                FOR UPDATE;
            IF NOT FOUND THEN RETURN false; END IF;
            IF outcome IN ('completed','partial') THEN
                IF (SELECT coalesce(sum(char_length(x.text)),0) FROM
                    jsonb_to_recordset(parts) AS x(text text))>200000 THEN RAISE EXCEPTION 'Result limit'; END IF;
                INSERT INTO app.resume_text_blocks(job_id,user_id,ordinal,kind,content,page,paragraph,
                    table_no,row_no,cell_no)
                SELECT jid,actor,x.ordinal,x.kind,x.text,x.page,x.paragraph,x.table_no,x.row_no,x.cell_no
                FROM jsonb_to_recordset(parts) AS x(ordinal integer,kind text,text text,page integer,
                    paragraph integer,table_no integer,row_no integer,cell_no integer);
            ELSIF jsonb_array_length(parts)<>0 THEN RAISE EXCEPTION 'Unexpected result'; END IF;
            UPDATE app.resume_parse_jobs SET status=CASE
                WHEN outcome='integrity' THEN 'failed'
                WHEN outcome='retry' AND tries>=3 THEN 'failed'
                WHEN outcome='retry' THEN 'pending' ELSE outcome END,
                failure_code=CASE WHEN outcome='integrity' THEN 'integrity'
                    WHEN outcome='retry' THEN coalesce(reason,'retry')
                    WHEN outcome='unsupported' THEN 'invalid' ELSE NULL END,
                finished_at=CASE WHEN outcome='retry' AND tries<3 THEN NULL ELSE clock_timestamp() END,
                lease_id=NULL,lease_until=NULL WHERE id=jid;
            RETURN true;
        END $fn$;
    """)
    for sig in ("app.claim_parse()", "app.finish_parse(uuid,uuid,text,jsonb,text)"):
        op.execute(f"REVOKE ALL ON FUNCTION {sig} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {sig} TO hunter_parse")


def downgrade():
    raise RuntimeError("Forward-only migration. Restore a verified backup for recovery.")
