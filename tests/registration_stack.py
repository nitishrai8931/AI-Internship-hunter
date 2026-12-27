"""End-to-end checks for the disposable registration cluster only."""

import json
import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import psycopg
from argon2 import PasswordHasher

password = secrets.token_urlsafe(32)
prefix = secrets.token_hex(8)
email = prefix + "@example.com"


def post(address):
    req = Request(
        "http://api:8000/api/v1/auth/register",
        data=json.dumps(
            {"email": address, "password": password, "full_name": "Fixture"}
        ).encode(),
        headers={
            "Content-Type": "application/json",
            "Origin": "http://localhost:8000",
            "X-Registration-CSRF": "1",
            "X-Forwarded-For": "192.0.2." + str(secrets.randbelow(250)),
        },
    )
    try:
        result = urlopen(req, timeout=20)
    except HTTPError as error:
        result = error
    with result:
        body = result.read()
        assert password.encode() not in body and prefix.encode() not in body
        assert not result.headers.get("Set-Cookie")
        if result.status == 429:
            assert 0 < int(result.headers["Retry-After"]) <= 900
        return result.status, body


def check():
    db = os.environ["POSTGRES_DB"]
    if db != "hunter_registration_test":
        raise RuntimeError("Use a dedicated disposable database")
    with psycopg.connect(
        host="postgres",
        dbname=db,
        user="hunter_local",
        password=os.environ["POSTGRES_PASSWORD"],
        autocommit=True,
    ) as admin:
        sql = admin.execute
        with ThreadPoolExecutor(max_workers=2) as pool:
            pair = list(pool.map(post, [email, " " + email.upper() + " "]))
        print("Concurrent responses:", [x[0] for x in pair], flush=True)
        assert pair[0] == pair[1] and pair[0][0] == 202
        assert post(email) == pair[0]
        rows = sql(
            "SELECT u.id,u.email,u.role,u.status,u.password_hash,p.full_name "
            "FROM app.users u JOIN app.user_profiles p ON p.user_id=u.id "
            "WHERE u.email_normalized=%s",
            (email,),
        ).fetchall()
        assert len(rows) == 1
        uid, address, role, status, digest, name = rows[0]
        assert (address, role, status, name) == (email, "user", "pending", "Fixture")
        assert digest.startswith("$argon2id$") and PasswordHasher().verify(
            digest, password
        )
        assert sql(
            "SELECT count(*) FROM audit.security_events WHERE user_id=%s AND outcome='success'",
            (uid,),
        ).fetchone() == (1,)
        sql(
            "ALTER TABLE app.user_profiles ADD CONSTRAINT probe_rollback CHECK (false) NOT VALID"
        )
        failed = "rollback" + email
        try:
            assert post(failed)[0] == 503
        finally:
            sql("ALTER TABLE app.user_profiles DROP CONSTRAINT probe_rollback")
        assert sql(
            "SELECT count(*) FROM app.users WHERE email=%s", (failed,)
        ).fetchone() == (0,)
        assert post(email) == pair[0]
        assert post("limited" + email)[0] == 429
        assert sql("SELECT count(*) FROM app.auth_sessions").fetchone() == (0,)
        events = sql(
            "SELECT event_type,outcome,metadata FROM audit.security_events"
        ).fetchall()
        assert all(
            prefix not in str(row)
            and password not in str(row)
            and digest not in str(row)
            for row in events
        )
        assert {"duplicate", "limited", "storage_failure"} <= {
            row[2].get("reason_code") for row in events
        }
        assert sql(
            "SELECT bool_and(relforcerowsecurity AND relrowsecurity) FROM pg_class "
            "WHERE relkind='r' AND relnamespace IN ('app'::regnamespace,'audit'::regnamespace)"
        ).fetchone() == (True,)
    with psycopg.connect(
        host="postgres",
        dbname=db,
        user="hunter_app",
        password=os.environ["APP_DB_PASSWORD"],
    ) as app:
        assert app.execute(
            "SELECT has_table_privilege('app.users','INSERT'), "
            "has_table_privilege('app.user_profiles','INSERT')"
        ).fetchone() == (False, False)
        app.execute("SELECT set_config('hunter.user_id',%s,true)", (str(uid),))
        app.execute(
            "SELECT app.register_with_verification(%s,%s,'Fixture',gen_random_uuid(),%s,%s)",
            (email, digest, secrets.token_bytes(32), secrets.token_bytes(64)),
        )
        assert app.execute("SELECT current_setting('hunter.user_id')").fetchone() == (
            str(uid),
        )
        app.rollback()
    print(
        "Registration, concurrency, Argon2id, rollback, limits, audit and context checks passed"
    )


if __name__ == "__main__":
    check()
