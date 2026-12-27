"""Isolated resume intake integration. Never run against the working database."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from uuid import uuid4

import psycopg
from resume_samples import docx, pdf
from session_stack import COOKIE, ORIGIN, PASSWORD, call
from sqlalchemy import URL, create_engine

from services.api.resume_storage import LocalStorage
from services.api.resume_validate import DOCX, PDF
from services.api.resume_worker import ClamAV, process_one


def request(method, path, expected, token=None, csrf=None, data=None, media=PDF, origin=ORIGIN):
    headers = {"Origin": origin}
    if token:
        headers["Cookie"] = f"{COOKIE}={token}"
    if csrf:
        headers["X-Auth-CSRF"] = csrf
    body = None
    if data is not None:
        boundary = "synthetic-boundary"
        headers["Content-Type"] = "multipart/form-data; boundary=" + boundary
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="../../test"'
                f'\r\nContent-Type: {media}\r\n\r\n').encode() + data + (
                    f"\r\n--{boundary}--\r\n").encode()
    conn = HTTPConnection("api", 8000, timeout=30)
    try:
        conn.request(method, "/api/v1/resumes" + path, body=body, headers=headers)
        res = conn.getresponse()
        raw = res.read()
        assert res.status in expected, f"{method}: expected {expected}, got {res.status}"
        assert res.getheader("Cache-Control") == "no-store"
        return res.status, json.loads(raw)
    finally:
        conn.close()


class TestScanner:
    __test__ = False

    def __init__(self, outcome="clean", unavailable=False):
        self.outcome, self.unavailable = outcome, unavailable

    def ping(self):
        if self.unavailable:
            raise OSError("Synthetic outage")

    def scan(self, data):
        if self.outcome == "retry":
            raise OSError("Synthetic timeout")
        return self.outcome


def main():
    if os.getenv("POSTGRES_DB") != "hunter_registration_test":
        raise RuntimeError("Disposable stack only")
    db = os.environ["POSTGRES_DB"]
    with psycopg.connect(host="postgres", dbname=db, user="hunter_local",
                          password=os.environ["POSTGRES_PASSWORD"], autocommit=True) as admin:
        sql = admin.execute
        accounts = [{"email": f"{uuid4()}@example.com", "password": PASSWORD,
                     "full_name": "Synthetic"} for _ in range(2)]
        identities = []
        for account in accounts:
            call("register", 202, account)
            sql("UPDATE app.users SET status='active' WHERE email=%s", (account["email"],))
            identities.append(call("login", 200, {k: account[k] for k in ("email", "password")}))
        (a, ca), (b, cb) = identities
        request("GET", "", [401])
        request("POST", "", [403], a, data=pdf())
        request("POST", "", [403], a, ca, pdf(), origin="https://example.org")
        request("POST", "", [422], a, ca, b"%PDF-invalid")
        request("POST", "", [422], a, ca, pdf(encrypted=True))
        request("POST", "", [422], a, ca, docx({"../bad.xml": b"<x/>"}), DOCX)
        request("POST", "", [422], a, ca, pdf(), "text/plain")
        document = pdf()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: request("POST", "", [201, 409], a, ca, document),
                                    range(2)))
        assert sorted(r[0] for r in results) == [201, 409]
        rid = next(r[1]["id"] for r in results if r[0] == 201)
        request("GET", "/" + rid, [404], b)
        assert request("GET", "/" + rid, [200], a)[1]["status"] == "quarantined"
        assert len(request("GET", "?limit=1&offset=0", [200], a)[1]["items"]) == 1
        _, second = request("POST", "", [201], b, cb, docx(), DOCX)
        request("POST", "", [413], a, ca, b"x" * (10 * 1024 * 1024 + 65537))
        for _ in range(3):
            request("POST", "", [422], a, ca, b"invalid")
        request("POST", "", [429], a, ca, b"invalid")
        url = URL.create("postgresql+psycopg", username="hunter_scan",
                         password=os.environ["SCAN_DB_PASSWORD"], host="postgres", database=db)
        engine = create_engine(url, hide_parameters=True)
        storage = LocalStorage()
        try:
            process_one(engine, storage, TestScanner(unavailable=True))
        except OSError:
            pass
        else:
            raise AssertionError("Scanner outage must fail closed")
        assert request("GET", "/" + rid, [200], a)[1]["status"] == "quarantined"
        assert process_one(engine, storage, TestScanner("retry"))
        scanner = ClamAV("clamav") if os.getenv("TEST_CLAMAV") == "1" else TestScanner()
        assert process_one(engine, storage, scanner)
        assert process_one(engine, storage, scanner)
        assert not process_one(engine, storage, scanner)
        assert request("GET", "/" + rid, [200], a)[1]["status"] == "clean"
        assert request("GET", "/" + second["id"], [200], b)[1]["status"] == "clean"
        if os.getenv("TEST_CLAMAV") == "1":
            # Standard harmless EICAR antivirus test signature, never logged.
            signature = b"X5O!P%@AP[4" + b"\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
            assert scanner.scan(signature) == "rejected"
        with admin.transaction():
            uid = sql("SELECT id FROM app.users WHERE email=%s", (accounts[0]["email"],)).fetchone()[0]
            sql("SET LOCAL ROLE hunter_app")
            sql("SELECT set_config('hunter.user_id',%s,true)", (str(uid),))
            assert sql("SELECT count(*) FROM app.resumes").fetchone()[0] == 1
            try:
                with admin.transaction():
                    sql("SELECT object_key FROM app.resume_versions")
            except psycopg.errors.InsufficientPrivilege:
                pass
            else:
                raise AssertionError("Object keys must be restricted")
        with admin.transaction():
            sql("SET LOCAL ROLE hunter_scan")
            try:
                with admin.transaction():
                    sql("SELECT * FROM app.users")
            except psycopg.errors.InsufficientPrivilege:
                pass
            else:
                raise AssertionError("Scanner must not read accounts")
        # Exercise the quota function in a rolled-back transaction.
        with admin.transaction():
            uid = sql("SELECT id FROM app.users WHERE email=%s", (accounts[0]["email"],)).fetchone()[0]
            sql("SET LOCAL ROLE hunter_app")
            sql("SELECT set_config('hunter.user_id',%s,true)", (str(uid),))
            for n in range(19):
                outcome = sql("SELECT app.create_resume(%s,%s,%s,%s,%s,%s)",
                              (uuid4(), uuid4(), uuid4(), n.to_bytes(32, "big"), 1, PDF)).fetchone()[0]
                assert outcome == "created"
            assert sql("SELECT app.create_resume(%s,%s,%s,%s,%s,%s)",
                       (uuid4(), uuid4(), uuid4(), b"z" * 32, 1, PDF)).fetchone()[0] == "quota"
            raise psycopg.Rollback()
        engine.dispose()
    print("Resume upload, isolation, concurrency, quarantine and scanner checks passed")


if __name__ == "__main__":
    main()
