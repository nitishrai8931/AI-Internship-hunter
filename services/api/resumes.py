"""Authenticated private resume intake. Files remain quarantined until scanned."""
import asyncio
import logging
import os
import subprocess
import sys
from threading import BoundedSemaphore
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from python_multipart import MultipartParser
from python_multipart.multipart import parse_options_header
from redis import RedisError
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from . import sessions
from .database import cache
from .profiles import record
from .registration import LIMIT
from .resume_storage import MAX_BYTES, LocalStorage
from .resume_validate import DOCX, PDF

router = APIRouter(prefix="/api/v1/resumes", tags=["Resumes"])
log = logging.getLogger(__name__)
MEDIA = (PDF, DOCX)
MAX_REQUEST = MAX_BYTES + 65536
upload_slots = BoundedSemaphore(4)


def fail(code, message):
    raise HTTPException(code, message, headers=sessions.NO_STORE)


def multipart(content_type, body):
    kind, options = parse_options_header(content_type)
    if kind != b"multipart/form-data" or b"boundary" not in options:
        raise ValueError("Multipart required")
    boundary = options[b"boundary"]
    if not 1 <= len(boundary) <= 70:
        raise ValueError("Invalid boundary")
    state = {"parts": 0, "ended": False, "headers": {}, "field": bytearray(),
             "value": bytearray(), "data": bytearray(), "ready": False}

    def part_begin():
        state["parts"] += 1
        if state["parts"] != 1:
            raise ValueError("One file required")

    def header_field(data, start, end):
        state["field"].extend(data[start:end])
        if len(state["field"]) > 128:
            raise ValueError("Header limit")

    def header_value(data, start, end):
        state["value"].extend(data[start:end])
        if len(state["value"]) > 2048:
            raise ValueError("Header limit")

    def header_end():
        name = bytes(state["field"]).lower()
        if name in state["headers"] or len(state["headers"]) >= 8:
            raise ValueError("Invalid headers")
        state["headers"][name] = bytes(state["value"])
        state["field"].clear()
        state["value"].clear()

    def headers_finished():
        disposition, opts = parse_options_header(state["headers"].get(b"content-disposition", b""))
        if disposition != b"form-data" or opts.get(b"name") != b"file" or b"filename" not in opts:
            raise ValueError("File required")
        media = state["headers"].get(b"content-type", b"").decode("ascii").lower()
        if media not in MEDIA:
            raise ValueError("Unsupported media")
        state["media"] = media
        state["ready"] = True

    def part_data(data, start, end):
        if not state["ready"] or len(state["data"]) + end - start > MAX_BYTES:
            raise ValueError("File limit")
        state["data"].extend(data[start:end])

    def end():
        state["ended"] = True

    parser = MultipartParser(boundary, {
        "on_part_begin": part_begin, "on_header_field": header_field,
        "on_header_value": header_value, "on_header_end": header_end,
        "on_headers_finished": headers_finished, "on_part_data": part_data, "on_end": end,
    })
    parser.write(body)
    parser.finalize()
    if not state["ended"] or state["parts"] != 1 or not state["data"]:
        raise ValueError("Incomplete upload")
    return bytes(state["data"]), state["media"]


def validate_isolated(data, media):
    # Do not pass database or application secrets to the parser subprocess.
    try:
        result = subprocess.run(
            [sys.executable, "-B", "-m", "services.api.resume_validate", media],
            input=data, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8,
            env={"PATH": os.defpath, "PYTHONPATH": "/app", "PYTHONDONTWRITEBYTECODE": "1"},
            check=False,
        )
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def persist(conn, actor, data, media):
    if not validate_isolated(data, media):
        fail(422, "Invalid or unsupported document")
    rid, vid, key = uuid4(), uuid4(), uuid4()
    storage = LocalStorage()
    try:
        digest = storage.put(key, data)
    except (OSError, ValueError):
        fail(503, "Private storage unavailable")
    # A database error can have an uncertain commit outcome. Keep the private
    # object for reconciliation in that case; never delete a possibly live file.
    outcome = conn.scalar(text("SELECT app.create_resume(:r,:v,:k,:d,:s,:m)"),
                          {"r": rid, "v": vid, "k": key, "d": digest,
                           "s": len(data), "m": media})
    if outcome != "created":
        try:
            storage.remove_unreferenced(key)
        except OSError:
            log.warning("Private upload cleanup required")
        if outcome == "duplicate":
            fail(409, "Document already uploaded")
        fail(409, "Storage quota exceeded")
    record(conn, actor, "resume_upload")
    return {"id": str(rid), "status": "quarantined"}


