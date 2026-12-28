"""Disposable catalog performance and worker output smoke test."""

import os
import sys
from time import perf_counter

from sqlalchemy import URL, create_engine, event, text

from services.api.discovery_pipeline import run_batch
from services.api.discovery_search import Filters, search
from services.api.discovery_transport import Response

assert os.environ["POSTGRES_DB"] == "hunter_registration_test"
db = create_engine(
    URL.create(
        "postgresql+psycopg",
        username="hunter_local",
        host="postgres",
        password=os.environ["POSTGRES_PASSWORD"],
        database=os.environ["POSTGRES_DB"],
    ),
    hide_parameters=True,
)


@event.listens_for(db, "begin")
def restrict(conn):
    conn.exec_driver_sql("SET LOCAL ROLE hunter_ingest")


assert run_batch(db, [Response(body=sys.stdin.buffer.read(65537))]) == "success"
with db.connect() as conn:
    assert (
        conn.scalar(
            text(
                "SELECT count(*) FROM app.job_listings WHERE external_id='gh-fixture-42' AND status='unknown'"
            )
        )
        == 1
    )
    conn.execute(
        text("""
        INSERT INTO app.job_listings(id,source,external_id,status,verified,payload)
        SELECT gen_random_uuid(),'synthetic','perf-'||i,'active',now(),
          jsonb_build_object('synthetic',true,'title','Test Intern','kind','internship','expires',now()+interval '1 day')
        FROM generate_series(1,1000) i
    """)
    )
    start = perf_counter()
    rows = search(conn, Filters(title="Test Intern", size=50), fixtures=True)
    elapsed = perf_counter() - start
    assert len(rows) == 50 and rows == search(
        conn, Filters(title="Test Intern", size=50), fixtures=True
    )
    assert not search(conn, Filters())
    print(
        f"Worker ingestion passed. First page over 1000 added fixtures in {elapsed:.3f}s"
    )
    conn.rollback()
