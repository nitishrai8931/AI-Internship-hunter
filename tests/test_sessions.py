"""HTTP contract and failure tests. No real account required."""

import asyncio
import secrets
from contextlib import contextmanager

import httpx
import pytest
from pydantic import ValidationError
from redis import Redis
from sqlalchemy import create_engine

from services.api import sessions
from services.api.config import SessionSettings
from services.api.main import app

ORIGIN = "http://localhost:8000"
HEADERS = {"Origin": ORIGIN, "X-Auth-CSRF": "1"}
BODY = {"email": "user@example.com", "password": secrets.token_urlsafe(27)}


def request(path="login", headers=HEADERS, body=BODY):
    async def run():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=ORIGIN
        ) as client:
            url = "/api/v1/auth/" + path
            if path == "me":
                return await client.get(url, headers=headers)
            return await client.post(url, headers=headers, json=body)

    return asyncio.run(run())


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    # The two outage tests below exercise actual sockets with refused connections.
    monkeypatch.setattr(sessions, "audit", lambda *_: None)
    monkeypatch.setattr(sessions, "session_settings", SessionSettings(app_env="local"))


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"Origin": ORIGIN},
        HEADERS | {"Origin": "null"},
        HEADERS | {"Sec-Fetch-Site": "cross-site"},
        HEADERS | {"Origin": "http://localhost:8000.invalid"},
    ],
)
def test_login_csrf(bad):
    assert request(headers=bad).status_code == 403


@pytest.mark.parametrize(
    "bad",
    [
        {"email": "malformed"},
        {"password": "tiny"},
        {"password": "X" * 129},
        {"role": "admin"},
        {"user_id": "other"},
    ],
)
def test_invalid_credentials_are_generic(monkeypatch, bad):
    monkeypatch.setattr(sessions, "budget", lambda *_: 0)
    result = request(body=BODY | bad)
    assert result.status_code == 401
    assert result.json() == {"detail": sessions.INVALID}
    assert "set-cookie" not in result.headers


def test_limit_and_worker_saturation(monkeypatch):
    monkeypatch.setattr(sessions, "budget", lambda *_: 15)
    result = request()
    assert result.status_code == 429 and result.headers["retry-after"] == "15"
    monkeypatch.setattr(sessions, "budget", lambda *_: 0)
    with sessions.slots, sessions.slots:
        assert request().status_code == 503


def test_redis_refusal_prevents_login(monkeypatch):
    monkeypatch.setattr(
        sessions,
        "cache",
        lambda: Redis(host="127.0.0.1", port=1, socket_connect_timeout=0.2),
    )
    monkeypatch.setattr(
        sessions, "authenticate", lambda *_: pytest.fail("unthrottled login")
    )
    r = request()
    assert r.status_code == 503 and "set-cookie" not in r.headers


def test_database_refusal(monkeypatch):
    engine = create_engine(
        "postgresql+psycopg://127.0.0.1:1/unused", connect_args={"connect_timeout": 2}
    )
    monkeypatch.setattr(sessions, "engine", lambda: engine)
    monkeypatch.setattr(sessions, "auth_engine", lambda: engine)
    monkeypatch.setattr(sessions, "budget", lambda *_: 0)
    monkeypatch.setattr(
        sessions, "audit", lambda *_: pytest.fail("redundant database retry")
    )
    token = secrets.token_urlsafe(32)
    h = HEADERS | {
        "Cookie": f"hunter_local_session={token}",
        "X-Auth-CSRF": sessions.csrf(token),
    }
    for result in (request(), request("me", h), request("logout", h)):
        assert result.status_code == 503 and "set-cookie" not in result.headers
        assert token not in result.text and "127.0.0.1" not in result.text


def test_anonymous_and_duplicate_cookies():
    token = secrets.token_urlsafe(32)
    cookie = f"hunter_local_session={token}"
    for headers in (
        {},
        {"Cookie": cookie + "; " + cookie},
        {"Cookie": "hunter_local_session=short"},
    ):
        assert request("me", headers).status_code == 401


def test_secure_cookie_and_lifetime(monkeypatch):
    origin = "https://auth.example.org"
    policy = SessionSettings(
        app_env="production",
        auth_origin=origin,
        session_idle_seconds=60,
        session_lifetime_seconds=300,
    )

    class MockConnection:
        @contextmanager
        def begin(self):
            yield self

        def scalar(self, *_):
            return True

    monkeypatch.setattr(sessions, "session_settings", policy)
    monkeypatch.setattr(sessions, "engine", MockConnection)
    monkeypatch.setattr(sessions, "budget", lambda *_: 0)
    monkeypatch.setattr(sessions, "auth_engine", MockConnection)
    monkeypatch.setattr(sessions, "issue", lambda *_: True)
    assert request().status_code == 403
    result = request(headers=HEADERS | {"Origin": origin})
    assert result.status_code == 200
    attrs = set(result.headers["set-cookie"].split("; ")[1:])
    assert {"Secure", "HttpOnly", "SameSite=lax", "Path=/", "Max-Age=300"} <= attrs
    assert result.headers["set-cookie"].startswith("__Host-hunter=")
    assert "Domain=" not in result.headers["set-cookie"]
    assert result.headers["cache-control"] == "no-store"


def test_configuration_fails_closed():
    for origin in ("", "http://example.org", "https://example.org/path", "https://*"):
        with pytest.raises(ValidationError):
            SessionSettings(app_env="production", auth_origin=origin)
    with pytest.raises(ValidationError):
        SessionSettings(session_idle_seconds=600, session_lifetime_seconds=60)


def test_standard_verification_and_cost_bounds():
    password = secrets.token_urlsafe(32)
    encoded = sessions.hasher.hash(password)
    assert sessions.verify_login(encoded, password)
    assert not sessions.verify_login(encoded, secrets.token_urlsafe(32))
    for invalid in (None, "invalid", encoded.replace("65536", "65537")):
        assert not sessions.verify_login(invalid, password)