@router.post("", status_code=201, openapi_extra={"requestBody": {"required": True, "content": {
    "multipart/form-data": {"schema": {"type": "object", "required": ["file"],
        "properties": {"file": {"type": "string", "format": "binary"}}}}
}}})
async def upload(request: Request,
                 identity: Annotated[tuple, Depends(sessions.current_user, scope="function")]):
    conn, actor = identity
    token = sessions.token_from(request)
    if not sessions.allowed(request, sessions.csrf(token)):
        sessions.audit("resume_upload", "csrf", uuid4())
        fail(403, "Request forbidden")
    try:
        wait = await asyncio.to_thread(
            lambda: int(cache().eval(LIMIT, 1, f"resume:v1:{actor}", str(uuid4()), 10))
        )
    except (RedisError, OSError, ValueError):
        fail(503, "Upload temporarily unavailable")
    if wait:
        raise HTTPException(429, "Too many uploads", headers={**sessions.NO_STORE,
                                                               "Retry-After": str(wait)})
    if not upload_slots.acquire(blocking=False):
        fail(503, "Upload temporarily unavailable")
    try:
        return await receive_upload(request, conn, actor)
    finally:
        upload_slots.release()


async def receive_upload(request, conn, actor):
    body = bytearray()
    try:
        async with asyncio.timeout(20):
            async for chunk in request.stream():
                if len(body) + len(chunk) > MAX_REQUEST:
                    fail(413, "Request too large")
                body.extend(chunk)
        data, media = multipart(request.headers.get("content-type", ""), bytes(body))
    except (ValueError, UnicodeError, ClientDisconnect, TimeoutError):
        fail(422, "Invalid upload")
    result = await run_in_threadpool(persist, conn, actor, data, media)
    return JSONResponse(result, status_code=201, headers=sessions.NO_STORE)


def metadata(row):
    return {"id": str(row.id), "status": row.status, "media_type": row.media_type,
            "byte_size": row.byte_size, "created_at": row.created_at.isoformat(),
            "parse_status": row.parse_status}


QUERY = """SELECT r.id,v.status,v.media_type,v.byte_size,r.created_at,
    CASE WHEN v.status<>'clean' THEN 'not_ready' ELSE coalesce(j.status,'pending') END AS parse_status
    FROM app.resumes r JOIN app.resume_versions v ON v.resume_id=r.id AND v.user_id=r.user_id
    LEFT JOIN app.resume_parse_jobs j ON j.version_id=v.id AND j.user_id=v.user_id AND j.parser_version='1'
    WHERE r.user_id=:actor"""


@router.get("")
def list_resumes(identity: Annotated[tuple, Depends(sessions.current_user, scope="function")],
                 limit: Annotated[int, Query(ge=1, le=100)] = 20,
                 offset: Annotated[int, Query(ge=0, le=100000)] = 0):
    conn, actor = identity
    rows = conn.execute(text(QUERY + " ORDER BY r.created_at DESC,r.id DESC LIMIT :limit OFFSET :offset"),
                        {"actor": actor, "limit": limit, "offset": offset})
    return JSONResponse({"items": [metadata(row) for row in rows], "limit": limit,
                         "offset": offset}, headers=sessions.NO_STORE)


@router.get("/{resume_id}")
def get_resume(resume_id: UUID,
               identity: Annotated[tuple, Depends(sessions.current_user, scope="function")]):
    conn, actor = identity
    row = conn.execute(text(QUERY + " AND r.id=:id"), {"actor": actor, "id": resume_id}).first()
    if row is None:
        fail(404, "Resume not found")
    return JSONResponse(metadata(row), headers=sessions.NO_STORE)
