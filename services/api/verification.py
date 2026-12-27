"""Browser-first email verification. Tokens are accepted in JSON bodies only."""
import asyncio
import hashlib
import ipaddress
import re
from uuid import uuid4

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from .database import cache, engine
from .delivery import envelope
from .registration import LIMIT, MAX_BODY, Credentials, response
from .sessions import allowed, audit

router = APIRouter(prefix="/api/v1/auth/verification", tags=["Email verification"])


class Resend(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    email: str = Field(max_length=320)

    @classmethod
    def parse(cls, body):
        data = cls.model_validate_json(body)
        return Credentials.normalize(data.email)


class Confirm(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    token: SecretStr = Field(min_length=43, max_length=43)


def limit(kind, value, key, maximum):
    digest = hashlib.sha256(value).hexdigest()
    return int(cache().eval(LIMIT, 1, "verify:v1:" + kind + ":" + digest, str(key), maximum))


def perform(operation, body, key):
    try:
        if operation == "resend":
            address = Resend.parse(body)
            wait = limit("account", address.encode(), key, 2)
            if wait:
                return response(429, "Too many attempts", **{"Retry-After": str(wait)})
            digest, payload = envelope(address)
            with engine().begin() as conn:
                conn.execute(text("SELECT app.resend_verification(:email,:digest,:payload,:key)"),
                             {"email": address, "digest": digest, "payload": payload, "key": key})
            return response(202, "Verification request received")
        token = Confirm.model_validate_json(body).token.get_secret_value()
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            return response(400, "Invalid or expired verification")
        digest = hashlib.sha256(token.encode()).digest()
        with engine().begin() as conn:
            confirmed = conn.scalar(text("SELECT app.confirm_verification(:digest,:key)"),
                                    {"digest": digest, "key": key})
        if not confirmed:
            audit("email_verification", "invalid_token", key)
            return response(400, "Invalid or expired verification")
        return response(200, "Email verified")
    except ValueError:
        return response(400, "Invalid or expired verification") if operation == "confirm" else response(422, "Invalid request")
    except (SQLAlchemyError, RedisError, OSError, MemoryError):
        return response(503, "Verification temporarily unavailable")


async def handle(request, operation):
    key = uuid4()
    if not allowed(request, "1"):
        await run_in_threadpool(audit, "email_verification", "csrf", key)
        return response(403, "Request forbidden")
    try:
        ip = ipaddress.ip_address(request.client.host if request.client else "")
        ip = getattr(ip, "ipv4_mapped", None) or ip
        async with asyncio.timeout(3):
            wait = await asyncio.to_thread(limit, "ip", ip.packed, key, 10)
        if wait:
            return response(429, "Too many attempts", **{"Retry-After": str(wait)})
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            return response(415, "JSON required")
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_BODY:
                return response(413, "Request too large")
            body.extend(chunk)
        return await run_in_threadpool(perform, operation, body, key)
    except (RedisError, OSError, ValueError, TypeError, ClientDisconnect):
        return response(503, "Verification temporarily unavailable")


@router.post("/resend")
async def resend(request: Request):
    return await handle(request, "resend")


@router.post("/confirm")
async def confirm(request: Request):
    return await handle(request, "confirm")
