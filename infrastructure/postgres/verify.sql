-- Run with psql -X -v ON_ERROR_STOP=1 as the local recovery admin.
-- All probe objects and grants are rolled back, including on disconnect.
BEGIN;
SET LOCAL ROLE hunter_owner;
CREATE TABLE app.phase21_permission_probe (id int);
INSERT INTO app.phase21_permission_probe VALUES (1);
ALTER TABLE app.phase21_permission_probe ENABLE ROW LEVEL SECURITY;
GRANT SELECT ON app.phase21_permission_probe TO hunter_app;
RESET ROLE;
SET LOCAL SESSION AUTHORIZATION hunter_app;
DO $$
BEGIN
    IF current_user <> 'hunter_app' OR EXISTS (SELECT FROM app.phase21_permission_probe) THEN
        RAISE EXCEPTION 'RLS isolation failed';
    END IF;
    BEGIN
        ALTER TABLE app.phase21_permission_probe ADD COLUMN unexpected int;
        RAISE EXCEPTION 'Runtime could alter table';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
    BEGIN
        DROP TABLE app.phase21_permission_probe;
        RAISE EXCEPTION 'Runtime could drop table';
    EXCEPTION WHEN insufficient_privilege THEN NULL;
    END;
END $$;
ROLLBACK;
