import json
import subprocess
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from resume_samples import docx, pdf, text_docx, text_pdf

from services.api.parse_worker import Result
from services.api.resume_exchange import Exchange
from services.api.resume_parse import Blocks, parse
from services.api.resume_sandbox import process
from services.api.resume_validate import DOCX, PDF


def test_pdf_page_reference():
    result = Result.model_validate(parse(text_pdf(), PDF))
    assert result.status == "completed"
    assert result.blocks[0].page == 1 and "Synthetic resume text" in result.blocks[0].text


def test_docx_unicode_order_and_table_references():
    result = Result.model_validate(parse(text_docx(), DOCX))
    assert result.status == "completed"
    assert [b.paragraph for b in result.blocks] == [1, 2, 3]
    assert result.blocks[0].text == "Résumé नमस्ते"
    assert (result.blocks[1].table, result.blocks[1].row, result.blocks[1].cell) == (1, 1, 1)
    assert result.blocks[2].text == "Last paragraph"


@pytest.mark.parametrize(("data", "media"), [(pdf(encrypted=True), PDF), (b"invalid", PDF),
                                                (docx({"../bad.xml": b"<x/>"}), DOCX)])
def test_reject_invalid(data, media):
    with pytest.raises((ValueError, OSError)):
        parse(data, media)


def test_output_is_bounded():
    blocks = Blocks()
    blocks.add("x" * 250000, "text", page=1)
    result = Result.model_validate(blocks.result())
    assert result.status == "partial" and sum(len(b.text) for b in result.blocks) == 200000


def test_sandbox_hash_and_timeout(tmp_path, monkeypatch):
    import hashlib

    exchange = Exchange(tmp_path)
    lease = uuid4()
    data = text_pdf()
    exchange.submit(lease, PDF, hashlib.sha256(data).digest(), data)
    exchange.path(lease, "request").rename(exchange.path(lease, "working"))
    monkeypatch.setattr("services.api.resume_sandbox.subprocess.run",
                        MagicMock(side_effect=subprocess.TimeoutExpired("parser", 20)))
    assert process(exchange, lease)["status"] == "retry"
    exchange.cleanup(lease)
    exchange.submit(lease, PDF, b"x" * 32, data)
    exchange.path(lease, "request").rename(exchange.path(lease, "working"))
    assert process(exchange, lease)["status"] == "retry"


def test_reject_untrusted_result():
    with pytest.raises(ValueError):
        Result.model_validate_json(json.dumps({"status": "completed", "blocks": [
            {"ordinal": 1, "kind": "text", "text": "x", "page": 1, "extra": "bad"}]}))

def test_worker_integrity_failure_never_submits(monkeypatch):
    from types import SimpleNamespace

    from services.api import parse_worker

    job = SimpleNamespace(lease=uuid4(), object_key=uuid4(), digest=b"x" * 32, media=PDF)
    engine = MagicMock()
    engine.begin.return_value.__enter__.return_value.execute.return_value.first.return_value = job
    storage, exchange = MagicMock(), MagicMock()
    storage.read.side_effect = ValueError("Synthetic integrity failure")
    finish = MagicMock()
    monkeypatch.setattr(parse_worker, "finish", finish)
    assert parse_worker.process_one(engine, storage, exchange)
    exchange.submit.assert_not_called()
    assert finish.call_args.args[2:] == ("integrity", [], "integrity")


def test_worker_timeout_cleans_exchange(monkeypatch):
    from types import SimpleNamespace

    from services.api import parse_worker

    job = SimpleNamespace(lease=uuid4(), object_key=uuid4(), digest=b"x" * 32, media=PDF)
    engine = MagicMock()
    engine.begin.return_value.__enter__.return_value.execute.return_value.first.return_value = job
    storage, exchange = MagicMock(), MagicMock()
    storage.read.return_value = b"synthetic"
    exchange.wait.side_effect = TimeoutError()
    finish = MagicMock()
    monkeypatch.setattr(parse_worker, "finish", finish)
    assert parse_worker.process_one(engine, storage, exchange)
    exchange.cleanup.assert_called_once_with(job.lease)
    assert finish.call_args.args[2:] == ("retry", [], "timeout")
