"""Run one bounded tick under a dedicated NOLOGIN role via an authorized supervisor."""

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

from .discovery import FIXTURE
from .discovery_models import sources
from .discovery_search import Filters, search


def tick(engine):
    with engine.begin() as conn:
        conn.exec_driver_sql("SET LOCAL ROLE hunter_schedule")
        job = conn.execute(text("SELECT * FROM app.discovery_claim()")).first()
    if job is None:
        return False
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql("SET LOCAL ROLE hunter_schedule")
            policy = conn.scalar(
                select(sources.c.policy).where(sources.c.name == "synthetic")
            )
            hits = -1
            if policy == FIXTURE.model_dump(mode="json") and FIXTURE.approved:
                hits = len(
                    search(conn, Filters.model_validate(job.filters), fixtures=True)
                )
    except (ValueError, SQLAlchemyError):
        hits = None
    with engine.begin() as conn:
        conn.exec_driver_sql("SET LOCAL ROLE hunter_schedule")
        return conn.scalar(
            text("SELECT app.discovery_finish(:t,:n)"), {"t": job.token, "n": hits}
        )


def metrics(conn):
    return dict(
        conn.execute(
            text("""
      SELECT count(*) FILTER(WHERE state='running') AS running,
      count(*) FILTER(WHERE state='failed') AS failed,
      sum(tries-1) AS retries,max(extract(epoch FROM now()-until_at)+60)
      FILTER(WHERE state='running') AS oldest_lease_seconds,
      count(*) FILTER(WHERE state='done') AS completed FROM app.discovery_runs
    """)
        )
        .mappings()
        .one()
    )


def serve(engine, stop, interval=30):
    """Supervisor supplies a login limited to SET ROLE hunter_schedule."""
    if type(interval) is not int or not 5 <= interval <= 3600:
        raise ValueError("invalid poll interval")
    while not stop.is_set():
        try:
            tick(engine)
        except SQLAlchemyError:
            # A failed transaction leaves its durable lease recoverable.
            stop.wait(60)
        else:
            stop.wait(interval)
