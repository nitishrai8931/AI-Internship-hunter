"""Private discovery settings and scheduled fixture runs."""

from alembic import op

revision = "0015_personalized_discovery"
down_revision = "0014_job_ingestion"


def upgrade():
    op.execute("""
    CREATE TABLE app.discovery_settings(
      id uuid PRIMARY KEY,user_id uuid NOT NULL REFERENCES app.users ON DELETE CASCADE,
      kind text NOT NULL,payload jsonb NOT NULL,hours integer,due timestamptz,expires timestamptz NOT NULL,
      CONSTRAINT uq_discovery_settings_id_user_id UNIQUE(id,user_id),
      CONSTRAINT ck_discovery_settings_kind CHECK(kind IN ('search','preferences') AND
        (hours IS NULL OR (kind='search' AND hours BETWEEN 1 AND 168))));
    CREATE UNIQUE INDEX uq_settings_preferences ON app.discovery_settings(user_id) WHERE kind='preferences';
    CREATE INDEX ix_settings_due ON app.discovery_settings(due);
    CREATE INDEX ix_settings_owner ON app.discovery_settings(user_id,kind);
    CREATE TABLE app.discovery_runs(
      search_id uuid, scheduled timestamptz,user_id uuid NOT NULL,lease uuid,until_at timestamptz,
      tries integer NOT NULL,state text NOT NULL,hits integer,
      PRIMARY KEY(search_id,scheduled),
      FOREIGN KEY(search_id,user_id) REFERENCES app.discovery_settings(id,user_id) ON DELETE CASCADE,
      CONSTRAINT ck_discovery_runs_state CHECK(tries BETWEEN 1 AND 3 AND state IN ('running','retry','done','failed','cancelled')));
    CREATE INDEX ix_runs_owner ON app.discovery_runs(user_id,scheduled);
    ALTER TABLE app.discovery_settings ENABLE ROW LEVEL SECURITY;
    ALTER TABLE app.discovery_settings FORCE ROW LEVEL SECURITY;
    ALTER TABLE app.discovery_runs ENABLE ROW LEVEL SECURITY;
    ALTER TABLE app.discovery_runs FORCE ROW LEVEL SECURITY;
    CREATE POLICY own ON app.discovery_settings TO hunter_app
      USING(user_id=nullif(current_setting('hunter.user_id',true),'')::uuid)
      WITH CHECK(user_id=nullif(current_setting('hunter.user_id',true),'')::uuid);
    CREATE POLICY own ON app.discovery_runs TO hunter_app
      USING(user_id=nullif(current_setting('hunter.user_id',true),'')::uuid);
    CREATE POLICY maintenance ON app.discovery_settings TO hunter_owner USING(true);
    CREATE POLICY maintenance ON app.discovery_runs TO hunter_owner USING(true);
    GRANT SELECT,INSERT,DELETE,UPDATE(payload,hours,due,expires) ON app.discovery_settings TO hunter_app;
    GRANT SELECT(search_id,scheduled,user_id,state,tries,hits),DELETE ON app.discovery_runs TO hunter_app;
    GRANT USAGE ON SCHEMA app TO hunter_schedule;
    GRANT SELECT ON app.job_listings,app.job_sources TO hunter_schedule;
    CREATE POLICY offline_read ON app.job_listings FOR SELECT TO hunter_schedule USING(source='synthetic');
    CREATE POLICY offline_policy ON app.job_sources FOR SELECT TO hunter_schedule USING(name='synthetic');
    CREATE FUNCTION app.discovery_claim() RETURNS TABLE(token uuid,filters jsonb)
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    DECLARE s app.discovery_settings; r app.discovery_runs; previous text;
    BEGIN
      DELETE FROM app.discovery_settings WHERE expires<=now();
      DELETE FROM app.discovery_runs WHERE scheduled<now()-interval '30 days';
      SELECT * INTO s FROM app.discovery_settings d WHERE d.due<=now() AND d.hours IS NOT NULL
        AND NOT EXISTS(SELECT FROM app.discovery_runs x WHERE x.search_id=d.id AND x.scheduled=d.due AND x.until_at>now())
        ORDER BY due,id LIMIT 1 FOR UPDATE SKIP LOCKED;
      IF NOT FOUND THEN RETURN; END IF;
      PERFORM pg_advisory_xact_lock(hashtextextended(s.user_id::text,4401));
      previous:=current_setting('hunter.subject',true);
      PERFORM set_config('hunter.subject',s.user_id::text,true);
      IF NOT EXISTS(SELECT FROM app.users WHERE id=s.user_id AND status='active') THEN
        UPDATE app.discovery_settings SET hours=NULL,due=NULL WHERE id=s.id;
        UPDATE app.discovery_runs SET state='cancelled',lease=NULL WHERE search_id=s.id AND scheduled=s.due;
        PERFORM set_config('hunter.subject',coalesce(previous,''),true);
        RETURN;
      END IF;
      PERFORM set_config('hunter.subject',coalesce(previous,''),true);
      SELECT * INTO r FROM app.discovery_runs WHERE search_id=s.id AND scheduled=s.due;
      IF r.tries>=3 THEN
        UPDATE app.discovery_runs SET state='failed',lease=NULL WHERE search_id=s.id AND scheduled=s.due;
        UPDATE app.discovery_settings SET due=now()+make_interval(hours=>s.hours) WHERE id=s.id;
        RETURN;
      END IF;
      IF r.tries IS NULL AND (SELECT count(*) FROM app.discovery_runs WHERE user_id=s.user_id AND scheduled>now()-interval '1 hour')>=10 THEN
        UPDATE app.discovery_settings SET due=now()+interval '1 hour' WHERE id=s.id;
        RETURN;
      END IF;
      token:=gen_random_uuid();
      INSERT INTO app.discovery_runs VALUES(s.id,s.due,s.user_id,token,now()+interval '60 seconds',1,'running',NULL)
        ON CONFLICT(search_id,scheduled) DO UPDATE SET tries=app.discovery_runs.tries+1,
          state='running',lease=excluded.lease,until_at=excluded.until_at;
      filters:=s.payload;
      RETURN NEXT;
    END $$;
    CREATE FUNCTION app.discovery_finish(t uuid,n integer) RETURNS boolean LANGUAGE plpgsql
    SECURITY DEFINER SET search_path=pg_catalog AS $$
    DECLARE s app.discovery_settings; r app.discovery_runs;
    BEGIN
      SELECT d.* INTO s FROM app.discovery_settings d JOIN app.discovery_runs x ON x.search_id=d.id
        WHERE x.lease=t AND x.scheduled=d.due AND d.expires>now() FOR UPDATE OF d;
      IF NOT FOUND THEN RETURN false; END IF;
      UPDATE app.discovery_runs SET state=CASE WHEN n BETWEEN 0 AND 50 THEN 'done'
        WHEN n=-1 THEN 'cancelled' WHEN tries>=3 THEN 'failed' ELSE 'retry' END,
        hits=CASE WHEN n BETWEEN 0 AND 50 THEN n END,lease=NULL,until_at=now()+interval '1 minute'
        WHERE lease=t AND until_at>clock_timestamp() RETURNING * INTO r;
      IF NOT FOUND THEN RETURN false; END IF;
      IF r.state<>'retry' THEN
        UPDATE app.discovery_settings SET due=now()+make_interval(hours=>s.hours) WHERE id=s.id;
      END IF;
      RETURN true;
    END $$;
    REVOKE ALL ON FUNCTION app.discovery_claim(),app.discovery_finish(uuid,integer) FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION app.discovery_claim(),app.discovery_finish(uuid,integer) TO hunter_schedule;
    """)


def downgrade():
    raise RuntimeError("Restore a verified backup")
