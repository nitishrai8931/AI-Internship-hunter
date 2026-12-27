"""Integration checks on a disposable Compose database with synthetic text only."""
import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb
from resume_stack import request
from session_stack import call
from sqlalchemy import URL, create_engine

from services.api.extract_worker import process_one


def main():
    db = os.environ.get("POSTGRES_DB")
    if db != "hunter_registration_test":
        raise RuntimeError("Disposable stack only")
    with psycopg.connect(host="postgres", dbname=db, user="hunter_local",
                          password=os.environ["POSTGRES_PASSWORD"], autocommit=True) as admin:
        sql = admin.execute
        accounts = [{"email": f"{uuid4()}@example.com", "password": uuid4().hex + "Aa1!",
                     "full_name": "Synthetic"} for _ in range(2)]
        identities, users, resumes = [], [], []
        for account in accounts:
            call("register", 202, account)
            uid = sql("UPDATE app.users SET status='active' WHERE email=%s RETURNING id",
                      (account["email"],)).fetchone()[0]
            identities.append(call("login", 200, {k: account[k] for k in ("email", "password")}))
            users.append(uid)
            rid, vid, pid = uuid4(), uuid4(), uuid4()
            with admin.transaction():
                sql("INSERT INTO app.resumes(id,user_id) VALUES(%s,%s)", (rid, uid))
                sql("""INSERT INTO app.resume_versions(id,resume_id,user_id,object_key,sha256,byte_size,media_type,status)
                    VALUES(%s,%s,%s,%s,%s,100,'application/pdf','clean')""",
                    (vid, rid, uid, uuid4(), uuid4().bytes * 2))
                sql("INSERT INTO app.resume_parse_jobs(id,version_id,user_id,status,finished_at) "
                    "VALUES(%s,%s,%s,'completed',now())", (pid, vid, uid))
                sql("""INSERT INTO app.resume_text_blocks(job_id,user_id,ordinal,kind,content,page)
                    VALUES(%s,%s,1,'text',%s,1)""",
                    (pid, uid, "Skills\nPython, SQL\nEducation\nBSc Mathematics\nProjects\nWeather dashboard"))
            resumes.append(rid)
        (a, _), (b, _) = identities
        request("GET", f"/{resumes[0]}/extraction", [401])
        request("GET", f"/{resumes[0]}/extraction", [404], b)
        request("GET", f"/{resumes[0]}/draft", [404], b)
        assert request("GET", f"/{resumes[0]}/extraction", [200], a)[1]["status"] == "pending"
        with admin.transaction():
            sql("SET LOCAL ROLE hunter_app")
            sql("SELECT set_config('hunter.user_id',%s,true)", (str(users[0]),))
            assert sql("SELECT count(*) FROM app.resume_extraction_jobs WHERE user_id=%s",
                       (users[1],)).fetchone()[0] == 0
        for statement in ("SELECT * FROM app.resume_text_blocks", "SELECT * FROM app.claim_extract()",
                          "INSERT INTO app.candidate_drafts DEFAULT VALUES"):
            try:
                with admin.transaction():
                    sql("SET LOCAL ROLE hunter_app")
                    sql(statement)
            except psycopg.errors.InsufficientPrivilege:
                pass
            else:
                raise AssertionError("Unexpected runtime privilege")
        with admin.transaction():
            sql("SET LOCAL ROLE hunter_extract")
            job, lease, sources = sql("SELECT * FROM app.claim_extract()").fetchone()
        with admin.transaction():
            sql("SET LOCAL ROLE hunter_extract")
            bad = {"claims": [{"category": "education", "value": "Invented", "block_id": sources[0]["id"],
                                "start": 0, "end": 8}], "uncertain": []}
            try:
                with admin.transaction():
                    sql("SELECT app.finish_extract(%s,%s,'completed',%s)", (job, lease, Jsonb(bad)))
            except psycopg.errors.RaiseException:
                pass
            else:
                raise AssertionError("Unsupported evidence accepted")
        sql("UPDATE app.resume_extraction_jobs SET lease_until=now()-interval '1 second' WHERE id=%s", (job,))
        with admin.transaction():
            sql("SET LOCAL ROLE hunter_extract")
            assert not sql("SELECT app.finish_extract(%s,%s,'retry','{}')", (job, lease)).fetchone()[0]
        url = URL.create("postgresql+psycopg", username="hunter_extract", password=os.environ["EXTRACT_DB_PASSWORD"],
                         host="postgres", database=db)
        engine = create_engine(url, hide_parameters=True)
        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                assert all(pool.map(lambda _: process_one(engine), range(2)))
            assert not process_one(engine)
        finally:
            engine.dispose()
        for i, token in enumerate((a, b)):
            assert request("GET", f"/{resumes[i]}/extraction", [200], token)[1]["status"] == "completed"
            draft = request("GET", f"/{resumes[i]}/draft", [200], token)[1]
            assert draft["requires_review"] and "certifications" in draft["missing"]
            assert {c["value"] for c in draft["claims"]} == {"Python", "SQL", "BSc Mathematics", "Weather dashboard"}
            assert all(c["evidence"]["page"] == 1 for c in draft["claims"])
        request("GET", f"/{resumes[0]}/draft", [404], b)
        # Exhaust retries on a separate synthetic parse job.
        rid, vid, pid = uuid4(), uuid4(), uuid4()
        with admin.transaction():
            sql("INSERT INTO app.resumes(id,user_id) VALUES(%s,%s)", (rid, users[0]))
            sql("""INSERT INTO app.resume_versions(id,resume_id,user_id,object_key,sha256,byte_size,media_type,status)
                VALUES(%s,%s,%s,%s,%s,100,'application/pdf','clean')""",
                (vid, rid, users[0], uuid4(), uuid4().bytes * 2))
            sql("INSERT INTO app.resume_parse_jobs(id,version_id,user_id,status,finished_at) "
                "VALUES(%s,%s,%s,'completed',now())", (pid, vid, users[0]))
        for attempt in range(3):
            with admin.transaction():
                sql("SET LOCAL ROLE hunter_extract")
                retry_job, retry_lease, _ = sql("SELECT * FROM app.claim_extract()").fetchone()
                assert sql("SELECT app.finish_extract(%s,%s,'retry','{}')", (retry_job, retry_lease)).fetchone()[0]
            sql("UPDATE app.resume_extraction_jobs SET next_attempt_at=now() WHERE id=%s", (retry_job,))
        assert sql("SELECT status,attempts FROM app.resume_extraction_jobs WHERE id=%s", (retry_job,)).fetchone() == ("failed", 3)
        assert request("GET", f"/{rid}/extraction", [200], a)[1]["status"] == "failed"
        target = sql("""SELECT j.id FROM app.resume_extraction_jobs j
            JOIN app.resume_parse_jobs p ON p.id=j.parse_job_id AND p.user_id=j.user_id
            JOIN app.resume_versions v ON v.id=p.version_id AND v.user_id=p.user_id
            WHERE v.resume_id=%s AND j.user_id=%s""", (resumes[0], users[0])).fetchone()[0]
        assert sql("SELECT status FROM app.resume_extraction_jobs WHERE id=%s", (target,)).fetchone()[0] == "completed"
        with admin.transaction(force_rollback=True):
            sql("DELETE FROM app.resume_text_blocks WHERE user_id=%s", (users[0],))
            assert sql("SELECT count(*) FROM app.candidate_drafts WHERE user_id=%s", (users[0],)).fetchone()[0] == 0
            assert sql("SELECT status FROM app.resume_extraction_jobs WHERE id=%s", (target,)).fetchone()[0] == "expired"
        print("Extraction ownership, evidence, concurrent claims, lease recovery and retention verified.")


if __name__ == "__main__":
    main()
