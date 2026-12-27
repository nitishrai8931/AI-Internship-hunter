"""Restricted parse orchestrator. Document parsing occurs only in the sandbox."""
import json
import logging
import time
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from .config import DatabaseSettings
from .resume_exchange import Exchange
from .resume_storage import LocalStorage

log = logging.getLogger(__name__)
Ref = Annotated[int, Field(ge=1, le=100000)]


class ParseSettings(DatabaseSettings):
    postgres_user: Literal["hunter_parse"] = "hunter_parse"


class Block(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    ordinal: Annotated[int, Field(ge=1, le=2000)]
    kind: Literal["text", "paragraph", "table_cell"]
    text: Annotated[str, Field(min_length=1, max_length=12000)]
    page: Annotated[int, Field(ge=1, le=100)] | None = None
    paragraph: Ref | None = None
    table: Ref | None = None
    row: Ref | None = None
    cell: Ref | None = None

    @model_validator(mode="after")
    def references(self):
        if "\x00" in self.text:
            raise ValueError("Invalid text")
        if self.kind == "text" and (self.page is None or self.paragraph is not None):
            raise ValueError("Invalid page reference")
        if self.kind != "text" and (self.paragraph is None or self.page is not None):
            raise ValueError("Invalid paragraph reference")
        table_refs = (self.table, self.row, self.cell)
        if (self.kind == "table_cell" and any(x is None for x in table_refs)
                or self.kind != "table_cell" and any(x is not None for x in table_refs)):
            raise ValueError("Invalid table reference")
        return self

    def record(self):
        return {"ordinal": self.ordinal, "kind": self.kind, "text": self.text,
                "page": self.page, "paragraph": self.paragraph, "table_no": self.table,
                "row_no": self.row, "cell_no": self.cell}


class Result(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    status: Literal["completed", "partial", "unsupported", "retry"]
    blocks: Annotated[list[Block], Field(max_length=2000)]

    @model_validator(mode="after")
    def bounded(self):
        if sum(len(b.text) for b in self.blocks) > 200000:
            raise ValueError("Text limit")
        if [b.ordinal for b in self.blocks] != list(range(1, len(self.blocks) + 1)):
            raise ValueError("Invalid ordering")
        if self.status in ("unsupported", "retry") and self.blocks:
            raise ValueError("Unexpected content")
        if self.status == "completed" and not self.blocks:
            raise ValueError("Missing content")
        return self


def finish(conn, job, outcome, blocks=None, reason=None):
    return conn.scalar(text("SELECT app.finish_parse(:j,:l,:s,CAST(:b AS jsonb),:r)"),
                       {"j": job.job, "l": job.lease, "s": outcome,
                        "b": json.dumps(blocks or [], ensure_ascii=False), "r": reason})


def process_one(engine, storage, exchange):
    with engine.begin() as conn:
        job = conn.execute(text("SELECT * FROM app.claim_parse()")).first()
    if job is None:
        return False
    outcome, blocks, reason = "retry", [], "retry"
    submitted = False
    try:
        try:
            data = storage.read(job.object_key, bytes(job.digest))
        except ValueError:
            outcome, reason = "integrity", "integrity"
        else:
            exchange.submit(job.lease, job.media, bytes(job.digest), data)
            submitted = True
            result = Result.model_validate(exchange.wait(job.lease))
            outcome = result.status
            blocks = [b.record() for b in result.blocks]
            reason = "invalid" if outcome == "unsupported" else None
    except TimeoutError:
        reason = "timeout"
    except (OSError, ValueError, TypeError, RecursionError):
        outcome, blocks, reason = "retry", [], "retry"
    finally:
        if submitted:
            exchange.cleanup(job.lease)
    with engine.begin() as conn:
        finish(conn, job, outcome, blocks, reason)
    return True


def main():
    engine = create_engine(ParseSettings().url(), hide_parameters=True, pool_pre_ping=True,
                           connect_args={"connect_timeout": 3, "options": "-c statement_timeout=3000"})
    storage, exchange = LocalStorage(), Exchange()
    while True:
        try:
            worked = process_one(engine, storage, exchange)
        except (SQLAlchemyError, OSError, ValueError):
            log.warning("Resume parsing unavailable; lease recovery remains enabled")
            worked = False
        time.sleep(2 if worked else 5)


if __name__ == "__main__":
    main()
