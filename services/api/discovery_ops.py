"""Opt-in local supervisor. Only fixed event codes and aggregates are emitted."""

import json
import os
import signal
from threading import Event

from sqlalchemy import URL, create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from .discovery import FIXTURE
from .discovery_scheduler import tick


def engine():
    if os.environ.get("DISCOVERY_MODE") != "offline":
        raise RuntimeError("offline configuration required")
    return create_engine(
        URL.create(
            "postgresql+psycopg",
            username="hunter_scheduler",
            password=os.environ["POSTGRES_PASSWORD"],
            host="postgres",
            database=os.environ["POSTGRES_DB"],
        ),
        pool_pre_ping=True,
        pool_size=1,
        max_overflow=0,
        hide_parameters=True,
        connect_args={
            "connect_timeout": 4,
            "tcp_user_timeout": 8000,
            "options": "-c statement_timeout=5000 -c lock_timeout=1500",
        },
    )


def maintain(db):
    with db.begin() as conn:
        conn.exec_driver_sql("SET LOCAL ROLE hunter_schedule")
        return conn.scalar(text("SELECT app.discovery_maintain()"))


def alerts(stats):
    thresholds = {
        "backlog": 20,
        "failed": 1,
        "expired_leases": 1,
        "requests": FIXTURE.per_minute,
        "delay_seconds": 86400,
        "stale": 1,
    }
    return [k for k, v in thresholds.items() if (stats.get(k) or 0) >= v] + (
        [] if stats.get("provider_recent") else ["source_unconfirmed"]
    )


def emit(event, **fields):
    print(json.dumps({"event": event, **fields}), flush=True)


def supervise(db, stop, interval=30):
    failures = 0
    emit("worker_start_or_restart")
    while not stop.is_set():
        stage = "cleanup"
        try:
            stats = maintain(db)
            stage = "execution"
            worked = tick(db)
            emit("heartbeat", metrics=stats, alerts=alerts(stats), worked=worked)
            failures = 0
        except SQLAlchemyError:
            failures = min(3, failures + 1)
            emit("database_unavailable", stage=stage, repeated=failures >= 3)
        stop.wait(min(120, interval * 2**failures))
    emit("worker_stopped")


if __name__ == "__main__":
    shutdown = Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: shutdown.set())
    db = engine()
    try:
        supervise(db, shutdown)
    finally:
        db.dispose()
