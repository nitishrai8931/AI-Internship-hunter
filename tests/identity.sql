-- Run as local peer administrator with ON_ERROR_STOP=1. No fixtures persist.
BEGIN;
INSERT INTO app.users (id, email, password_hash)
VALUES ('00000000-0000-4000-8000-000000000001', 'First@example.invalid', 'disabled'),
       ('00000000-0000-4000-8000-000000000002', 'second@example.invalid', 'disabled');
INSERT INTO app.user_profiles (user_id, full_name)
SELECT id, 'Fixture' FROM app.users WHERE id IN ('00000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000002');
INSERT INTO app.auth_sessions (user_id, token_digest, idle_expires_at, expires_at)
SELECT user_id, sha256(uuid_send(user_id)), now()+interval '1 hour', now()+interval '1 day'
FROM app.user_profiles WHERE user_id IN ('00000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000002');

DO $$
DECLARE
    missing uuid := gen_random_uuid();
BEGIN
    BEGIN
        INSERT INTO app.users (email, password_hash) VALUES ('first@example.invalid', 'disabled');
        RAISE EXCEPTION 'Case variant accepted';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    BEGIN
        INSERT INTO app.user_profiles (user_id, full_name) VALUES (missing, 'Orphan');
        RAISE EXCEPTION 'Orphan profile accepted';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
    BEGIN
        INSERT INTO app.auth_sessions (user_id, token_digest, idle_expires_at, expires_at)
        VALUES (missing, sha256(uuid_send(missing)), now()+interval '1 hour', now()+interval '1 day');
        RAISE EXCEPTION 'Orphan session accepted';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
    BEGIN
        INSERT INTO audit.security_events (user_id, event_type, outcome, request_id)
        VALUES (missing, 'test', 'success', gen_random_uuid());
        RAISE EXCEPTION 'Orphan audit event accepted';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
    BEGIN
        UPDATE app.auth_sessions SET idle_expires_at = expires_at + interval '1 minute' WHERE user_id IN ('00000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000002');
        RAISE EXCEPTION 'Invalid session accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
END $$;

SET LOCAL SESSION AUTHORIZATION hunter_app;
DO $$
DECLARE
    a uuid := '00000000-0000-4000-8000-000000000001';
    b uuid := '00000000-0000-4000-8000-000000000002';
BEGIN
    IF EXISTS (SELECT id FROM app.users) OR EXISTS (SELECT FROM app.user_profiles)
       OR EXISTS (SELECT id FROM app.auth_sessions) THEN
        RAISE EXCEPTION 'Missing context exposed data';
    END IF;
    PERFORM set_config('hunter.user_id', a::text, true);
    IF (SELECT count(id) FROM app.users) <> 1 OR (SELECT id FROM app.users) <> a
       OR (SELECT count(user_id) FROM app.auth_sessions) <> 1
       OR (SELECT user_id FROM app.auth_sessions) <> a
       OR (SELECT count(*) FROM app.user_profiles WHERE user_id IN ('00000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000002')) <> 1 THEN
        RAISE EXCEPTION 'Isolation failed';
    END IF;
    UPDATE app.user_profiles SET headline='mine' WHERE user_id=a;
    IF NOT FOUND THEN RAISE EXCEPTION 'Owner update failed'; END IF;
    UPDATE app.user_profiles SET headline='intrusion' WHERE user_id=b;
    IF FOUND THEN RAISE EXCEPTION 'Foreign update succeeded'; END IF;
    BEGIN
        UPDATE app.users SET role='admin' WHERE id=a;
        RAISE EXCEPTION 'Role escalation succeeded';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
    BEGIN
        PERFORM password_hash FROM app.users;
        RAISE EXCEPTION 'Password hash readable';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
    BEGIN
        PERFORM token_digest FROM app.auth_sessions;
        RAISE EXCEPTION 'Session digest readable';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
    BEGIN
        INSERT INTO audit.security_events (user_id,event_type,outcome,request_id)
        VALUES (b,'test','denied',gen_random_uuid());
        RAISE EXCEPTION 'Foreign event accepted';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
    INSERT INTO audit.security_events (user_id,event_type,outcome,request_id)
    VALUES (a,'test','success','00000000-0000-4000-8000-000000000003');
    BEGIN
        PERFORM id FROM audit.security_events;
        RAISE EXCEPTION 'Audit readable';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
    PERFORM set_config('hunter.user_id', b::text, true);
    IF (SELECT count(*) FROM app.user_profiles WHERE user_id=b AND headline IS NULL) <> 1
       OR EXISTS (SELECT id FROM app.users WHERE id=a) THEN
        RAISE EXCEPTION 'Second user isolation failed';
    END IF;
END $$;
RESET SESSION AUTHORIZATION;
DELETE FROM app.users WHERE id='00000000-0000-4000-8000-000000000001';
DO $$
BEGIN
    IF (SELECT count(*) FROM app.auth_sessions WHERE user_id IN ('00000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000002')) <> 1
       OR (SELECT count(*) FROM app.user_profiles WHERE user_id IN ('00000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000002')) <> 1
       OR NOT EXISTS (SELECT FROM audit.security_events WHERE user_id IS NULL AND request_id='00000000-0000-4000-8000-000000000003') THEN
        RAISE EXCEPTION 'Deletion behavior failed';
    END IF;
END $$;
ROLLBACK;
DO $$
BEGIN
    IF NULLIF(current_setting('hunter.user_id',true),'') IS NOT NULL THEN
        RAISE EXCEPTION 'Actor leaked after transaction';
    END IF;
END $$;
