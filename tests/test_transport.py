from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from services.api.discovery import Unavailable
from services.api.discovery_transport import Endpoint, Response, Retry, decode

now = datetime.now(UTC)
endpoint = Endpoint(url="https://fixtures.invalid/jobs")


@pytest.mark.parametrize(
    "changes",
    [
        {"addresses": ("127.0.0.1",)},
        {"addresses": ("8.8.8.8", "10.0.0.1")},
        {"peer": "169.254.169.254"},
        {"peer": "1.1.1.1"},
        {"addresses": ("::1",)},
        {"status": 302},
        {"media": "text/html"},
        {"body": b"private-marker"},
        {"body": b"x" * 65537},
        {"body": b'[{"secret":"private-marker"}]'},
        {"elapsed": 6},
    ],
)
def test_rejections(changes):
    with pytest.raises(Unavailable) as exc:
        decode(Response(**{"body": b"[]", **changes}), now, endpoint)
    assert "private-marker" not in str(exc.value)


def test_policy():
    with pytest.raises(ValidationError):
        Endpoint(url="http://fixtures.invalid/jobs")
    with pytest.raises(Retry) as exc:
        decode(Response(body=b"", status=429, retry_after="120"), now, endpoint)
    assert exc.value.until == now + timedelta(seconds=120)
    assert decode(Response(body=b"[]"), now, endpoint) == []


@pytest.mark.parametrize(
    "value",
    [
        "http://fixtures.invalid/jobs",
        "https://localhost/jobs",
        "https://fixtures.invalid/jobs?token=x",
    ],
)
def test_exact_destination(value):
    with pytest.raises(ValidationError):
        Endpoint(url=value)


def test_offline_quota():
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from services.api.discovery import FIXTURE
    from services.api.discovery_pipeline import run_batch

    engine = MagicMock()
    conn = engine.begin.return_value.__enter__.return_value
    conn.scalar.side_effect = [FIXTURE.model_dump(mode="json"), now, 30]
    conn.execute.return_value.all.return_value = []
    page = Response(body=b"[]")
    assert run_batch(engine, [page]) == "deferred"
    with pytest.raises(PermissionError):
        run_batch(engine, [page] * 6)
    with pytest.raises(PermissionError):
        run_batch(engine, [page], source="unapproved")
    conn.scalar.side_effect = [FIXTURE.model_dump(mode="json"), now, 0]
    conn.execute.return_value.all.return_value = [
        SimpleNamespace(outcome="failed", observed=now, retry_at=None)
    ] * 3
    assert run_batch(engine, [page]) == "deferred"
