"""Run with INTEGRATION=1 against the restricted application connection."""
import os

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from services.api.config import RuntimeSettings
from services.api.main import engine


def test_runtime_identity_is_fixed(monkeypatch):
    monkeypatch.setenv("POSTGRES_USER", "hunter_migrator")
    monkeypatch.setenv("POSTGRES_DB", "hunter")
    monkeypatch.setenv("POSTGRES_PASSWORD", "test-only")
    with pytest.raises(ValueError):
        RuntimeSettings()


@pytest.mark.skipif(os.getenv("INTEGRATION") != "1", reason="requires live services")
def test_runtime_boundaries():
    with engine().connect() as conn:
        assert conn.execute(text("""
            SELECT current_user, rolsuper, rolcreatedb, rolcreaterole, rolbypassrls,
                   rolreplication, pg_has_role(current_user, 'hunter_owner', 'MEMBER'),
                   pg_has_role(current_user, 'hunter_migrator', 'MEMBER'),
                   has_database_privilege(current_database(), 'CREATE'),
                   has_database_privilege(current_database(), 'TEMP'),
                   has_schema_privilege('app', 'USAGE'),
                   has_schema_privilege('migrations', 'USAGE')
            FROM pg_roles WHERE rolname=current_user
        """)).one() == ("hunter_app", *([False] * 9), True, False)
        for stmt in (
            "CREATE TABLE app.runtime_probe (id integer)",
            "CREATE TABLE public.runtime_probe (id integer)",
            "SET ROLE hunter_owner",
            "SET ROLE hunter_migrator",
            "CREATE ROLE runtime_permission_probe",
        ):
            with pytest.raises(ProgrammingError) as error, conn.begin_nested():
                conn.execute(text(stmt))
            assert error.value.orig.sqlstate == "42501"
        conn.rollback()


@pytest.mark.skipif(os.getenv("INTEGRATION") != "1", reason="requires live services")
def test_login_role_isolation():
    from services.api.database import auth_engine

    for pool, login in ((engine(), False), (auth_engine(), True)):
        with pool.begin() as conn:
            assert conn.execute(text("""
                SELECT current_user, rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb,
                    has_column_privilege('app.users','password_hash','SELECT'),
                    has_column_privilege('app.auth_sessions','token_digest','SELECT'),
                    has_function_privilege('app.login_credential(text)','EXECUTE'),
                    has_function_privilege(
                        'app.issue_session(text,uuid,text,text,bytea,integer,integer,uuid,bytea)',
                        'EXECUTE'),
                    has_function_privilege('app.use_session(bytea,text,integer,uuid)','EXECUTE'),
                    to_regprocedure('app.login_salt(text)') IS NULL
                FROM pg_roles WHERE rolname=current_user
            """)).one() == (
                "hunter_auth" if login else "hunter_app",
                False, False, False, login, login, not login, True,
            )
            if login:
                assert not conn.scalar(text("SELECT has_any_column_privilege('app.users','UPDATE')"))
                assert not conn.scalar(text("""
                    SELECT count(*) FROM app.login_credential('missing@example.invalid')
                """))
            else:
                assert not conn.scalar(text("SELECT pg_has_role('hunter_auth','MEMBER')"))
                assert conn.scalar(text("""
                    SELECT app.use_session(sha256(uuid_send(gen_random_uuid())),
                                           'validate',60,gen_random_uuid())
                """)) is None
            assert not conn.scalar(text("SELECT current_setting('hunter.user_id',true)"))
