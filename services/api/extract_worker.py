"""Durable local extraction worker. No external providers or document logging."""
import json
import logging
import time
from typing import Literal

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from .config import DatabaseSettings
from .extraction import Source, extract

log = logging.getLogger(__name__)


class ExtractSettings(DatabaseSettings):
    postgres_user: Literal["hunter_extract"] = "hunter_extract"


def process_one(engine):
    with engine.begin() as conn:
        job = conn.execute(text("SELECT * FROM app.claim_extract()")).first()
    if job is None:
        return False
    outcome, payload = "retry", {}
    try:
        sources = [Source.model_validate_json(json.dumps(row)) for row in job.sources]
        draft = extract(sources)
        payload = draft.model_dump(mode="json")
        outcome = "completed"
    except (ValueError, TypeError, RecursionError):
        outcome, payload = "invalid", {}
    with engine.begin() as conn:
        conn.scalar(text("SELECT app.finish_extract(:job,:lease,:outcome,CAST(:payload AS jsonb))"),
                    {"job": job.job, "lease": job.lease, "outcome": outcome,
                     "payload": json.dumps(payload, ensure_ascii=False)})
    return True


def main():
    engine = create_engine(ExtractSettings().url(), hide_parameters=True, pool_pre_ping=True,
                           connect_args={"connect_timeout": 3, "options": "-c statement_timeout=5000"})
    while True:
        try:
            worked = process_one(engine)
        except (SQLAlchemyError, OSError, ValueError):
            log.warning("Extraction unavailable; durable lease recovery remains enabled")
            worked = False
        time.sleep(1 if worked else 5)


if __name__ == "__main__":
    main()
