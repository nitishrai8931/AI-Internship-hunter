"""Black-box sessions on a fresh isolated stack. Never print tokens or bodies."""

import hashlib
import json
import os
import secrets
from http.client import HTTPConnection
from uuid import uuid4

import psycopg
from argon2 import PasswordHasher

ORIGIN = "http://localhost:8000"
PASSWORD = secrets.token_urlsafe(32)
COOKIE = "hunter_local_session"


def call(path, expected, payload=None, token=None, marker="1", origin=ORIGIN):
    headers = {"Content-Type": "application/json", "Origin": origin}
    if marker:
        headers["X-Auth-CSRF"] = marker
    if token:
        headers["Cookie"] = f"{COOKIE}={token}"
    if path == "register":
        headers["X-Registration-CSRF"] = "1"
    conn = HTTPConnection("api", 8000, timeout=12)
    try:
        conn.request(
            "GET" if path == "me" else "POST",
            "/api/v1/auth/" + path,
            body=json.dumps(payload) if payload else None,
            headers=headers,
        )
        res = conn.getresponse()
        data = res.read()
        if res.status != expected:
            raise AssertionError(f"{path} expected {expected}, got {res.status}")
        assert PASSWORD.encode() not in data and b"argon2" not in data
        assert b"token_digest" not in data and b"password" not in data.replace(
            b"Invalid email or password", b""
        )
        assert res.getheader("Cache-Control") == "no-store"
        cookie = res.getheader("Set-Cookie")
        if expected != 200:
            assert not res.getheader("X-CSRF-Token")
        if path == "login" and expected == 200:
            assert "HttpOnly" in cookie and "SameSite=lax" in cookie
            assert "Max-Age=" in cookie and "Domain=" not in cookie
            raw = cookie.split(";", 1)[0].split("=", 1)[1]
            assert len(raw) == 43 and raw.encode() not in data
            return raw, res.getheader("X-CSRF-Token")
        if path == "logout" and expected == 200:
            assert "Max-Age=0" in cookie
        if expected == 429:
            assert 1 <= int(res.getheader("Retry-After")) <= 900
        return json.loads(data)
    finally:
        conn.close()


