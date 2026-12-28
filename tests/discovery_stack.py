"""Rollback-only offline discovery contract on the isolated CI database."""

from datetime import UTC, datetime
from unittest.mock import patch

from sqlalchemy import create_engine, func, select, text

from services.api.config import MigrationSettings
from services.api.discovery import Config, Synthetic, Unavailable
from services.api.discovery_models import ingest, jobs

settings = MigrationSettings()
assert settings.postgres_db == "hunter_registration_test"
with create_engine(settings.url(), hide_parameters=True).connect() as conn:
    conn.exec_driver_sql("SET LOCAL ROLE hunter_owner")
    adapter = Synthetic(Config(source="synthetic"))
    now = datetime.now(UTC)
    with patch.object(adapter, "fetch", side_effect=Unavailable):
        try:
            ingest(conn, adapter, now)
        except Unavailable:
            pass
        else:
            raise AssertionError("outage ignored")
    assert conn.scalar(select(func.count()).select_from(jobs)) == 0
    ingest(conn, adapter, now)
    ingest(conn, adapter, now)
    assert conn.scalar(select(func.count()).select_from(jobs)) == 6
    payload = "Test'); DROP TABLE app.job_sources; --"
    conn.execute(jobs.update().values(payload={"description": payload}))
    assert conn.scalar(select(jobs.c.payload))["description"] == payload
    for name in ("job_sources", "job_listings"):
        assert conn.scalar(
            text(
                "SELECT has_table_privilege('hunter_app',:t,'SELECT') AND "
                "NOT has_table_privilege('hunter_app',:t,'INSERT,UPDATE,DELETE,TRUNCATE')"
            ),
            {"t": "app." + name},
        )
    assert conn.scalar(
        text(
            "SELECT relforcerowsecurity FROM pg_class WHERE oid='app.resumes'::regclass"
        )
    )
    conn.rollback()
print("Discovery upsert, outage, bound text, runtime grants and resume RLS passed")
