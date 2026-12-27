"""Run only against the disposable profile integration stack."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from uuid import uuid4

import psycopg
from session_stack import COOKIE, ORIGIN, PASSWORD, call


def profile(method, expected, token=None, csrf=None, payload=None, origin=ORIGIN):
    headers = {"Origin": origin, "Content-Type": "application/json"}
    if token:
        headers["Cookie"] = f"{COOKIE}={token}"
    if csrf:
        headers["X-Auth-CSRF"] = csrf
    conn = HTTPConnection("api", 8000, timeout=12)
    try:
        conn.request(method, "/api/v1/profile", body=json.dumps(payload) if payload is not None else None,
                     headers=headers)
        res = conn.getresponse()
        data = res.read()
        assert res.status == expected, f"{method} expected {expected}, got {res.status}"
        assert res.getheader("Cache-Control") == "no-store"
        assert PASSWORD.encode() not in data and b"password_hash" not in data
        return json.loads(data)
    finally:
        conn.close()


def main():
    if os.getenv("POSTGRES_DB") != "hunter_registration_test":
        raise RuntimeError("Disposable stack only")
    with psycopg.connect(host="postgres", dbname=os.environ["POSTGRES_DB"], user="hunter_local",
                          password=os.environ["POSTGRES_PASSWORD"], autocommit=True) as admin:
        sql = admin.execute
        accounts = [{"email": f"{uuid4()}@example.com", "password": PASSWORD,
                     "full_name": f"Example {i}"} for i in range(2)]
        for account in accounts:
            call("register", 202, account)
            sql("UPDATE app.users SET status='active' WHERE email=%s", (account["email"],))
        a, ca = call("login", 200, {k: accounts[0][k] for k in ("email", "password")})
        b, cb = call("login", 200, {k: accounts[1][k] for k in ("email", "password")})
        profile("GET", 401)
        assert profile("GET", 200, a)["full_name"] == "Example 0"
        profile("PATCH", 403, a, payload={"headline": "Engineer"})
        profile("PATCH", 403, a, ca, {"headline": "Engineer"}, "https://example.org")
        profile("PATCH", 403, a, cb, {"headline": "Engineer"})
        profile("PATCH", 422, a, ca, {"role": "admin"})
        profile("PATCH", 422, a, ca, {"user_id": str(uuid4())})
        profile("PATCH", 422, a, ca, {"bio": "x" * 3001})
        profile("PATCH", 413, a, ca, {"bio": "x" * 17000})
        profile("PATCH", 422, a, ca, {"full_name": None})
        profile("PATCH", 422, a, ca, {})
        result = profile("PATCH", 200, a, ca, {"headline": "Engineer", "country_code": "US"})
        assert result["headline"] == "Engineer" and result["country_code"] == "US"
        assert profile("GET", 200, b)["headline"] is None
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda p: profile("PATCH", 200, a, ca, p),
                                    [{"location": "Example City"}, {"bio": "Example bio"}]))
        assert len(results) == 2
        result = profile("GET", 200, a)
        assert result["location"] == "Example City" and result["bio"] == "Example bio"
        # Direct runtime role checks use the real RLS policy and column grants.
        with psycopg.connect(host="postgres", dbname=os.environ["POSTGRES_DB"], user="hunter_app",
                              password=os.environ["APP_DB_PASSWORD"], autocommit=True) as app:
            uid = sql("SELECT id FROM app.users WHERE email=%s", (accounts[0]["email"],)).fetchone()[0]
            with app.transaction():
                app.execute("SELECT set_config('hunter.user_id', %s, true)", (str(uid),))
                assert app.execute("SELECT count(*) FROM app.user_profiles").fetchone()[0] == 1
                assert app.execute("UPDATE app.user_profiles SET headline='Other' WHERE user_id<>%s",
                                   (uid,)).rowcount == 0
            try:
                app.execute("UPDATE app.user_profiles SET user_id=user_id")
            except psycopg.errors.InsufficientPrivilege:
                pass
            else:
                raise AssertionError("Ownership column must not be writable")
        call("logout", 200, token=a, marker=ca)
        profile("GET", 401, a)
        profile("PATCH", 401, a, ca, {"headline": "No"})
        expired, _ = call("login", 200, {k: accounts[0][k] for k in ("email", "password")})
        sql("""UPDATE app.auth_sessions SET created_at=created_at-interval '8 days',
            last_seen_at=last_seen_at-interval '8 days',
            idle_expires_at=idle_expires_at-interval '8 days',
            expires_at=expires_at-interval '8 days'
            WHERE user_id=(SELECT id FROM app.users WHERE email=%s) AND revoked_at IS NULL""",
            (accounts[0]["email"],))
        profile("GET", 401, expired)
        sql("UPDATE app.users SET status='suspended' WHERE email=%s", (accounts[1]["email"],))
        profile("GET", 401, b)
        sql("UPDATE app.users SET status='disabled' WHERE email=%s", (accounts[1]["email"],))
        profile("GET", 401, b)
        sql("UPDATE app.users SET status='active' WHERE email=%s", (accounts[1]["email"],))
        profile("GET", 401, b)
        rows = sql("SELECT metadata FROM audit.security_events WHERE event_type IN ('profile_read','profile_update')").fetchall()
        assert rows and all(row[0] in ({}, {"reason_code": "csrf"}) for row in rows)
    print("Profile lifecycle, CSRF, validation, concurrency, permissions and isolation passed")


if __name__ == "__main__":
    main()
