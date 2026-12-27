"""Scope authentication operations without granting direct hash or token access."""

from alembic import op

revision = "0004_sessions"
down_revision = "0003_registration"
branch_labels = None
depends_on = None

FUNCTIONS = (
    "app.login_salt(text)",
    "app.issue_session(text,bytea,bytea,integer,integer,uuid)",
    "app.use_session(bytea,text,integer,uuid)",
)


def upgrade():
    actor = "nullif(current_setting('hunter.user_id', true), '')::uuid"
    op.execute(f"""
        CREATE POLICY auth_lookup ON app.users FOR SELECT TO hunter_owner
        USING (email_normalized = current_setting('hunter.login_email',true) OR id = {actor})
    """)
    op.execute(f"""
        CREATE POLICY login_time ON app.users FOR UPDATE TO hunter_owner
        USING (id = {actor}) WITH CHECK (id = {actor})
    """)
    op.execute(f"""
        CREATE POLICY session_create ON app.auth_sessions FOR INSERT TO hunter_owner
        WITH CHECK (user_id = {actor})
    """)
    match = "token_digest = decode(current_setting('hunter.session_key',true),'hex')"
    op.execute(f"""
        CREATE POLICY session_lookup ON app.auth_sessions FOR SELECT TO hunter_owner
        USING ({match})
    """)
    op.execute(f"""
        CREATE POLICY session_change ON app.auth_sessions FOR UPDATE TO hunter_owner
        USING ({match}) WITH CHECK ({match} AND user_id = {actor})
    """)
    op.execute(f"""
        CREATE POLICY session_audit ON audit.security_events FOR INSERT TO hunter_owner
        WITH CHECK (user_id = {actor} AND event_type IN ('login','logout','session_revoked'))
    """)
    op.execute("""
        CREATE FUNCTION app.login_salt(address text) RETURNS text
        LANGUAGE plpgsql SECURITY DEFINER STRICT
        SET search_path = pg_catalog, pg_temp SET row_security = on AS $fn$
        DECLARE salt text;
        BEGIN
            PERFORM set_config('hunter.login_email',address,true);
            SELECT split_part(password_hash,'$',4) || '/' || split_part(password_hash,'$',5)
            INTO salt
            FROM app.users WHERE email_normalized=address;
            PERFORM set_config('hunter.login_email','',true);
            RETURN salt;
        END $fn$
    """)
    op.execute("""
        CREATE FUNCTION app.issue_session(address text, proof bytea, new_key bytea,
                                          idle_seconds integer, lifetime integer, req uuid)
        RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER STRICT
        SET search_path = pg_catalog, pg_temp SET row_security = on AS $fn$
        DECLARE actor uuid;
        BEGIN
            IF idle_seconds NOT BETWEEN 1 AND lifetime OR lifetime > 2592000
               OR octet_length(new_key) <> 32 THEN
                RAISE EXCEPTION 'Invalid session policy';
            END IF;
            PERFORM set_config('hunter.login_email',address,true);
            SELECT id INTO actor FROM app.users
            WHERE email_normalized=address AND status='active'
              AND sha256(convert_to(password_hash,'UTF8') || new_key) = proof;
            PERFORM set_config('hunter.login_email','',true);
            IF actor IS NULL THEN RETURN false; END IF;
            PERFORM set_config('hunter.user_id',actor::text,true);
            -- Recheck the current credential under the account row lock.
            UPDATE app.users SET last_login_at=now()
            WHERE id=actor AND status='active'
              AND sha256(convert_to(password_hash,'UTF8') || new_key) = proof;
            IF NOT FOUND THEN RETURN false; END IF;
            INSERT INTO app.auth_sessions(user_id,token_digest,idle_expires_at,expires_at)
            VALUES(actor,new_key,now()+make_interval(secs=>idle_seconds),
                   now()+make_interval(secs=>lifetime));
            INSERT INTO audit.security_events(user_id,event_type,outcome,request_id)
            VALUES(actor,'login','success',req);
            RETURN true;
        END $fn$
    """)
    op.execute("""
        CREATE FUNCTION app.use_session(session_key bytea, operation text,
                                        idle_seconds integer, req uuid)
        RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER STRICT
        SET search_path = pg_catalog, pg_temp SET row_security = on AS $fn$
        DECLARE
            s app.auth_sessions%ROWTYPE;
            reason text;
            checked_at timestamptz;
        BEGIN
            IF operation NOT IN ('validate','logout','rotate')
               OR idle_seconds NOT BETWEEN 1 AND 2592000 THEN
                RAISE EXCEPTION 'Invalid session operation';
            END IF;
            PERFORM set_config('hunter.session_key',encode(session_key,'hex'),true);
            SELECT * INTO s FROM app.auth_sessions
            WHERE token_digest=session_key AND revoked_at IS NULL FOR UPDATE;
            IF NOT FOUND THEN RETURN NULL; END IF;
            PERFORM set_config('hunter.user_id',s.user_id::text,true);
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
                IF reason='logout' THEN
                    INSERT INTO audit.security_events(user_id,event_type,outcome,request_id)
                    VALUES(s.user_id,'logout','success',req);
                    RETURN s.user_id;
                END IF;
                RETURN NULL;
            END IF;
            UPDATE app.auth_sessions SET last_seen_at=checked_at,
                idle_expires_at=least(expires_at,checked_at+make_interval(secs=>idle_seconds))
            WHERE id=s.id;
            RETURN s.user_id;
        END $fn$
    """)
    for signature in FUNCTIONS:
        op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO hunter_app")


def downgrade():
    for signature in reversed(FUNCTIONS):
        op.execute(f"DROP FUNCTION {signature}")
    for name, table in (
        ("session_audit", "audit.security_events"),
        ("session_change", "app.auth_sessions"),
        ("session_lookup", "app.auth_sessions"),
        ("session_create", "app.auth_sessions"),
        ("login_time", "app.users"),
        ("auth_lookup", "app.users"),
    ):
        op.execute(f"DROP POLICY {name} ON {table}")
