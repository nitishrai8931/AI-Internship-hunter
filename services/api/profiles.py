"""Authenticated profile access. Ownership is derived exclusively from the session."""

from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select, text, update
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from . import sessions
from .models import UserProfile

router = APIRouter(prefix="/api/v1/profile", tags=["Profile"])
MAX_PROFILE_BODY = 16384
Experience = Literal["student", "entry", "mid", "senior", "lead"]
WorkMode = Literal["remote", "hybrid", "onsite", "flexible"]
FIELDS = (
    "full_name", "headline", "bio", "location", "country_code", "timezone",
    "experience_level", "preferred_work_mode", "linkedin_url", "github_url", "portfolio_url",
)


class ProfileFields(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    full_name: str = Field(min_length=1, max_length=150)
    headline: str | None = Field(default=None, max_length=200)
    bio: str | None = Field(default=None, max_length=3000)
    location: str | None = Field(default=None, max_length=150)
    country_code: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    timezone: str | None = Field(default=None, max_length=64)
    experience_level: Experience | None = None
    preferred_work_mode: WorkMode | None = None
    linkedin_url: str | None = Field(default=None, max_length=2048)
    github_url: str | None = Field(default=None, max_length=2048)
    portfolio_url: str | None = Field(default=None, max_length=2048)

    @field_validator("*")
    @classmethod
    def clean_text(cls, value, info):
        if isinstance(value, str):
            value = value.strip()
            if not value or any(not c.isprintable() and not (
                info.field_name == "bio" and c in "\n\r\t"
            ) for c in value):
                raise ValueError("Invalid text")
        return value

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value):
        if value is not None:
            try:
                ZoneInfo(value)
            except (ValueError, ZoneInfoNotFoundError):
                raise ValueError("Invalid timezone") from None
        return value

    @field_validator("linkedin_url", "github_url", "portfolio_url")
    @classmethod
    def validate_url(cls, value):
        if value is not None:
            try:
                url = urlsplit(value)
                valid = (url.scheme == "https" and url.hostname and url.username is None
                         and url.password is None and url.port in (None, 443)
                         and chr(92) not in value and not any(c.isspace() for c in value))
            except ValueError:
                valid = False
            if not valid:
                raise ValueError("Invalid URL")
        return value


class ProfilePatch(ProfileFields):
    # Omission is allowed, while explicit null is rejected for the required name.
    full_name: str = Field(default=None, min_length=1, max_length=150)


def record(conn, actor, event):
    conn.execute(
        text("INSERT INTO audit.security_events(user_id,event_type,outcome,request_id) "
             "VALUES (:actor,:event,'success',:key)"),
        {"actor": actor, "event": event, "key": uuid4()},
    )


def view(conn, actor):
    row = conn.execute(select(*(getattr(UserProfile, f) for f in FIELDS))
                       .where(UserProfile.user_id == actor)).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Profile not found", headers=sessions.NO_STORE)
    return dict(row)


def save(conn, actor, patch):
    values = patch.model_dump(exclude_unset=True)
    if not values or ("full_name" in values and values["full_name"] is None):
        raise HTTPException(422, "Invalid profile update", headers=sessions.NO_STORE)
    # Column names come exclusively from the validated model; values are bound parameters.
    conn.execute(update(UserProfile).where(UserProfile.user_id == actor)
                 .values(**values, updated_at=func.now()))
    result = view(conn, actor)
    record(conn, actor, "profile_update")
    return result


@router.get("", response_model=ProfileFields)
def get_profile(identity: Annotated[tuple, Depends(sessions.current_user, scope="function")]):
    conn, actor = identity
    result = view(conn, actor)
    record(conn, actor, "profile_read")
    return JSONResponse(result, headers=sessions.NO_STORE)


@router.patch(
    "", response_model=ProfileFields,
    openapi_extra={
        "parameters": [{"name": "X-Auth-CSRF", "in": "header", "required": True,
                        "schema": {"type": "string"}}],
        "requestBody": {"required": True, "content": {"application/json": {
            "schema": ProfilePatch.model_json_schema()
        }}},
    },
)
async def patch_profile(
    request: Request,
    identity: Annotated[tuple, Depends(sessions.current_user, scope="function")],
):
    conn, actor = identity
    if not sessions.allowed(request, sessions.csrf(sessions.token_from(request))):
        await run_in_threadpool(sessions.audit, "profile_update", "csrf", uuid4())
        raise HTTPException(403, "Request forbidden", headers=sessions.NO_STORE)
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "JSON required", headers=sessions.NO_STORE)
    body = bytearray()
    try:
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_PROFILE_BODY:
                raise HTTPException(413, "Request too large", headers=sessions.NO_STORE)
            body.extend(chunk)
        patch = ProfilePatch.model_validate_json(body)
    except (ValueError, ClientDisconnect):
        raise HTTPException(422, "Invalid profile update", headers=sessions.NO_STORE) from None
    result = await run_in_threadpool(save, conn, actor, patch)
    return JSONResponse(result, headers=sessions.NO_STORE)
