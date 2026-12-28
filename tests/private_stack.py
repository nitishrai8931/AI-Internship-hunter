"""Run only against the disposable profile integration stack."""

import json
import os
from http.client import HTTPConnection
from uuid import uuid4

import psycopg
from session_stack import COOKIE, ORIGIN, PASSWORD, call
from sqlalchemy import URL, create_engine

from services.api.discovery_scheduler import tick


def api(path, method, expected, token=None, csrf=None, payload=None, origin=ORIGIN):
    headers = {"Origin": origin, "Content-Type": "application/json"}
    if token:
        headers["Cookie"] = f"{COOKIE}={token}"
    if csrf:
        headers["X-Auth-CSRF"] = csrf
    conn = HTTPConnection("api", 8000, timeout=12)
    try:
        conn.request(
            method,
            "/api/v1/discovery/" + path,
            body=json.dumps(payload) if payload is not None else None,
            headers=headers,
        )
        res = conn.getresponse()
        data = res.read()
        assert res.status == expected, f"{method} expected {expected}, got {res.status}"
        assert res.getheader("Cache-Control") == "no-store"
        assert PASSWORD.encode() not in data and b"password_hash" not in data
        return json.loads(data) if data else None
    finally:
        conn.close()


def main():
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
        accounts = [
            {
                "email": f"{uuid4()}@example.com",
                "password": PASSWORD,
                "full_name": f"Example {i}",
            }
            for i in range(2)
        ]
        for account in accounts:
            call("register", 202, account)
            sql(
                "UPDATE app.users SET status='active' WHERE email=%s",
                (account["email"],),
            )
        a, ca = call("login", 200, {k: accounts[0][k] for k in ("email", "password")})
        b, cb = call("login", 200, {k: accounts[1][k] for k in ("email", "password")})

        api("searches", "GET", 401)
        api("preferences", "PUT", 403, a, None, {})
        api("preferences", "PUT", 422, a, ca, {"user_id": "other"})
        api("preferences", "PUT", 200, a, ca, {"technologies": ["Python"]})
        assert api("preferences", "GET", 200, b) == {}
        payload = {
            "title": "Test",
            "hours": 2,
            "minimum_stipend": 200,
            "currency": "USD",
        }
        api("searches", "POST", 403, a, ca, payload, "https://wrong.invalid")
        key = api("searches", "POST", 200, a, ca, payload)["id"]
        path = "searches/" + key
        assert len(api("searches", "GET", 200, a)) == 1
        assert api("searches", "GET", 200, b) == []
        api(path, "DELETE", 404, b, cb)
        api(path + "/status", "GET", 404, b)
        api(path, "PUT", 200, a, ca, {"hours": 1})
        assert api(path + "/run", "GET", 200, a) == []
        engine = create_engine(
            URL.create(
                "postgresql+psycopg",
                username="hunter_scheduler",
                host="postgres",
                password=os.environ["SCHEDULER_DB_PASSWORD"],
                database=os.environ["POSTGRES_DB"],
            ),
            hide_parameters=True,
        )
        sql("UPDATE app.discovery_settings SET due=now() WHERE id=%s", (key,))
        assert tick(engine)
        assert not tick(engine)
        policy = sql(
            "SELECT policy::text FROM app.job_sources WHERE name='synthetic'"
        ).fetchone()[0]
        sql("UPDATE app.job_sources SET policy='{}' WHERE name='synthetic'")
        sql("UPDATE app.discovery_settings SET due=now() WHERE id=%s", (key,))
        assert tick(engine)
        assert (
            api(path + "/status", "GET", 200, a)["history"][0]["state"] == "cancelled"
        )
        sql(
            "UPDATE app.job_sources SET policy=%s::jsonb WHERE name='synthetic'",
            (policy,),
        )
        sql("UPDATE app.discovery_settings SET due=now() WHERE id=%s", (key,))
        assert tick(engine)
        status = api(path + "/status", "GET", 200, a)
        assert status["history"][0]["state"] == "done" and "lease" not in json.dumps(
            status
        )
        sql("UPDATE app.discovery_settings SET due=now() WHERE id=%s", (key,))

        def claim():
            with engine.begin() as conn:
                conn.exec_driver_sql("SET LOCAL ROLE hunter_schedule")
                return conn.exec_driver_sql(
                    "select token from app.discovery_claim()"
                ).scalar()

        from concurrent.futures import ThreadPoolExecutor
        from time import perf_counter

        with ThreadPoolExecutor(max_workers=4) as pool:
            start = perf_counter()
            assert all(pool.map(lambda _: api("searches", "GET", 200, a), range(4)))
            print(
                "Four parallel search reads ms", round((perf_counter() - start) * 1000)
            )
            start = perf_counter()
            winners = [v for v in pool.map(lambda _: claim(), range(4)) if v]
            assert len(winners) == 1
            print("Four competing claims ms", round((perf_counter() - start) * 1000))
            old = winners[0]
        assert old and claim() is None
        for i in range(3):
            sql(
                "UPDATE app.discovery_runs SET until_at=now()-interval '1 second' WHERE state='running'"
            )
            token = claim()
            assert bool(token) == (i < 2)
        assert not sql("select app.discovery_finish(%s,1)", (old,)).fetchone()[0]
        assert api(path + "/status", "GET", 200, a)["history"][0]["state"] == "failed"
        sql("UPDATE app.discovery_settings SET due=now() WHERE id=%s", (key,))
        token = claim()
        api(path, "DELETE", 204, a, ca)
        assert not sql("select app.discovery_finish(%s,1)", (token,)).fetchone()[0]
        api("preferences", "DELETE", 204, a, ca)
        for _ in range(10):
            api("searches", "POST", 200, a, ca, {})
        api("searches", "POST", 409, a, ca, {})
        print(
            "Private CRUD, session, ownership, quota, cancellation and recovery passed"
        )


if __name__ == "__main__":
    main()
