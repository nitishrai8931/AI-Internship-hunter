from fastapi import FastAPI, Response
from redis import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .application_api import router as application_router
from .database import cache, engine
from .discovery_private import router as private_router
from .discovery_search import router as discovery_router
from .extract_api import router as extract_router
from .match_api import router as match_router
from .profiles import router as profiles_router
from .registration import router
from .resumes import router as resumes_router
from .sessions import router as sessions_router
from .tailor_api import router as tailor_router
from .verification import router as verification_router

app = FastAPI(title="AI Internship Hunter", version="0.1.0")
app.include_router(router)
app.include_router(application_router)
app.include_router(profiles_router)
app.include_router(discovery_router)
app.include_router(private_router)
app.include_router(resumes_router)
app.include_router(extract_router)
app.include_router(match_router)
app.include_router(tailor_router)
app.include_router(sessions_router)
app.include_router(verification_router)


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
