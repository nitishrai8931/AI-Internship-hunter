"""Separate credential verification, account revocation and authenticated identity."""

from alembic import op

revision = "0005_auth_hardening"
down_revision = "0004_sessions"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("DROP FUNCTION app.login_salt(text)")
    op.execute("DROP FUNCTION app.issue_session(text,bytea,bytea,integer,integer,uuid)")
    op.execute("GRANT USAGE ON SCHEMA app TO hunter_auth")
    subject = "nullif(current_setting('hunter.subject',true),'')::uuid"
    email = "email_normalized=current_setting('hunter.login_email',true)"
    target = "user_id=nullif(current_setting('hunter.restrict_id',true),'')::uuid"
    match = "token_digest=decode(current_setting('hunter.session_key',true),'hex')"
    op.execute(f"""
        ALTER POLICY auth_lookup ON app.users USING ({email} OR id={subject});
        ALTER POLICY login_time ON app.users USING ({email}) WITH CHECK ({email});
        ALTER POLICY session_create ON app.auth_sessions WITH CHECK (user_id={subject});
        ALTER POLICY session_lookup ON app.auth_sessions USING ({match} OR {target});
        ALTER POLICY session_change ON app.auth_sessions USING ({match} OR {target})
            WITH CHECK (({match} AND user_id={subject}) OR ({target} AND revoked_at IS NOT NULL));
        ALTER POLICY session_audit ON audit.security_events WITH CHECK (
            (user_id={subject} AND event_type IN ('login','logout','session_revoked'))
            OR ({target} AND event_type='session_revoked'));
    """)
    op.execute("""
        CREATE FUNCTION app.login_credential(address text)
        RETURNS TABLE(subject uuid, verifier text, active boolean, row_version text)
        LANGUAGE plpgsql SECURITY DEFINER STRICT
        SET search_path = pg_catalog, pg_temp SET row_security = on
        AS $fn$
        BEGIN
            PERFORM set_config('hunter.login_email',address,true);
            RETURN QUERY SELECT id,password_hash,status='active',xmin::text
            FROM app.users WHERE email_normalized=address;
            PERFORM set_config('hunter.login_email','',true);
        END $fn$
    """)
    op.execute("""
        CREATE FUNCTION app.issue_session(address text, candidate uuid, expected_version text,
            replacement text, new_key bytea, idle_seconds integer, lifetime integer,
            req uuid, previous_key bytea)
        RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp SET row_security = on
        AS $fn$
        BEGIN
            IF idle_seconds IS NULL OR lifetime IS NULL OR new_key IS NULL OR req IS NULL
               OR idle_seconds NOT BETWEEN 1 AND lifetime OR lifetime > 2592000
               OR octet_length(new_key) <> 32 THEN
                RAISE EXCEPTION 'Invalid session policy';
            END IF;
            PERFORM set_config('hunter.login_email',address,true);
            -- Compare the row version under lock after Argon2, including status transitions.
            UPDATE app.users SET last_login_at=now(), password_hash=coalesce(replacement,password_hash)
            WHERE id=candidate AND email_normalized=address AND status='active'
              AND xmin::text=expected_version;
            IF NOT FOUND THEN
                PERFORM set_config('hunter.login_email','',true);
                RETURN false;
            END IF;
            PERFORM set_config('hunter.login_email','',true);
            PERFORM set_config('hunter.subject',candidate::text,true);
            INSERT INTO app.auth_sessions(user_id,token_digest,idle_expires_at,expires_at)
            VALUES(candidate,new_key,now()+make_interval(secs=>idle_seconds),
                   now()+make_interval(secs=>lifetime));
            INSERT INTO audit.security_events(user_id,event_type,outcome,request_id)
            VALUES(candidate,'login','success',req);
            PERFORM set_config('hunter.subject','',true);
            IF previous_key IS NOT NULL THEN
                PERFORM app.use_session(previous_key,'rotate',idle_seconds,req);
            END IF;
            RETURN true;
        END $fn$
    """)
    for signature in (
        "app.login_credential(text)",
        "app.issue_session(text,uuid,text,text,bytea,integer,integer,uuid,bytea)",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO hunter_auth")
    op.execute("""
        CREATE OR REPLACE FUNCTION app.use_session(session_key bytea, operation text,
                                        idle_seconds integer, req uuid)
        RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp SET row_security = on
        AS $fn$
        DECLARE
            s app.auth_sessions%ROWTYPE;
            reason text;
            checked_at timestamptz;
        BEGIN
            PERFORM set_config('hunter.user_id','',true);
            IF session_key IS NULL OR operation IS NULL OR idle_seconds IS NULL
               OR req IS NULL THEN RETURN NULL; END IF;
            IF operation NOT IN ('validate','logout','rotate')
               OR idle_seconds NOT BETWEEN 1 AND 2592000 THEN
                RAISE EXCEPTION 'Invalid session operation';
            END IF;
            PERFORM set_config('hunter.session_key',encode(session_key,'hex'),true);
            SELECT * INTO s FROM app.auth_sessions
            WHERE token_digest=session_key AND revoked_at IS NULL FOR UPDATE;
            IF NOT FOUND THEN
                PERFORM set_config('hunter.session_key','',true);
                RETURN NULL;
            END IF;
            PERFORM set_config('hunter.subject',s.user_id::text,true);
            checked_at := clock_timestamp();
            IF s.expires_at <= checked_at OR s.idle_expires_at <= checked_at THEN
                reason := 'expired';
            ELSIF NOT EXISTS (SELECT FROM app.users WHERE id=s.user_id
                               AND status='active' AND password_changed_at <= s.created_at) THEN
                reason := 'restricted';
            ELSIF operation <> 'validate' THEN
                reason := operation;
            END IF;
            IF reason IS NOT NULL THEN
                UPDATE app.auth_sessions SET revoked_at=checked_at,revocation_reason=reason
                WHERE id=s.id;
                INSERT INTO audit.security_events(user_id,event_type,outcome,request_id,metadata)
                VALUES(s.user_id,'session_revoked','success',req,
                       jsonb_build_object('reason_code',reason));
                PERFORM set_config('hunter.session_key','',true);
                IF reason='logout' THEN
                    INSERT INTO audit.security_events(user_id,event_type,outcome,request_id)
                    VALUES(s.user_id,'logout','success',req);
                END IF;
                PERFORM set_config('hunter.subject','',true);
                RETURN CASE WHEN reason='logout' THEN s.user_id END;
            END IF;
            UPDATE app.auth_sessions SET last_seen_at=checked_at,
                idle_expires_at=least(expires_at,checked_at+make_interval(secs=>idle_seconds))
            WHERE id=s.id;
            IF NOT FOUND THEN RAISE EXCEPTION 'Session update rejected'; END IF;
            PERFORM set_config('hunter.session_key','',true);
            PERFORM set_config('hunter.subject','',true);
            PERFORM set_config('hunter.user_id',s.user_id::text,true);
            RETURN s.user_id;
        END $fn$
    """)
    op.execute("""
        CREATE FUNCTION app.revoke_restricted() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp SET row_security = on
        AS $fn$
        BEGIN
            PERFORM set_config('hunter.restrict_id',NEW.id::text,true);
            WITH revoked AS (
                UPDATE app.auth_sessions SET revoked_at=clock_timestamp(),
                    revocation_reason='restricted'
                WHERE user_id=NEW.id AND revoked_at IS NULL RETURNING user_id
            )
            INSERT INTO audit.security_events(user_id,event_type,outcome,request_id,metadata)
            SELECT user_id,'session_revoked','success',gen_random_uuid(),
                   jsonb_build_object('reason_code','restricted') FROM revoked;
            PERFORM set_config('hunter.restrict_id','',true);
            RETURN NEW;
        END $fn$;
        REVOKE ALL ON FUNCTION app.revoke_restricted() FROM PUBLIC;
        CREATE TRIGGER revoke_restricted AFTER UPDATE OF status ON app.users
        FOR EACH ROW WHEN (NEW.status IN ('suspended','disabled'))
        EXECUTE FUNCTION app.revoke_restricted();
        CREATE POLICY restricted_backfill ON app.users TO hunter_owner
            USING (status IN ('suspended','disabled'));
        UPDATE app.users SET status=status WHERE status IN ('suspended','disabled');
        DROP POLICY restricted_backfill ON app.users;
    """)


def downgrade():
    raise RuntimeError("Forward-only security migration. Restore a verified pre-upgrade backup.")
