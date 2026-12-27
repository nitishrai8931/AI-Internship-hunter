"""Durable evidence-grounded resume extraction."""
from alembic import op

revision = "0009_resume_extraction"
down_revision = "0008_resume_parsing"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE app.resume_text_blocks ADD CONSTRAINT uq_text_blocks_id_user UNIQUE(id,user_id);
        CREATE TABLE app.resume_extraction_jobs (
            id uuid CONSTRAINT pk_resume_extraction_jobs PRIMARY KEY DEFAULT gen_random_uuid(),
            parse_job_id uuid NOT NULL, user_id uuid NOT NULL,
            extractor_version varchar(20) NOT NULL DEFAULT '1',
            status varchar(20) NOT NULL DEFAULT 'pending', attempts integer NOT NULL DEFAULT 0,
            lease_id uuid, lease_until timestamptz, next_attempt_at timestamptz NOT NULL DEFAULT now(),
            failure_code varchar(20), created_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz,
            CONSTRAINT fk_extract_jobs_parse FOREIGN KEY(parse_job_id,user_id)
                REFERENCES app.resume_parse_jobs(id,user_id) ON DELETE CASCADE,
            CONSTRAINT uq_extract_jobs_version UNIQUE(parse_job_id,extractor_version),
            CONSTRAINT uq_extract_jobs_id_user UNIQUE(id,user_id),
            CONSTRAINT ck_resume_extraction_jobs_version CHECK(extractor_version='1'),
            CONSTRAINT ck_resume_extraction_jobs_status CHECK(status IN ('pending','running','completed','failed','expired')),
            CONSTRAINT ck_resume_extraction_jobs_attempts CHECK(attempts BETWEEN 0 AND 3),
            CONSTRAINT ck_resume_extraction_jobs_failure CHECK(failure_code IS NULL OR failure_code IN ('invalid','retry','timeout'))
        );
        CREATE INDEX ix_extract_jobs_claim ON app.resume_extraction_jobs(status,next_attempt_at,created_at);
        CREATE TABLE app.candidate_drafts (
            id uuid CONSTRAINT pk_candidate_drafts PRIMARY KEY DEFAULT gen_random_uuid(),
            job_id uuid NOT NULL, user_id uuid NOT NULL,
            missing jsonb NOT NULL, uncertain jsonb NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT fk_drafts_job FOREIGN KEY(job_id,user_id)
                REFERENCES app.resume_extraction_jobs(id,user_id) ON DELETE CASCADE,
            CONSTRAINT uq_drafts_job UNIQUE(job_id), CONSTRAINT uq_drafts_id_user UNIQUE(id,user_id),
            CONSTRAINT ck_candidate_drafts_arrays CHECK(jsonb_typeof(missing)='array' AND
                jsonb_typeof(uncertain)='array' AND jsonb_array_length(missing)<=6 AND jsonb_array_length(uncertain)<=6)
        );
        CREATE TABLE app.resume_extraction_claims (
            id uuid CONSTRAINT pk_resume_extraction_claims PRIMARY KEY DEFAULT gen_random_uuid(),
            draft_id uuid NOT NULL, user_id uuid NOT NULL, ordinal integer NOT NULL,
            category varchar(30) NOT NULL, value varchar(300) NOT NULL,
            CONSTRAINT fk_claims_draft FOREIGN KEY(draft_id,user_id)
                REFERENCES app.candidate_drafts(id,user_id) ON DELETE CASCADE,
            CONSTRAINT uq_claims_ordinal UNIQUE(draft_id,ordinal), CONSTRAINT uq_claims_id_user UNIQUE(id,user_id),
            CONSTRAINT ck_resume_extraction_claims_category CHECK(category IN
                ('technical_skills','education','work_experience','internships','certifications','projects')),
            CONSTRAINT ck_resume_extraction_claims_value CHECK(char_length(value) BETWEEN 1 AND 300),
            CONSTRAINT ck_resume_extraction_claims_ordinal CHECK(ordinal BETWEEN 1 AND 300)
        );
        CREATE TABLE app.resume_extraction_evidence (
            id uuid CONSTRAINT pk_resume_extraction_evidence PRIMARY KEY DEFAULT gen_random_uuid(),
            claim_id uuid NOT NULL, user_id uuid NOT NULL, block_id uuid NOT NULL,
            start_offset integer NOT NULL, end_offset integer NOT NULL,
            page integer, paragraph integer, table_no integer, row_no integer, cell_no integer,
            CONSTRAINT fk_evidence_claim FOREIGN KEY(claim_id,user_id)
                REFERENCES app.resume_extraction_claims(id,user_id) ON DELETE CASCADE,
            CONSTRAINT fk_evidence_block FOREIGN KEY(block_id,user_id)
                REFERENCES app.resume_text_blocks(id,user_id) ON DELETE CASCADE,
            CONSTRAINT uq_evidence_claim UNIQUE(claim_id),
            CONSTRAINT ck_resume_extraction_evidence_span CHECK(start_offset>=0 AND end_offset<=12000
                AND end_offset>start_offset AND end_offset-start_offset<=300)
        );
        CREATE INDEX ix_evidence_block ON app.resume_extraction_evidence(block_id,user_id);
    """)
    actor = "nullif(current_setting('hunter.user_id',true),'')::uuid"
    for table in ("resume_extraction_jobs", "candidate_drafts", "resume_extraction_claims", "resume_extraction_evidence"):
        op.execute(f"ALTER TABLE app.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE app.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY owner_operations ON app.{table} TO hunter_owner USING (true) WITH CHECK (true)")
        op.execute(f"CREATE POLICY own_rows ON app.{table} FOR SELECT TO hunter_app USING (user_id={actor})")
        op.execute(f"GRANT SELECT ON app.{table} TO hunter_app")
    op.execute("GRANT SELECT(id) ON app.resume_parse_jobs TO hunter_app")
    op.execute("""
        CREATE FUNCTION app.claim_extract() RETURNS TABLE(job uuid, lease uuid, sources jsonb)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp SET row_security=on AS $fn$
        DECLARE item uuid; lid uuid:=gen_random_uuid();
        BEGIN
            UPDATE app.resume_extraction_jobs SET status='failed',failure_code='timeout',
                finished_at=clock_timestamp(),lease_id=NULL,lease_until=NULL
                WHERE status='running' AND lease_until<=clock_timestamp() AND attempts>=3;
            INSERT INTO app.resume_extraction_jobs(parse_job_id,user_id,extractor_version)
                SELECT p.id,p.user_id,'1' FROM app.resume_parse_jobs p
                JOIN app.resume_versions v ON v.id=p.version_id AND v.user_id=p.user_id
                WHERE p.status='completed' AND v.status='clean'
                ON CONFLICT ON CONSTRAINT uq_extract_jobs_version DO NOTHING;
            SELECT j.id INTO item FROM app.resume_extraction_jobs j
                JOIN app.resume_parse_jobs p ON p.id=j.parse_job_id AND p.user_id=j.user_id
                JOIN app.resume_versions v ON v.id=p.version_id AND v.user_id=p.user_id
                WHERE p.status='completed' AND v.status='clean' AND j.attempts<3 AND
                  ((j.status='pending' AND j.next_attempt_at<=clock_timestamp()) OR
                   (j.status='running' AND j.lease_until<=clock_timestamp()))
                ORDER BY j.created_at,j.id FOR UPDATE OF j SKIP LOCKED LIMIT 1;
            IF item IS NULL THEN RETURN; END IF;
            UPDATE app.resume_extraction_jobs SET status='running',attempts=attempts+1,
                lease_id=lid,lease_until=clock_timestamp()+interval '120 seconds',failure_code=NULL WHERE id=item;
            RETURN QUERY SELECT j.id,lid,coalesce((SELECT jsonb_agg(jsonb_build_object(
                'id',b.id,'ordinal',b.ordinal,'content',b.content,'page',b.page,'paragraph',b.paragraph)
                ORDER BY b.ordinal) FROM app.resume_text_blocks b
                WHERE b.job_id=j.parse_job_id AND b.user_id=j.user_id),'[]'::jsonb)
                FROM app.resume_extraction_jobs j WHERE j.id=item;
        END $fn$;
    """)
    op.execute("""
        CREATE FUNCTION app.finish_extract(jid uuid,lid uuid,outcome text,payload jsonb) RETURNS boolean
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp SET row_security=on AS $fn$
        DECLARE j app.resume_extraction_jobs%ROWTYPE; b app.resume_text_blocks%ROWTYPE;
            c jsonb; did uuid; cid uuid; n integer:=0; s integer; e integer; cat text; val text;
            cats text[]:=ARRAY['technical_skills','education','work_experience','internships','certifications','projects'];
            present text[]:=ARRAY[]::text[]; missing_cats text[];
        BEGIN
            IF outcome IS NULL OR outcome NOT IN ('completed','retry','invalid') OR payload IS NULL
                OR jsonb_typeof(payload)<>'object' OR octet_length(payload::text)>300000 THEN
                RAISE EXCEPTION 'Invalid result';
            END IF;
            SELECT * INTO j FROM app.resume_extraction_jobs WHERE id=jid AND lease_id=lid
                AND status='running' AND lease_until>clock_timestamp() FOR UPDATE;
            IF NOT FOUND THEN RETURN false; END IF;
            IF outcome='completed' THEN
                IF NOT EXISTS (SELECT 1 FROM app.resume_parse_jobs p JOIN app.resume_versions v
                    ON v.id=p.version_id AND v.user_id=p.user_id WHERE p.id=j.parse_job_id
                    AND p.user_id=j.user_id AND p.status='completed' AND v.status='clean') OR
                    jsonb_typeof(payload->'claims') IS DISTINCT FROM 'array' OR
                    jsonb_typeof(payload->'uncertain') IS DISTINCT FROM 'array' OR
                    jsonb_array_length(payload->'claims')>300 OR jsonb_array_length(payload->'uncertain')>6 OR
                    EXISTS (SELECT 1 FROM jsonb_array_elements_text(payload->'uncertain') u
                        WHERE u IS NULL OR NOT (u=ANY(cats))) THEN RAISE EXCEPTION 'Invalid result'; END IF;
                FOR c IN SELECT * FROM jsonb_array_elements(payload->'claims') LOOP
                    cat:=c->>'category'; val:=c->>'value'; s:=(c->>'start')::integer; e:=(c->>'end')::integer;
                    IF cat IS NULL OR NOT(cat=ANY(cats)) OR val IS NULL OR char_length(val) NOT BETWEEN 1 AND 300
                        OR s IS NULL OR e IS NULL OR s<0 OR e<=s OR e>12000 THEN RAISE EXCEPTION 'Invalid claim'; END IF;
                    SELECT * INTO b FROM app.resume_text_blocks WHERE id=(c->>'block_id')::uuid
                        AND user_id=j.user_id AND job_id=j.parse_job_id;
                    IF NOT FOUND OR substring(b.content FROM s+1 FOR e-s) IS DISTINCT FROM val THEN
                        RAISE EXCEPTION 'Unsupported claim'; END IF;
                    IF NOT(cat=ANY(present)) THEN present:=array_append(present,cat); END IF;
                END LOOP;
                SELECT coalesce(array_agg(x),ARRAY[]::text[]) INTO missing_cats FROM unnest(cats) x WHERE NOT(x=ANY(present));
                INSERT INTO app.candidate_drafts(job_id,user_id,missing,uncertain)
                    VALUES(j.id,j.user_id,to_jsonb(missing_cats),payload->'uncertain') RETURNING id INTO did;
                FOR c IN SELECT * FROM jsonb_array_elements(payload->'claims') LOOP
                    n:=n+1; s:=(c->>'start')::integer; e:=(c->>'end')::integer;
                    SELECT * INTO b FROM app.resume_text_blocks WHERE id=(c->>'block_id')::uuid
                        AND user_id=j.user_id AND job_id=j.parse_job_id;
                    INSERT INTO app.resume_extraction_claims(draft_id,user_id,ordinal,category,value)
                        VALUES(did,j.user_id,n,c->>'category',c->>'value') RETURNING id INTO cid;
                    INSERT INTO app.resume_extraction_evidence(claim_id,user_id,block_id,start_offset,end_offset,
                        page,paragraph,table_no,row_no,cell_no)
                        VALUES(cid,j.user_id,b.id,s,e,b.page,b.paragraph,b.table_no,b.row_no,b.cell_no);
                END LOOP;
            ELSIF payload<>'{}'::jsonb THEN RAISE EXCEPTION 'Unexpected result'; END IF;
            UPDATE app.resume_extraction_jobs SET status=CASE WHEN outcome='completed' THEN 'completed'
                WHEN outcome='invalid' OR j.attempts>=3 THEN 'failed' ELSE 'pending' END,
                failure_code=CASE WHEN outcome='completed' THEN NULL WHEN outcome='invalid' THEN 'invalid' ELSE 'retry' END,
                next_attempt_at=clock_timestamp()+make_interval(secs=>j.attempts*5),
                finished_at=CASE WHEN outcome='completed' OR outcome='invalid' OR j.attempts>=3 THEN clock_timestamp() ELSE NULL END,
                lease_id=NULL,lease_until=NULL WHERE id=jid;
            RETURN true;
        END $fn$;
    """)
    # Parsed text retention must also remove derived private content and invalidate leases.
    op.execute("""
        CREATE FUNCTION app.expire_extract() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
        SET search_path=pg_catalog,pg_temp SET row_security=on AS $fn$
        BEGIN
            DELETE FROM app.candidate_drafts d USING app.resume_extraction_jobs j
                WHERE d.job_id=j.id AND j.parse_job_id=OLD.job_id AND j.user_id=OLD.user_id;
            UPDATE app.resume_extraction_jobs SET status='expired',lease_id=NULL,lease_until=NULL,failure_code=NULL
                WHERE parse_job_id=OLD.job_id AND user_id=OLD.user_id;
            RETURN OLD;
        END $fn$;
        CREATE TRIGGER expire_resume_extract BEFORE DELETE ON app.resume_text_blocks
            FOR EACH ROW EXECUTE FUNCTION app.expire_extract();
    """)
    for sig in ("app.claim_extract()", "app.finish_extract(uuid,uuid,text,jsonb)", "app.expire_extract()"):
        op.execute(f"REVOKE ALL ON FUNCTION {sig} FROM PUBLIC")
    for sig in ("app.claim_extract()", "app.finish_extract(uuid,uuid,text,jsonb)"):
        op.execute(f"GRANT EXECUTE ON FUNCTION {sig} TO hunter_extract")
    op.execute("GRANT USAGE ON SCHEMA app TO hunter_extract")


def downgrade():
    raise RuntimeError("Forward-only migration. Restore a verified backup for recovery.")
