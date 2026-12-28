"""Rollback-only labeled catalog experiment on disposable PostgreSQL."""

import os
from time import perf_counter
from uuid import uuid4

from sqlalchemy import URL, create_engine, func, select, text

from services.api.discovery_models import jobs
from services.api.discovery_search import (
    Filters,
    Preferences,
    availability,
    rank,
    search,
)
from services.api.matching import Reference, VerifiedFact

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
facts = [
    VerifiedFact(
        category="technical_skills",
        value="Python",
        evidence=Reference(block_id=uuid4(), start=0, end=6),
    )
]
with db.connect() as conn:
    conn.exec_driver_sql("SET LOCAL ROLE hunter_ingest")
    for size in (1000, 5000, 10000):
        with conn.begin_nested() as tx:
            conn.execute(
                text("""
             INSERT INTO app.job_listings(id,source,external_id,status,verified,payload)
             SELECT gen_random_uuid(),'synthetic','quality-'||i,'active',now()-i*interval '1 second',
             jsonb_build_object('synthetic',true,'title','Quality Test Intern','kind','internship',
             'expires',now()+interval '1 day','required',jsonb_build_array(
             CASE WHEN i<=3 OR i>:size-7 THEN 'python' WHEN i=4 THEN 'unrecognized_xyz' ELSE 'sql' END))
             FROM generate_series(1,:size) i
            """),
                {"size": size},
            )
            f = Filters(title="Quality Test Intern").model_copy(update={"size": 200})
            for hints, expected in [((), 3), (("python",), 10)]:
                start = perf_counter()
                rows = search(conn, f, fixtures=True, skill_hints=hints)
                ms = (perf_counter() - start) * 1000
                assert len(rows) == 200
                results = rank(rows, facts, [], Preferences())
                total = (perf_counter() - start) * 1000
                assert results == rank(rows[::-1], facts, [], Preferences())
                truth = {
                    r["id"]
                    for r in rows
                    if int(r["external_id"].split("-")[1]) <= 3
                    or int(r["external_id"].split("-")[1]) > size - 7
                }
                tp = len(truth.intersection(r["id"] for r in results[:10]))
                assert tp == expected
                assert not any(
                    r["score"] == 100 for r in rank(rows, [], [], Preferences())
                )
                print(
                    size,
                    "skills" if hints else "recent",
                    "P10/R10",
                    tp / 10,
                    "FP/FN",
                    10 - tp,
                    "unknown",
                    sum(r["score"] is None for r in results),
                    "search/total ms",
                    round(ms, 1),
                    round(total, 1),
                )
            start = perf_counter()
            assert (
                conn.scalar(
                    select(func.count())
                    .select_from(jobs)
                    .where(availability() == "active")
                )
                >= size
            )
            print("Lifecycle scan ms", round(1000 * (perf_counter() - start), 1))
            tx.rollback()
