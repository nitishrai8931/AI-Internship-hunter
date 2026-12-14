"""Allow a single atomic registration operation under forced RLS."""

from alembic import op

revision = "0003_registration"
down_revision = "0002_identity"
branch_labels = None
depends_on = None

_SIGNATURE = "app.register_candidate(text, text, text, uuid)"


def upgrade():
    actor = "NULLIF(current_setting('hunter.user_id', true), '')::uuid"
    op.execute(f"""
        CREATE POLICY register_user ON app.users FOR INSERT TO hunter_owner
        WITH CHECK (id = {actor} AND role = 'user' AND status = 'pending'
                    AND email_verified_at IS NULL)
    """)
    op.execute(f"""
        CREATE POLICY register_profile ON app.user_profiles FOR INSERT TO hunter_owner
        WITH CHECK (user_id = {actor})
    """)
    op.execute(f"""
        CREATE POLICY register_event ON audit.security_events FOR INSERT TO hunter_owner
        WITH CHECK (event_type = 'registration' AND user_id IS NOT DISTINCT FROM {actor})
    """)
    # The owner is NOLOGIN/NOBYPASSRLS. FORCE RLS applies to this function.
    # Restore the caller's prior context on return, including nested calls.
    op.execute("""
        CREATE FUNCTION app.register_candidate(
            candidate_email text, digest text, candidate_name text, request_key uuid
        ) RETURNS void LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp
        SET row_security = on
        AS $body$
        DECLARE
            candidate uuid := gen_random_uuid();
            previous_actor text := current_setting('hunter.user_id', true);
        BEGIN
            IF digest IS NULL OR left(digest, 10) <> '$argon2id$'
               OR length(digest) > 256 THEN
                RAISE EXCEPTION 'Invalid registration digest';
            END IF;
            PERFORM set_config('hunter.user_id', candidate::text, true);
            INSERT INTO app.users (id, email, password_hash)
                VALUES (candidate, candidate_email, digest)
                ON CONFLICT DO NOTHING;
            IF FOUND THEN
                INSERT INTO app.user_profiles (user_id, full_name)
                    VALUES (candidate, candidate_name);
                INSERT INTO audit.security_events (user_id, event_type, outcome, request_id)
                    VALUES (candidate, 'registration', 'success', request_key);
            ELSE
                PERFORM set_config('hunter.user_id', '', true);
                INSERT INTO audit.security_events (event_type, outcome, request_id, metadata)
                    VALUES ('registration', 'denied', request_key,
                            jsonb_build_object('reason_code', 'duplicate'));
            END IF;
            PERFORM set_config('hunter.user_id', coalesce(previous_actor, ''), true);
        EXCEPTION WHEN integrity_constraint_violation OR data_exception THEN
            -- Do not propagate the failed row or input details into database logs.
            RAISE EXCEPTION 'Registration integrity failure';
        END;
        $body$
    """)
    op.execute(f"REVOKE ALL ON FUNCTION {_SIGNATURE} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {_SIGNATURE} TO hunter_app")


def downgrade():
    op.execute(f"DROP FUNCTION {_SIGNATURE}")
    op.execute("DROP POLICY register_event ON audit.security_events")
    op.execute("DROP POLICY register_profile ON app.user_profiles")
    op.execute("DROP POLICY register_user ON app.users")
