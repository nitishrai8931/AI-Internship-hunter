import asyncio
import os

import httpx
import pytest
from redis import RedisError
from sqlalchemy.exc import SQLAlchemyError

from services.api import main


def request(path):
    async def fetch():
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.get(path)

    return asyncio.run(fetch())


def test_live():
    assert request("/live").json() == {"status": "ok"}


@pytest.mark.parametrize("failed", [None, "postgres", "redis"])
def test_health(monkeypatch, failed):
    def probe(name, error):
        if failed == name:
            raise error("private connection details")
        return True

    monkeypatch.setattr(main, "postgres_ready", lambda: probe("postgres", SQLAlchemyError))
    monkeypatch.setattr(main, "redis_ready", lambda: probe("redis", RedisError))
    response = request("/health")
    assert response.status_code == (503 if failed else 200)
    assert "private" not in response.text
    for key in ("redis", "postgres"):
        assert response.json()["checks"][key] == ("down" if key == failed else "ok")


@pytest.mark.skipif(os.getenv("INTEGRATION") != "1", reason="requires live services")
def test_services():
    assert request("/health").json()["checks"] == {"postgres": "ok", "redis": "ok"}
