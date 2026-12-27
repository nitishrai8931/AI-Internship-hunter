import asyncio
import secrets

import httpx
import pytest
from pydantic import ValidationError
from redis import ConnectionError as RedisUnavailable

from services.api import main
from services.api import registration as reg

valid = {
    "email": "Student@Example.com",
    "password": secrets.token_urlsafe(24),
    "full_name": "Student",
}
headers = {"Origin": "http://localhost:8000", "X-Registration-CSRF": "1"}


def post(payload, extra):
    async def run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main.app),
            base_url="http://localhost:8000",
        ) as client:
            return await client.post(
                "/api/v1/auth/register", json=payload, headers=extra
            )

    return asyncio.run(run())


@pytest.fixture
def isolated(monkeypatch):
    def unavailable():
        raise ValueError("no database in unit tests")

    monkeypatch.setattr(reg, "engine", unavailable)
    monkeypatch.setattr(reg, "check_limit", lambda *_: 0)


@pytest.mark.parametrize("size", [14, 15, 128, 129])
def test_password_boundaries(size):
    payload = valid | {"password": "人" * size}
    if size in (15, 128):
        assert reg.Registration(**payload).email == "student@example.com"
    else:
        with pytest.raises(ValidationError):
            reg.Registration(**payload)


@pytest.mark.parametrize(
    "bad",
    [
        {"role": "admin"},
        {"status": "active"},
        {"email": "bad"},
        {"full_name": " "},
        {"password": "short"},
        {"user_id": "fake"},
    ],
)
def test_rejected_input_is_redacted(isolated, bad):
    resp = post(valid | bad, headers)
    assert resp.status_code == 422
    assert valid["password"] not in resp.text and valid["email"] not in resp.text


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"Origin": "http://localhost:8000"},
        headers | {"Origin": "https://example.org"},
        headers | {"Sec-Fetch-Site": "cross-site"},
    ],
)
def test_csrf(isolated, bad):
    assert post(valid, bad).status_code == 403


def test_redis_failure(isolated, monkeypatch):
    def fail(*args):
        raise RedisUnavailable()

    monkeypatch.setattr(reg, "check_limit", fail)
    assert post(valid, headers).status_code == 503


def test_hashing_saturation(isolated):
    with reg.slots, reg.slots:
        assert post(valid, headers).status_code == 503
