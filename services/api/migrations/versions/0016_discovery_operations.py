"""Bounded offline maintenance and aggregate health."""

from alembic import op

revision = "0016_discovery_operations"
down_revision = "0015_personalized_discovery"


def upgrade():
    op.execute("""
    CREATE OR REPLACE FUNCTION app.discovery_claim() RETURNS TABLE(token uuid,filters jsonb)
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    DECLARE s app.discovery_settings; r app.discovery_runs; previous text;
    BEGIN


      SELECT * INTO s FROM app.discovery_settings d WHERE d.expires>now() AND d.due<=now() AND d.hours IS NOT NULL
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
    CREATE OR REPLACE FUNCTION app.discovery_finish(t uuid,n integer) RETURNS boolean LANGUAGE plpgsql
    SECURITY DEFINER SET search_path=pg_catalog AS $$
    DECLARE s app.discovery_settings; r app.discovery_runs;
    BEGIN
      SELECT d.* INTO s FROM app.discovery_settings d JOIN app.discovery_runs x ON x.search_id=d.id
        WHERE x.lease=t AND x.scheduled=d.due AND d.expires>now() FOR UPDATE OF d;
      IF NOT FOUND THEN RETURN false; END IF;
      PERFORM set_config('hunter.subject',s.user_id::text,true);
      IF NOT EXISTS(SELECT FROM app.users WHERE id=s.user_id AND status='active')
        OR NOT EXISTS(SELECT FROM app.job_sources WHERE name='synthetic' AND policy->>'approved'='true')
      THEN n:=-1; END IF;
      PERFORM set_config('hunter.subject','',true);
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
    CREATE FUNCTION app.discovery_maintain() RETURNS jsonb
    LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
    DECLARE a int; b int; c int; d int:=0; ok boolean; latest timestamptz;
    BEGIN
      DELETE FROM app.discovery_settings WHERE id IN
        (SELECT id FROM app.discovery_settings WHERE expires<=now() ORDER BY expires,id LIMIT 10 FOR UPDATE SKIP LOCKED);
      GET DIAGNOSTICS a=ROW_COUNT;
      DELETE FROM app.discovery_runs WHERE (search_id,scheduled) IN
        (SELECT search_id,scheduled FROM app.discovery_runs WHERE scheduled<now()-interval '30 days'
         AND state IN ('done','failed','cancelled') ORDER BY scheduled LIMIT 100 FOR UPDATE SKIP LOCKED);
      GET DIAGNOSTICS b=ROW_COUNT;
      SELECT observed,outcome='success' AND observed>now()-interval '24 hours'
        INTO latest,ok FROM app.job_attempts WHERE source='synthetic' ORDER BY observed DESC LIMIT 1;
      DELETE FROM app.job_attempts WHERE id IN
        (SELECT id FROM app.job_attempts WHERE source='synthetic' AND observed<now()-interval '30 days'
         AND coalesce(retry_at,now())<=now() ORDER BY observed LIMIT 100 FOR UPDATE SKIP LOCKED);
      GET DIAGNOSTICS c=ROW_COUNT;
      IF ok AND EXISTS(SELECT FROM app.job_sources WHERE name='synthetic' AND policy->>'approved'='true') THEN
        DELETE FROM app.job_listings WHERE id IN
          (SELECT id FROM app.job_listings WHERE source='synthetic' AND verified<now()-interval '30 days'
           AND (status='expired' OR (payload->>'expires')::timestamptz<now()-interval '30 days')
           ORDER BY verified LIMIT 100 FOR UPDATE SKIP LOCKED);
        GET DIAGNOSTICS d=ROW_COUNT;
      END IF;
      RETURN jsonb_build_object('settings_removed',a,'history_removed',b,'observations_removed',c,
        'expired_removed',d,'provider_recent',coalesce(ok,false),'delay_seconds',extract(epoch FROM now()-latest)::bigint,
        'requests',(SELECT coalesce(sum(requests),0) FROM app.job_attempts WHERE source='synthetic' AND observed>now()-interval '1 minute'),
        'backlog',(SELECT count(*) FROM app.discovery_settings WHERE due<=now() AND expires>now()),
        'expired_leases',(SELECT count(*) FROM app.discovery_runs WHERE state='running' AND until_at<=now()),
        'failed',(SELECT count(*) FROM app.discovery_runs WHERE state='failed' AND scheduled>now()-interval '1 hour'),
        'stale',(SELECT count(*) FROM app.job_listings WHERE source='synthetic' AND status='active'
          AND verified<=now()-interval '24 hours' AND (payload->>'expires')::timestamptz>now()));
    END $$;
    REVOKE ALL ON FUNCTION app.discovery_maintain() FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION app.discovery_maintain() TO hunter_schedule;
    """)


def downgrade():
    raise RuntimeError("Restore a verified backup")
