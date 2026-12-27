"""Cookie authentication. Only a digest of each random token reaches PostgreSQL."""

import asyncio
import hashlib
import hmac
import ipaddress
import logging
import re
import secrets
from typing import Annotated
from uuid import uuid4

from argon2.exceptions import HashingError, InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from .config import session_settings
from .database import auth_engine, cache, engine
from .registration import LIMIT, MAX_BODY, Credentials, hasher, response, slots

router = APIRouter(prefix="/api/v1/auth", tags=["Sessions"])
log = logging.getLogger(__name__)
NO_STORE = {"Cache-Control": "no-store"}
INVALID = "Invalid email or password"
OUTAGE = "Authentication temporarily unavailable"


def token_from(request):
    name = session_settings.cookie
    values = [
        v
        for line in request.headers.getlist("cookie")
        for pair in line.split(";")
        for k, _, v in [pair.strip().partition("=")]
        if k == name
    ]
    if len(values) == 1 and re.fullmatch(r"[A-Za-z0-9_-]{43}", values[0]):
        return values[0]
    return None


def csrf(token):
    return hmac.digest(token.encode(), b"auth-csrf-v1", "sha256").hex()


def allowed(request, marker):
    h = request.headers
    origins = h.getlist("origin")
    markers = h.getlist("x-auth-csrf")
    return (
        len(origins) == 1
        and origins[0] in session_settings.origins
        and h.get("sec-fetch-site") != "cross-site"
        and len(markers) == 1
        and hmac.compare_digest(markers[0].encode(), marker.encode())
    )


def audit(event, reason, key):
    try:
        with engine().begin() as conn:
            conn.execute(
                text("""
                INSERT INTO audit.security_events(event_type,outcome,request_id,metadata)
                VALUES (:event,'denied',:key,jsonb_build_object('reason_code',CAST(:reason AS text)))
            """),
                {"event": event, "key": key, "reason": reason},
            )
    except (SQLAlchemyError, ValueError):
        log.warning(
            "Auth audit unavailable event=%s reason=%s request_id=%s",
            event,
            reason,
            key,
        )


def denied(event, reason, key, status, retry=None):
    audit(event, reason, key)
    message = {
        401: INVALID if event == "login" else "Authentication required",
        403: "Request forbidden",
        413: "Request too large",
        415: "JSON required",
        429: "Too many attempts",
        503: OUTAGE,
    }[status]
    return response(status, message, **({"Retry-After": str(retry)} if retry else {}))


def budget(kind, value, key, limit):
    suffix = hashlib.sha256(value).hexdigest()
    return int(cache().eval(LIMIT, 1, f"login:v1:{kind}:{suffix}", str(key), limit))


def use_session(conn, token, operation, key):
    return conn.scalar(
        text("SELECT app.use_session(:digest,:op,:idle,:key)"),
        {
            "digest": hashlib.sha256(token.encode()).digest(),
            "op": operation,
            "idle": session_settings.session_idle_seconds,
            "key": key,
        },
    )


DUMMY = hasher.hash(secrets.token_urlsafe(32))
# Bound work before passing a stored PHC string to the library.
SUPPORTED = re.compile(
    r"\$argon2id\$v=19\$m=65536,t=3,p=[14]\$[A-Za-z0-9+/]{22}\$[A-Za-z0-9+/]{43}"
)


def verify_login(encoded, password):
    valid = bool(encoded and SUPPORTED.fullmatch(encoded))
    try:
        return hasher.verify(encoded if valid else DUMMY, password) and valid
    except (InvalidHashError, VerificationError):
        return False


def issue(conn, data, old, key, digest):
    row = conn.execute(
        text("SELECT * FROM app.login_credential(:address)"), {"address": data.email}
    ).first()
    password = data.password.get_secret_value()
    if not verify_login(row.verifier if row else None, password) or not row.active:
        return False
    replacement = hasher.hash(password) if hasher.check_needs_rehash(row.verifier) else None
    return conn.scalar(
        text("""
        SELECT app.issue_session(:address,:subject,:version,:replacement,:digest,
                                 :idle,:life,:key,:previous)
        """),
        {
            "address": data.email,
            "subject": row.subject,
            "version": row.row_version,
            "replacement": replacement,
            "digest": digest,
            "idle": session_settings.session_idle_seconds,
            "life": session_settings.session_lifetime_seconds,
            "key": key,
            "previous": hashlib.sha256(old.encode()).digest() if old else None,
        },
    )


