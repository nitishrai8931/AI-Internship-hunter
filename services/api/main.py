import os
from functools import lru_cache

from fastapi import FastAPI, Response
from redis import Redis, RedisError
from sqlalchemy import URL, create_engine, text
from sqlalchemy.exc import SQLAlchemyError

app = FastAPI(title="AI Internship Hunter", version="0.1.0")


@lru_cache
def engine():
    url = URL.create(
        "postgresql+psycopg",
        username=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        database=os.environ["POSTGRES_DB"],
    )
    return create_engine(
        url, pool_pre_ping=True, pool_timeout=2,
        connect_args={"connect_timeout": 3, "options": "-c statement_timeout=3000"},
    )


@lru_cache
def cache():
    return Redis(
        host=os.getenv("REDIS_HOST", "localhost"),
        port=int(os.getenv("REDIS_PORT", "6379")),
        password=os.environ["REDIS_PASSWORD"],
        socket_timeout=2, socket_connect_timeout=2,
    )


def postgres_ready():
    with engine().connect() as conn:
        return conn.scalar(text("SELECT 1")) == 1


def redis_ready():
    return cache().ping()


@app.get("/live")
def live():
    return {"status": "ok"}


@app.get("/health")
def health(response: Response):
    checks = {}
    for name, probe in (("postgres", postgres_ready), ("redis", redis_ready)):
        try:
            checks[name] = "ok" if probe() else "down"
        except (SQLAlchemyError, RedisError, KeyError, ValueError, OSError):
            checks[name] = "down"
    ready = all(value == "ok" for value in checks.values())
    response.status_code = 200 if ready else 503
    response.headers["Cache-Control"] = "no-store"
    return {"status": "ok" if ready else "degraded", "checks": checks}
