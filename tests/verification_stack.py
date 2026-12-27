"""End-to-end verification only on a fresh disposable Compose project."""
import hashlib
import json
import os
import secrets
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import psycopg
from session_stack import call
from sqlalchemy import create_engine

from services.api.delivery import LocalCapture, cipher, deliver_one


def main():
    if os.getenv("POSTGRES_DB") != "hunter_registration_test":
        raise RuntimeError("Disposable stack only")
    db = os.environ["POSTGRES_DB"]
    with psycopg.connect(host="postgres", dbname=db, user="hunter_local",
                         password=os.environ["POSTGRES_PASSWORD"], autocommit=True) as admin:
        sql = admin.execute
        email = str(uuid4()) + "@example.com"
        password = secrets.token_urlsafe(32)
        account = {"email": email, "password": password, "full_name": "Example"}
        call("register", 202, account)
        call("login", 401, {"email": email, "password": password})
        call("me", 401)
        uid = sql("SELECT id FROM app.users WHERE email=%s", (email,)).fetchone()[0]
        assert sql("SELECT status FROM app.users WHERE id=%s", (uid,)).fetchone() == ("pending",)
        row = sql("""SELECT v.token_digest,o.payload FROM app.email_verifications v
            JOIN app.email_outbox o ON o.verification_id=v.id WHERE v.user_id=%s""", (uid,)).fetchone()
        payload = json.loads(cipher().decrypt(row[1]))
        token = payload["token"]
        assert payload["email"] == email and hashlib.sha256(token.encode()).digest() == row[0]
        assert token.encode() not in row[1]
        assert call("verification/resend", 202, {"email": "missing@example.com"}) == call(
            "verification/resend", 202, {"email": email})
        call("verification/confirm", 400, {"token": token})
        row = sql("""SELECT v.token_digest,o.payload FROM app.email_verifications v
            JOIN app.email_outbox o ON o.verification_id=v.id
            WHERE v.user_id=%s AND v.revoked_at IS NULL""", (uid,)).fetchone()
        token = json.loads(cipher().decrypt(row[1]))["token"]
        # A leased delivery is retried without exposing provider errors.
        from sqlalchemy import URL
        engine = create_engine(URL.create("postgresql+psycopg", username="hunter_mailer",
            password=os.environ["MAILER_DB_PASSWORD"], host="postgres", database=db),
            hide_parameters=True)
        class Failure:
            def send(self, *args):
                raise RuntimeError("provider failure")
        assert deliver_one(engine, Failure())
        sql("UPDATE app.email_outbox SET next_attempt_at=now() WHERE delivered_at IS NULL AND discarded_at IS NULL")
        with tempfile.TemporaryDirectory() as directory:
            assert deliver_one(engine, LocalCapture(directory))
            files = list(Path(directory).glob("*.enc"))
            assert len(files) == 1
            captured = files[0].read_bytes()
            assert token.encode() not in captured
            assert json.loads(cipher().decrypt(captured))["token"] == token
        engine.dispose()
        def confirm():
            try:
                call("verification/confirm", 200, {"token": token})
                return True
            except AssertionError as exc:
                if "got 400" not in str(exc):
                    raise
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(lambda _: confirm(), range(2))) == [False, True]
        session, csrf = call("login", 200, {"email": email, "password": password})
        call("me", 200, token=session)
        call("logout", 200, token=session, marker=csrf)
        call("me", 401, token=session)
        # Expiry and account restriction cannot activate an account.
        second = str(uuid4()) + "@example.com"
        call("register", 202, account | {"email": second})
        uid2 = sql("SELECT id FROM app.users WHERE email=%s", (second,)).fetchone()[0]
        v = sql("""SELECT v.id,o.payload FROM app.email_verifications v JOIN app.email_outbox o
            ON o.verification_id=v.id WHERE v.user_id=%s""", (uid2,)).fetchone()
        token2 = json.loads(cipher().decrypt(v[1]))["token"]
        sql("UPDATE app.email_verifications SET created_at=now()-interval '2 hours', expires_at=now()-interval '1 hour' WHERE id=%s", (v[0],))
        call("verification/confirm", 400, {"token": token2})
        sql("UPDATE app.users SET status='suspended' WHERE id=%s", (uid2,))
        sql("UPDATE app.users SET status='pending' WHERE id=%s", (uid2,))
        call("verification/confirm", 400, {"token": token2})
        for _ in range(2):
            call("verification/resend", 202, {"email": second})
        call("verification/resend", 429, {"email": second})
        third = str(uuid4()) + "@example.com"
        call("register", 202, account | {"email": third})
        uid3 = sql("SELECT id FROM app.users WHERE email=%s", (third,)).fetchone()[0]
        digest3 = sql("SELECT token_digest FROM app.email_verifications WHERE user_id=%s", (uid3,)).fetchone()[0]
        sql("UPDATE app.users SET status='disabled' WHERE id=%s", (uid3,))
        assert sql("SELECT app.confirm_verification(%s,gen_random_uuid())", (digest3,)).fetchone() == (False,)
        assert sql("SELECT status FROM app.users WHERE id=%s", (uid3,)).fetchone() == ("disabled",)
        for role, password_key in (("hunter_app", "APP_DB_PASSWORD"), ("hunter_mailer", "MAILER_DB_PASSWORD")):
            with psycopg.connect(host="postgres", dbname=db, user=role, password=os.environ[password_key]) as conn:
                assert conn.execute("""SELECT has_table_privilege('app.email_verifications','SELECT'),
                    has_table_privilege('app.email_outbox','SELECT')""").fetchone() == (False, False)
                assert conn.execute("SELECT has_function_privilege('app.claim_email()','EXECUTE')").fetchone() == (role == "hunter_mailer",)
                assert conn.execute("SELECT has_function_privilege('app.confirm_verification(bytea,uuid)','EXECUTE')").fetchone() == (role == "hunter_app",)
        assert sql("""SELECT bool_and(relrowsecurity AND relforcerowsecurity) FROM pg_class
            WHERE oid IN ('app.email_verifications'::regclass,'app.email_outbox'::regclass)""").fetchone() == (True,)
        events = str(sql("SELECT event_type,outcome,metadata FROM audit.security_events").fetchall())
        assert all(secret not in events for secret in (token, token2, password, email))
    print("Verification, replay, expiry, concurrency, delivery and permission checks PASS")


if __name__ == "__main__":
    main()
