from functools import lru_cache

from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry
from sqlalchemy import create_engine

from .config import AuthSettings, CacheSettings, RuntimeSettings


@lru_cache
def engine():
    return _pool(RuntimeSettings().url())


@lru_cache
def auth_engine():
    return _pool(AuthSettings().url())


def _pool(url):
    return create_engine(
        url,
        hide_parameters=True,
        pool_pre_ping=True,
        pool_timeout=2,
        connect_args={"connect_timeout": 3, "options": "-c statement_timeout=3000"},
    )


@lru_cache
def cache():
    settings = CacheSettings()
    return Redis(
        host=settings.redis_host,
        port=settings.redis_port,
        password=settings.redis_password.get_secret_value(),
        retry=Retry(NoBackoff(), 0),
        socket_timeout=2,
        socket_connect_timeout=2,
    )
