"""Only run in the disposable registration Compose project."""

import json
import os
from datetime import UTC, datetime, timedelta

from sqlalchemy import URL, create_engine, event, select, text

from services.api.discovery_models import jobs
from services.api.discovery_pipeline import operational_snapshot, run_batch
from services.api.discovery_search import Filters, availability, search
from services.api.discovery_transport import Response

db = os.environ["POSTGRES_DB"]
assert db == "hunter_registration_test"
engine = create_engine(
    URL.create(
        "postgresql+psycopg",
        username="hunter_local",
        host="postgres",
        password=os.environ["POSTGRES_PASSWORD"],
        database=db,
    ),
    hide_parameters=True,
)


@event.listens_for(engine, "begin")
def restrict(conn):
    conn.exec_driver_sql("SET LOCAL ROLE hunter_ingest")


now = datetime.now(UTC)
row = {
    "external_id": "a",
    "title": "Python Intern",
    "kind": "internship",
    "preferred": ["Git"],
    "published": now.isoformat(),
    "company": "Fixture",
    "required": ["SQL"],
    "expires": (now + timedelta(days=1)).isoformat(),
    "mode": "remote",
    "location": "Test City",
    "experience": "entry",
}


def page(*rows):
    return Response(body=json.dumps(rows).encode())


batch = page(
    row, dict(row, external_id="b"), dict(row, external_id="c", expires=now.isoformat())
)
assert run_batch(engine, [batch, batch]) == "success"
assert run_batch(engine, [batch]) == "success"
assert (
    run_batch(
        engine,
        [
            page(dict(row, external_id="x")),
            page(dict(row, external_id="x", title="Conflict")),
        ],
    )
    == "failed"
)
assert run_batch(engine, [batch]) == "deferred"
with engine.connect() as conn:
    metrics = operational_snapshot(conn)
    assert metrics["last_success"] and metrics["last_failure"] and metrics["retry_at"]
    assert conn.scalar(text("select current_user")) == "hunter_ingest"
    assert not conn.scalar(
        text("select has_table_privilege(current_user,'app.users','SELECT')")
    )
    assert len(conn.execute(select(jobs)).all()) == 3
    assert search(conn, Filters()) == []
    f = Filters(
        title="python",
        company="Fixture",
        preferred_skill="git",
        published_since=now.date(),
        skill="SQL",
        mode="remote",
        location="city",
        experience="entry",
        size=1,
    )
    first = search(conn, f, fixtures=True)
    assert len(first) == 1 and first != search(
        conn, f.model_copy(update={"page": 2}), fixtures=True
    )
    assert not search(conn, Filters(title="' OR 1=1 --"), fixtures=True)
    conn.execute(jobs.update().values(verified=now - timedelta(days=2)))
    assert set(conn.scalars(select(availability()).select_from(jobs))) == {
        "expired",
        "stale",
    }
    conn.rollback()
print("Restricted ingestion, conflict rollback, search, freshness and isolation passed")