def authenticate(data, old, key):
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode()).digest()
    if not slots.acquire(blocking=False):
        return denied("login", "busy", key, 503, 1)
    try:
        with auth_engine().begin() as conn:
            issued = issue(conn, data, old, key, digest)
    finally:
        slots.release()
    if not issued:
        return denied("login", "credentials", key, 401)
    result = response(200, "Authenticated", **{"X-CSRF-Token": csrf(token)})
    result.set_cookie(
        session_settings.cookie,
        token,
        httponly=True,
        secure=session_settings.secure,
        samesite="lax",
        path="/",
        max_age=session_settings.session_lifetime_seconds,
    )
    return result


@router.post(
    "/login",
    openapi_extra={
        "parameters": [
            {
                "name": "X-Auth-CSRF",
                "in": "header",
                "required": True,
                "schema": {"type": "string", "enum": ["1"]},
            }
        ],
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {"schema": Credentials.model_json_schema()}
            },
        },
    },
)
async def login(request: Request):
    key = uuid4()
    if not allowed(request, "1"):
        return await run_in_threadpool(denied, "login", "csrf", key, 403)
    try:
        ip = ipaddress.ip_address(request.client.host if request.client else "")
        async with asyncio.timeout(3):
            wait = await asyncio.to_thread(
                budget, "ip", (getattr(ip, "ipv4_mapped", None) or ip).packed, key, 10
            )
        if wait:
            return await run_in_threadpool(denied, "login", "ip_limit", key, 429, wait)
        if (
            request.headers.get("content-type", "").split(";")[0].strip().lower()
            != "application/json"
        ):
            return await run_in_threadpool(denied, "login", "media_type", key, 415)
        body = bytearray()
        try:
            async for chunk in request.stream():
                if len(body) + len(chunk) > MAX_BODY:
                    return await run_in_threadpool(
                        denied, "login", "oversized", key, 413
                    )
                body.extend(chunk)
            data = Credentials.model_validate_json(body)
        except (ValueError, ClientDisconnect):
            return await run_in_threadpool(denied, "login", "invalid", key, 401)
        async with asyncio.timeout(3):
            wait = await asyncio.to_thread(
                budget, "account", data.email.encode(), key, 5
            )
        if wait:
            return await run_in_threadpool(
                denied, "login", "account_limit", key, 429, wait
            )
        return await run_in_threadpool(authenticate, data, token_from(request), key)
    except SQLAlchemyError:
        # The failed transaction cannot accept an audit write. Do not reconnect.
        log.warning("Login unavailable request_id=%s", key)
        return response(503, OUTAGE)
    except (
        RedisError,
        OSError,
        ValueError,
        TypeError,
        MemoryError,
        HashingError,
    ):
        return await run_in_threadpool(denied, "login", "unavailable", key, 503)


def current_user(request: Request):
    """Expose the verified actor and transaction to protected handlers only."""
    token = token_from(request)
    key = uuid4()
    if token:
        try:
            with engine().begin() as conn:
                actor = use_session(conn, token, "validate", key)
                if actor:
                    yield conn, actor
                    return
            # Commit any expiration/restriction revocation before returning 401.
        except (SQLAlchemyError, ValueError):
            log.warning("Session validation unavailable request_id=%s", key)
            raise HTTPException(503, OUTAGE, headers=NO_STORE) from None
    audit("session_check", "invalid_session", key)
    raise HTTPException(401, "Authentication required", headers=NO_STORE)


@router.get("/me")
def me(
    request: Request,
    identity: Annotated[tuple, Depends(current_user, scope="function")],
):
    conn, actor = identity
    row = conn.execute(
        text("SELECT id,email,role FROM app.users WHERE id=:id"), {"id": actor}
    ).one()
    return JSONResponse(
        {"id": str(row.id), "email": row.email, "role": row.role},
        headers={**NO_STORE, "X-CSRF-Token": csrf(token_from(request))},
    )


@router.post(
    "/logout",
    openapi_extra={
        "parameters": [
            {
                "name": "X-Auth-CSRF",
                "in": "header",
                "required": True,
                "schema": {"type": "string"},
            }
        ]
    },
)
def logout(request: Request):
    token = token_from(request)
    key = uuid4()
    if not token:
        return denied("logout", "missing", key, 401)
    if not allowed(request, csrf(token)):
        return denied("logout", "csrf", key, 403)
    try:
        with engine().begin() as conn:
            actor = use_session(conn, token, "logout", key)
    except (SQLAlchemyError, ValueError):
        log.warning("Logout unavailable request_id=%s", key)
        return response(503, OUTAGE)
    result = (
        response(200, "Logged out")
        if actor
        else denied("logout", "invalid_session", key, 401)
    )
    result.delete_cookie(
        session_settings.cookie,
        path="/",
        httponly=True,
        secure=session_settings.secure,
        samesite="lax",
    )
    return result
