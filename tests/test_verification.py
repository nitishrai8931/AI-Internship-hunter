"""Verification contract and encrypted envelope tests."""
import asyncio
import hashlib
import json
import secrets

import httpx
import pytest

from services.api import verification as verify
from services.api.delivery import cipher, envelope
from services.api.main import app


def request(path, body, headers=None):
    async def run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://localhost:8000"
        ) as client:
            return await client.post("/api/v1/auth/verification/" + path, json=body,
                                     headers=headers or {})
    return asyncio.run(run())


HEADERS = {"Origin": "http://localhost:8000", "X-Auth-CSRF": "1"}


@pytest.mark.parametrize("headers", [
    {}, {"Origin": "https://example.org", "X-Auth-CSRF": "1"},
    HEADERS | {"Sec-Fetch-Site": "cross-site"},
])
def test_origin_and_csrf(headers):
    assert request("resend", {"email": "test@example.org"}, headers).status_code == 403


def test_envelope_is_encrypted_and_unique(monkeypatch):
    monkeypatch.setenv("VERIFICATION_OUTBOX_PASSWORD", secrets.token_hex(32))
    cipher.cache_clear()
    try:
        digest, payload = envelope("test@example.org")
        data = json.loads(cipher().decrypt(payload))
        assert data["email"] == "test@example.org"
        assert digest == hashlib.sha256(data["token"].encode()).digest()
        assert data["token"].encode() not in payload
        assert envelope("test@example.org")[0] != digest
    finally:
        cipher.cache_clear()


def test_rate_limit_and_invalid_token(monkeypatch):
    monkeypatch.setattr(verify, "limit", lambda *_: 20)
    monkeypatch.setattr(verify, "audit", lambda *_: None)
    result = request("resend", {"email": "test@example.org"}, HEADERS)
    assert result.status_code == 429 and result.headers["Retry-After"] == "20"
    monkeypatch.setattr(verify, "limit", lambda *_: 0)
    result = request("confirm", {"token": "bad"}, HEADERS)
    assert result.status_code == 400
    assert "bad" not in result.text


def test_redis_failure_is_closed(monkeypatch):
    def fail(*_):
        raise OSError()
    monkeypatch.setattr(verify, "limit", fail)
    assert request("confirm", {"token": secrets.token_urlsafe(32)}, HEADERS).status_code == 503
