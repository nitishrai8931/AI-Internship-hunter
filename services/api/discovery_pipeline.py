"""Serial offline batches. Failures commit only a sanitized attempt."""

from datetime import timedelta
from uuid import uuid4

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from .discovery import FIXTURE, Unavailable
from .discovery_models import attempts, jobs, sources
from .discovery_transport import Endpoint, Retry, decode


def run_batch(engine, pages, source="synthetic"):
    endpoint = Endpoint(url="https://fixtures.invalid/jobs")
    if (
        source != FIXTURE.name
        or not FIXTURE.approved
        or not 1 <= len(pages) <= endpoint.max_pages
    ):
        raise PermissionError("batch rejected")
    with engine.begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(42001)"))
        policy = conn.scalar(select(sources.c.policy).where(sources.c.name == source))
        if policy != FIXTURE.model_dump(mode="json"):
            raise PermissionError("policy mismatch")
        now = conn.scalar(select(func.clock_timestamp()))
        recent = attempts.c.observed > now - timedelta(minutes=1)
        own = attempts.c.source == source
        used = (
            conn.scalar(select(func.sum(attempts.c.requests)).where(own, recent)) or 0
        )
        last = conn.execute(
            select(attempts).where(own).order_by(attempts.c.observed.desc()).limit(3)
        ).all()
        if used + len(pages) > FIXTURE.per_minute or (
            last and last[0].retry_at and last[0].retry_at > now
        ):
            return "deferred"
        if (
            len(last) == 3
            and all(r.outcome != "success" for r in last)
            and last[0].observed > now - timedelta(hours=1)
        ):
            return "deferred"
        outcome = "success"
        retry = None
        try:
            with conn.begin_nested():
                seen = {}
                for page in pages:
                    for job in decode(page, now, endpoint):
                        if job.id in seen:
                            if seen[job.id] != job:
                                raise Unavailable("conflict")
                            continue
                        seen[job.id] = job
                        data = job.model_dump(
                            mode="json",
                            exclude={
                                "id",
                                "source",
                                "external_id",
                                "status",
                                "verified",
                            },
                        )
                        previous = conn.scalar(
                            select(jobs.c.payload).where(jobs.c.id == job.id)
                        )
                        if (
                            previous
                            and previous.get("company")
                            and previous["company"] != job.company
                        ):
                            raise Unavailable("identity changed")
                        values = {
                            "payload": data,
                            "status": job.status,
                            "verified": now,
                        }
                        stmt = insert(jobs).values(
                            id=job.id,
                            source=source,
                            external_id=job.external_id,
                            **values,
                        )
                        conn.execute(
                            stmt.on_conflict_do_update(
                                index_elements=["id"],
                                set_=values,
                                where=(jobs.c.source == source)
                                & (jobs.c.external_id == job.external_id)
                                & (jobs.c.verified < now),
                            )
                        )
        except Retry as exc:
            outcome = "limited"
            retry = exc.until
        except (Unavailable, IntegrityError):
            outcome = "failed"
            retry = now + timedelta(minutes=1)
        conn.execute(
            attempts.insert().values(
                id=uuid4(),
                source=source,
                observed=now,
                requests=len(pages),
                outcome=outcome,
                retry_at=retry,
            )
        )
        return outcome


def operational_snapshot(conn):
    """Aggregate-only observations for a restricted operator."""
    from .discovery_search import availability

    snapshot = dict(
        conn.execute(
            text("""
        SELECT max(observed) FILTER (WHERE outcome='success') AS last_success,
          max(observed) FILTER (WHERE outcome<>'success') AS last_failure,
          (array_agg(retry_at ORDER BY observed DESC))[1] AS retry_at,
          coalesce(sum(requests) FILTER (WHERE observed>now()-interval '1 minute'),0) AS requests
        FROM app.job_attempts WHERE source=:source
    """),
            {"source": FIXTURE.name},
        )
        .mappings()
        .one()
    )
    for state in ("stale", "expired"):
        snapshot[state] = conn.scalar(
            select(func.count())
            .select_from(jobs)
            .where(jobs.c.source == FIXTURE.name, availability() == state)
        )
    snapshot["quota_exhausted"] = snapshot["requests"] >= FIXTURE.per_minute
    snapshot["approved"] = conn.scalar(
        select(sources.c.policy).where(sources.c.name == FIXTURE.name)
    ) == FIXTURE.model_dump(mode="json")
    snapshot["delay_seconds"] = (
        conn.scalar(select(func.now())) - snapshot["last_success"]
        if snapshot["last_success"]
        else None
    )
    if snapshot["delay_seconds"] is not None:
        snapshot["delay_seconds"] = snapshot["delay_seconds"].total_seconds()
    snapshot["available"] = bool(
        snapshot["approved"]
        and snapshot["last_success"]
        and (
            not snapshot["last_failure"]
            or snapshot["last_success"] > snapshot["last_failure"]
        )
    )
    return snapshot