def run():
    if os.getenv("POSTGRES_DB") != "hunter_registration_test":
        raise RuntimeError("Disposable stack only")
    with psycopg.connect(
        host="postgres",
        dbname=os.environ["POSTGRES_DB"],
        user="hunter_local",
        password=os.environ["POSTGRES_PASSWORD"],
        autocommit=True,
    ) as admin:
        sql = admin.execute
        uid = uuid4()
        a = {"email": f"{uid}@example.com", "password": PASSWORD}
        b = {"email": f"{uuid4()}@example.com", "password": PASSWORD}
        call("register", 202, {**a, "full_name": "Example"})
        call("me", 401)
        call("login", 403, a, marker=None)
        call("login", 403, a, origin="https://example.org")
        pending = call("login", 401, a)
        unknown = call("login", 401, b)
        assert pending == unknown
        sql("UPDATE app.users SET status='active' WHERE email=%s", (a["email"],))
        sql(
            "INSERT INTO app.users (id,email,password_hash,status) VALUES (%s,%s,%s,'active')",
            (uid, b["email"], PasswordHasher().hash(PASSWORD)),
        )
        assert (
            call("login", 401, {**a, "password": secrets.token_urlsafe(27)}) == unknown
        )
        old, old_csrf = call(
            "login", 200, {**a, "email": a["email"].upper()}, secrets.token_urlsafe(32)
        )
        assert call("me", 200, token=old)["email"] == a["email"]
        fresh, csrf = call("login", 200, a, old)
        for credential, expected in ((old,401),(fresh,200)):
            client = HTTPConnection("api",8000,timeout=10)
            try:
                client.request("GET","/api/v1/internships?skill=SQL",
                               headers={"Cookie":f"{COOKIE}={credential}"})
                result=client.getresponse()
                assert result.status==expected
                if expected==200:
                    assert json.loads(result.read())=={"live_sources_configured":False,"items":[]}
            finally:
                client.close()
        assert old != fresh and csrf != old_csrf
        call("me", 401, token=old)
        call("logout", 403, token=fresh, marker=old_csrf)
        call("logout", 403, token=fresh, marker=csrf, origin="https://example.org")
        call("logout", 403, token=fresh, marker=None)
        assert call("me", 200, token=fresh)["email"] == a["email"]
        other, other_csrf = call("login", 200, b)
        assert call("me", 200, token=other)["id"] == str(uid)
        call("logout", 403, token=other, marker=csrf)
        call("logout", 200, token=fresh, marker=csrf)
        call("me", 401, token=fresh)
        call("logout", 401, token=fresh, marker=csrf)
        assert call("me", 200, token=other)["email"] == b["email"]
        assert (
            sql(
                "SELECT token_digest FROM app.auth_sessions WHERE user_id=%s", (uid,)
            ).fetchone()[0]
            == hashlib.sha256(other.encode()).digest()
        )
        encoded = sql("SELECT password_hash FROM app.users WHERE id=%s", (uid,)).fetchone()[0]
        current = PasswordHasher(parallelism=1)
        assert current.verify(encoded, PASSWORD)
        assert not current.check_needs_rehash(encoded)
        for status in ("suspended", "disabled"):
            spare = secrets.token_urlsafe(32)
            sql(
                """INSERT INTO app.auth_sessions(user_id,token_digest,idle_expires_at,expires_at)
                VALUES (%s,%s,now()+interval '1 hour',now()+interval '2 hours')""",
                (uid, hashlib.sha256(spare.encode()).digest()),
            )
            sql("UPDATE app.users SET status=%s WHERE id=%s", (status, uid))
            assert sql(
                "SELECT count(*) FROM app.auth_sessions WHERE user_id=%s AND revoked_at IS NULL",
                (uid,),
            ).fetchone() == (0,)
            sql("UPDATE app.users SET status='active' WHERE id=%s", (uid,))
            call("me", 401, token=spare)
        sql("UPDATE app.users SET status='suspended' WHERE id=%s", (uid,))
        call("me", 401, token=other)
        assert call("login", 401, b) == unknown
        sql("UPDATE app.users SET status='active' WHERE id=%s", (uid,))
        call("me", 401, token=other)
        print(
            "Verified identity, fixation, CSRF, rotation, logout, isolation and suspension",
            flush=True,
        )
        for absolute in (False, True):
            token, _ = call("login", 200, b)
            sql(
                """UPDATE app.auth_sessions SET created_at=now()-interval '3 days',
                last_seen_at=now()-interval '2 days',idle_expires_at=now()-interval '1 day',
                expires_at=CASE WHEN %s THEN now()-interval '1 hour' ELSE expires_at END
                WHERE token_digest=%s""",
                (absolute, hashlib.sha256(token.encode()).digest()),
            )
            with admin.transaction():
                sql("SET LOCAL ROLE hunter_app")
                sql("SELECT set_config('hunter.user_id',%s,true)", (str(uid),))
                assert sql(
                    "SELECT app.use_session(%s,'validate',60,gen_random_uuid())",
                    (hashlib.sha256(token.encode()).digest(),),
                ).fetchone() == (None,)
                assert sql("SELECT current_setting('hunter.user_id',true)").fetchone() == ("",)
                assert sql("SELECT count(*) FROM app.users").fetchone() == (0,)
            call("me", 401, token=token)
        call("login", 429, b)
        call("login", 429, {**a, "email": f"{uuid4()}@example.com"})
        events = sql(
            "SELECT event_type,outcome,metadata FROM audit.security_events"
        ).fetchall()
        for secret in (
            PASSWORD,
            old,
            fresh,
            other,
            a["email"],
            b["email"],
            csrf,
            other_csrf,
        ):
            assert secret not in str(events)
        reasons = {row[2].get("reason_code") for row in events}
        assert {
            "rotate",
            "logout",
            "expired",
            "restricted",
            "csrf",
            "credentials",
            "account_limit",
            "ip_limit",
        } <= reasons
        assert {"login", "logout", "session_revoked"} <= {row[0] for row in events}
        assert sql(
            "SELECT count(*) FROM app.auth_sessions WHERE revoked_at IS NULL"
        ).fetchone() == (0,)
        print("Verified expiry, limits, token digests and audit events")


if __name__ == "__main__":
    run()
