"""Stateless registration. No request bodies or exception details in responses."""

import asyncio
import hashlib
import ipaddress
import logging
from threading import BoundedSemaphore
from uuid import uuid4

from argon2 import PasswordHasher, Type
from argon2.exceptions import HashingError
from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from .config import session_settings
from .database import cache, engine
from .delivery import envelope

router = APIRouter(prefix="/api/v1/auth", tags=["Registration"])
log = logging.getLogger(__name__)
hasher = PasswordHasher(type=Type.ID, time_cost=3, memory_cost=65536, parallelism=1)
slots = BoundedSemaphore(2)
ORIGINS = session_settings.origins
MAX_BODY = 8192
# Redis server time and one atomic sliding window across API processes.
LIMIT = """
local t = redis.call('TIME')
local now = tonumber(t[1])*1000 + math.floor(tonumber(t[2])/1000)
local k = KEYS[1]
redis.call('ZREMRANGEBYSCORE', k, '-inf', now-900000)
if redis.call('ZCARD', k) >= tonumber(ARGV[2]) then
    local first = redis.call('ZRANGE', k, 0, 0, 'WITHSCORES')
    return math.ceil((tonumber(first[2])+900000-now)/1000)
end
redis.call('ZADD', k, now, ARGV[1])
redis.call('PEXPIRE', k, 900000)
return 0
"""


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    email: str = Field(max_length=320)
    password: SecretStr = Field(min_length=15, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize(cls, value: str) -> str:
        try:
            address = validate_email(
                value.strip(), check_deliverability=False, allow_smtputf8=False
            )
        except EmailNotValidError:
            raise ValueError("Invalid email") from None
        return address.ascii_email.lower()


class Registration(Credentials):
    full_name: str = Field(min_length=1, max_length=150)

    @field_validator("full_name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        name = value.strip()
        if not name or not name.isprintable():
            raise ValueError("Invalid name")
        return name


def response(code, message, **headers):
    return JSONResponse(
        {"detail": message},
        status_code=code,
        headers={"Cache-Control": "no-store", **headers},
    )


def reject(key, code, reason, retry=None):
    try:
        with engine().begin() as conn:
            conn.execute(
                text("""
                INSERT INTO audit.security_events (event_type, outcome, request_id, metadata)
                VALUES ('registration', 'denied', :key,
                        jsonb_build_object('reason_code', CAST(:reason AS text)))
            """),
                {"key": key, "reason": reason},
            )
    except (SQLAlchemyError, ValueError):
        log.warning(
            "Registration audit unavailable request_id=%s reason=%s", key, reason
        )
    headers = {"Retry-After": str(retry)} if retry else {}
    messages = {
        403: "Request forbidden",
        413: "Request too large",
        415: "JSON required",
        422: "Invalid registration details",
        429: "Too many attempts",
        503: "Registration temporarily unavailable",
    }
    return response(code, messages[code], **headers)


def check_limit(peer, key):
    ip = ipaddress.ip_address(peer)
    address = getattr(ip, "ipv4_mapped", None) or ip
    suffix = hashlib.sha256(address.packed).hexdigest()
    return int(cache().eval(LIMIT, 1, "register:v1:" + suffix, str(key), 5))


def submit(raw, key):
    try:
        data = Registration.model_validate_json(raw)
    except ValueError:
        return reject(key, 422, "invalid")
    if not slots.acquire(blocking=False):
        return reject(key, 503, "busy", 1)
    try:
        digest = hasher.hash(data.password.get_secret_value())
    except (HashingError, MemoryError):
        return reject(key, 503, "hash_failure")
    finally:
        slots.release()
    try:
        with engine().begin() as conn:
            token_digest, payload = envelope(data.email)
            conn.execute(
                text("SELECT app.register_with_verification(:email, :digest, :name, :key, :token, :payload)"),
                {
                    "email": data.email,
                    "digest": digest,
                    "name": data.full_name,
                    "token": token_digest,
                    "payload": payload,
                    "key": key,
                },
            )
    except (SQLAlchemyError, ValueError):
        return reject(key, 503, "storage_failure")
    return response(202, "Registration request received")


@router.post(
    "/register",
    status_code=202,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {"schema": Registration.model_json_schema()}
            },
        },
        "parameters": [
            {
                "name": "X-Registration-CSRF",
                "in": "header",
                "required": True,
                "schema": {"type": "string", "enum": ["1"]},
            }
        ],
    },
)
async def register(request: Request):
    key = uuid4()
    headers = request.headers
    # Browsers cannot send this custom header cross-origin without preflight.
    # Never accept form posts, arbitrary origins or client-supplied forwarding headers.
    origins = headers.getlist("origin")
    if (
        len(origins) != 1
        or origins[0] not in ORIGINS
        or headers.getlist("x-registration-csrf") != ["1"]
        or headers.get("sec-fetch-site") == "cross-site"
    ):
        return await run_in_threadpool(reject, key, 403, "origin")
    try:
        # Socket timeouts alone do not bound DNS lookups. A late counter
        # update may consume an attempt, but cannot continue to registration.
        async with asyncio.timeout(3):
            wait = await asyncio.to_thread(
                check_limit, request.client.host if request.client else "", key
            )
    except (RedisError, OSError, ValueError, TypeError):
        return await run_in_threadpool(reject, key, 503, "limiter")
    if wait:
        return await run_in_threadpool(reject, key, 429, "limited", wait)
    if (
        headers.get("content-type", "").split(";")[0].strip().lower()
        != "application/json"
    ):
        return await run_in_threadpool(reject, key, 415, "media_type")
    body = bytearray()
    try:
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_BODY:
                return await run_in_threadpool(reject, key, 413, "oversized")
            body.extend(chunk)
    except ClientDisconnect:
        return await run_in_threadpool(reject, key, 422, "disconnect")
    return await run_in_threadpool(submit, body, key)
