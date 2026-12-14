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
