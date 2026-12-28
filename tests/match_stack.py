"""Live matching verification on a disposable database and synthetic data."""
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from uuid import uuid4

import psycopg
from session_stack import COOKIE, ORIGIN, call
from sqlalchemy import URL, create_engine

from services.api.extract_worker import process_one


def request(method, path, status, token=None, csrf=None, body=None, origin=ORIGIN):
    headers = {"Origin": origin}
    if token:
        headers["Cookie"] = f"{COOKIE}={token}"
    if csrf:
        headers["X-Auth-CSRF"] = csrf
    if body is not None:
        headers["Content-Type"] = "application/json"
    conn = HTTPConnection("api", 8000, timeout=30)
    try:
        conn.request(method, "/api/v1/resumes" + path, body=body, headers=headers)
        res = conn.getresponse()
        raw = res.read()
        if res.status != status:
            known = {"Authentication temporarily unavailable", "Matching temporarily unavailable",
                     "Request forbidden", "Resume not found", "Match not found"}
            try:
                detail = json.loads(raw).get("detail")
            except (ValueError, AttributeError):
                detail = None
            reason = detail if isinstance(detail, str) and detail in known else "other"
            raise AssertionError(f"Expected {status}, got {res.status} ({reason})")
        assert res.getheader("Cache-Control") == "no-store"
        return json.loads(raw)
    finally:
        conn.close()


def main():
    db = os.environ.get("POSTGRES_DB")
    if db != "hunter_registration_test":
        raise RuntimeError("Disposable stack only")
    with psycopg.connect(host="postgres", dbname=db, user="hunter_local",
                          password=os.environ["POSTGRES_PASSWORD"], autocommit=True) as admin:
        sql = admin.execute
        identities, users, resumes = [], [], []
        for _ in range(2):
            account = {"email": f"{uuid4()}@example.com", "password": uuid4().hex + "Aa1!",
                       "full_name": "Synthetic"}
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
                    (pid, uid, "Skills\nPython, SQL\nEducation\nBachelor Mathematics\nProjects\nPython dashboard"))
            resumes.append(rid)
        url = URL.create("postgresql+psycopg", username="hunter_extract", password=os.environ["EXTRACT_DB_PASSWORD"],
                         host="postgres", database=db)
        engine = create_engine(url, hide_parameters=True)
        try:
            for _ in range(200):
                states = [sql("""SELECT j.status FROM app.resume_extraction_jobs j
                    JOIN app.resume_parse_jobs p ON p.id=j.parse_job_id
                    JOIN app.resume_versions v ON v.id=p.version_id WHERE v.resume_id=%s""", (r,)).fetchone()
                          for r in resumes]
                if all(s and s[0] == "completed" for s in states):
                    break
                process_one(engine)
                time.sleep(0.05)
            else:
                raise AssertionError("Extraction did not finish")
        finally:
            engine.dispose()
        (a, ca), (b, cb) = identities
        path = f"/{resumes[0]}"
        request("GET", path + "/internships", 401)
        request("GET", path + "/internships", 404, b)
        assert request("GET", path + "/internships", 200, a)["items"] == []
        payload = json.dumps({"job_description": "Required: Python, Rust\nEducation: bachelor\nProjects: Python"})
        request("GET", path + "/profile-draft", 401)
        request("GET", path + "/profile-draft", 404, b)
        assert request("GET", path + "/profile-draft", 200, a)["requires_review"]
        request("POST", path + "/matches", 403, a, None, payload)
        request("POST", path + "/matches", 403, a, ca, payload, "https://untrusted.example")
        request("POST", path + "/matches", 404, b, cb, payload)
        request("POST", path + "/matches", 422, a, ca, '{"job_description":"x"}')
        request("POST", path + "/matches", 422, a, ca, '{"job_description":"bad","role":"admin"}')
        request("POST", path + "/matches", 413, a, ca, "x" * 65001)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: request("POST", path + "/matches", 200, a, ca, payload), range(2)))
        assert results[0] == results[1]
        result = results[0]
        assert 0 <= result["result"]["score"] <= 100
        assert result["result"]["components"]["required_skills"]["score"] == 50
        mid = result["match_id"]
        suggestions = request("GET", path + f"/improvements?match_id={mid}", 200, a)["suggestions"]
        assert any(s["kind"] == "learn" and s["basis"] == "Rust" for s in suggestions)
        request("GET", path + f"/improvements?match_id={mid}", 404, b)
        request("GET", f"/{resumes[1]}/improvements?match_id={mid}", 404, b)
        with admin.transaction():
            sql("SET LOCAL ROLE hunter_app")
            sql("SELECT set_config('hunter.user_id',%s,true)", (str(users[1]),))
            assert sql("SELECT count(*) FROM app.resume_matches WHERE id=%s", (mid,)).fetchone()[0] == 0
        try:
            with admin.transaction():
                sql("SET LOCAL ROLE hunter_app")
                sql("SELECT set_config('hunter.user_id',%s,true)", (str(users[0]),))
                sql("UPDATE app.resume_matches SET result='{}' WHERE id=%s", (mid,))
        except psycopg.errors.InsufficientPrivilege:
            pass
        else:
            raise AssertionError("Runtime can update immutable results")
        foreign = sql("""SELECT d.id FROM app.candidate_drafts d
            WHERE d.user_id=%s LIMIT 1""", (users[1],)).fetchone()[0]
        try:
            with admin.transaction():
                sql("SET LOCAL ROLE hunter_app")
                sql("SELECT set_config('hunter.user_id',%s,true)", (str(users[0]),))
                sql("""INSERT INTO app.resume_matches(draft_id,user_id,algorithm_version,input_digest,result)
                    VALUES(%s,%s,'1',%s,'{}')""", (foreign, users[0], uuid4().bytes * 2))
        except psycopg.errors.ForeignKeyViolation:
            pass
        else:
            raise AssertionError("Cross-owner draft reference accepted")
        assert "Python dashboard" not in json.dumps(result)
        for _ in range(20):
            conn = HTTPConnection("api", 8000, timeout=30)
            conn.request("POST", "/api/v1/resumes" + path + "/matches", payload,
                         {"Origin": ORIGIN, "Cookie": f"{COOKIE}={a}", "X-Auth-CSRF": ca,
                          "Content-Type": "application/json"})
            response = conn.getresponse()
            status = response.status
            response.read()
            conn.close()
            if status == 429:
                break
            assert status == 200
        else:
            raise AssertionError("Rate limit not enforced")
        print("Matching ownership, CSRF, evidence, idempotency, rate limiting and permissions verified.")


if __name__ == "__main__":
    main()
