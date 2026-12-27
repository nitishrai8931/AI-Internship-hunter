"""End-to-end parsing on a disposable stack only."""
import os
import time
from uuid import uuid4

import psycopg
from resume_samples import text_docx, text_pdf
from resume_stack import request
from session_stack import call
from sqlalchemy import URL, create_engine

from services.api.resume_storage import LocalStorage
from services.api.resume_validate import DOCX, PDF
from services.api.resume_worker import ClamAV
from services.api.resume_worker import process_one as scan_one


def main():
    if os.environ.get("POSTGRES_DB") != "hunter_registration_test":
        raise RuntimeError("Disposable stack only")
    db = os.environ["POSTGRES_DB"]
    with psycopg.connect(host="postgres", dbname=db, user="hunter_local",
                          password=os.environ["POSTGRES_PASSWORD"], autocommit=True) as admin:
        sql = admin.execute
        accounts = [{"email": f"{uuid4()}@example.com", "password": uuid4().hex + "Aa1!",
                     "full_name": "Synthetic"} for _ in range(2)]
        identities = []
        for account in accounts:
            call("register", 202, account)
            sql("UPDATE app.users SET status='active' WHERE email=%s", (account["email"],))
            identities.append(call("login", 200, {k: account[k] for k in ("email", "password")}))
        (a, ca), (b, _) = identities
        _, pdf = request("POST", "", [201], a, ca, text_pdf(), PDF)
        _, docx = request("POST", "", [201], a, ca, text_docx(), DOCX)
        request("GET", "/" + pdf["id"], [404], b)
        request("GET", "/" + pdf["id"], [401])
        assert request("GET", "/" + pdf["id"], [200], a)[1]["parse_status"] == "not_ready"
        assert sql("SELECT count(*) FROM app.resume_parse_jobs").fetchone()[0] == 0
        with admin.transaction():
            sql("SET LOCAL ROLE hunter_parse")
            assert sql("SELECT * FROM app.claim_parse()").fetchone() is None
        url = URL.create("postgresql+psycopg", username="hunter_scan",
                         password=os.environ["SCAN_DB_PASSWORD"], host="postgres", database=db)
        engine = create_engine(url, hide_parameters=True)
        try:
            # Real ClamAV is required in hosted verification.
            scanner = ClamAV("clamav")
            assert scan_one(engine, LocalStorage(), scanner)
            assert scan_one(engine, LocalStorage(), scanner)
        finally:
            engine.dispose()
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            states = [request("GET", "/" + r["id"], [200], a)[1]["parse_status"]
                      for r in (pdf, docx)]
            if states == ["completed", "completed"]:
                break
            if any(x in ("failed", "unsupported") for x in states):
                raise AssertionError("Parsing did not complete")
            time.sleep(2)
        else:
            raise AssertionError("Parser timed out")
        rows = sql("""SELECT b.kind,b.page,b.paragraph,b.table_no,b.row_no,b.cell_no,
            length(b.content) FROM app.resume_text_blocks b ORDER BY b.kind,b.ordinal""").fetchall()
        assert any(r[0] == "text" and r[1] == 1 for r in rows)
        assert any(r[0] == "table_cell" and r[3:6] == (1, 1, 1) for r in rows)
        uid_b = sql("SELECT id FROM app.users WHERE email=%s", (accounts[1]["email"],)).fetchone()[0]
        with admin.transaction():
            sql("SET LOCAL ROLE hunter_app")
            sql("SELECT set_config('hunter.user_id',%s,true)", (str(uid_b),))
            assert sql("SELECT count(*) FROM app.resume_parse_jobs").fetchone()[0] == 0
        with admin.transaction():
            sql("SET LOCAL ROLE hunter_parse")
            assert sql("SELECT * FROM app.claim_parse()").fetchone() is None
            try:
                with admin.transaction():
                    sql("SELECT content FROM app.resume_text_blocks")
            except psycopg.errors.InsufficientPrivilege:
                pass
            else:
                raise AssertionError("API must not read private text blocks")
        with admin.transaction():
            try:
                with admin.transaction():
                    sql("SET LOCAL ROLE hunter_parse")
                    sql("SELECT content FROM app.resume_text_blocks")
            except psycopg.errors.InsufficientPrivilege:
                pass
            else:
                raise AssertionError("Worker must use restricted functions")
        # Simulate a crashed worker and exhausted lease in a rolled-back transaction.
        with admin.transaction():
            jid = sql("SELECT id FROM app.resume_parse_jobs ORDER BY created_at LIMIT 1").fetchone()[0]
            old = uuid4()
            sql("""UPDATE app.resume_parse_jobs SET status='running',attempts=2,lease_id=%s,
                lease_until=clock_timestamp()-interval '1 second',finished_at=NULL WHERE id=%s""",
                (old, jid))
            sql("SET LOCAL ROLE hunter_parse")
            job = sql("SELECT job,lease FROM app.claim_parse()").fetchone()
            assert job[0] == jid and job[1] != old
            assert not sql("SELECT app.finish_parse(%s,%s,'retry','[]'::jsonb,'timeout')",
                           (jid, old)).fetchone()[0]
            sql("RESET ROLE")
            sql("UPDATE app.resume_parse_jobs SET lease_until=clock_timestamp()-interval '1 second' WHERE id=%s",
                (jid,))
            sql("SET LOCAL ROLE hunter_parse")
            sql("SELECT * FROM app.claim_parse()").fetchall()
            sql("RESET ROLE")
            assert sql("SELECT status FROM app.resume_parse_jobs WHERE id=%s", (jid,)).fetchone()[0] == "failed"
            raise psycopg.Rollback()
    print("Private parsing, real scanning, references, isolation and lease recovery passed")


if __name__ == "__main__":
    main()
