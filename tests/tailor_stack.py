"""Isolated synthetic tailoring integration."""
import os
from uuid import uuid4

import psycopg
from sqlalchemy import URL, create_engine

from services.api.extract_worker import process_one


def main():
    import json
    from http.client import HTTPConnection

    from session_stack import COOKIE, ORIGIN, call

    def req(method, path, expected, token=None, csrf=None, body=None):
        h={"Origin": ORIGIN}
        if token: h["Cookie"]=f"{COOKIE}={token}"
        if csrf: h["X-Auth-CSRF"]=csrf
        if body is not None: h["Content-Type"]="application/json"
        c=HTTPConnection("api",8000,timeout=30)
        try:
            c.request(method,"/api/v1"+path,json.dumps(body) if body is not None else None,h)
            r=c.getresponse(); data=r.read()
            assert r.status==expected, f"{method}: {r.status} expected {expected}"
            assert r.getheader("Cache-Control")=="no-store"
            return json.loads(data)
        finally: c.close()

    db=os.environ["POSTGRES_DB"]
    assert db=="hunter_registration_test"
    with psycopg.connect(host="postgres",dbname=db,user="hunter_local",
                         password=os.environ["POSTGRES_PASSWORD"],autocommit=True) as conn:
        sql=conn.execute; accounts=[]; resumes=[]
        for _ in range(2):
            account={"email":f"{uuid4()}@example.com","password":uuid4().hex+"Aa1!","full_name":"Synthetic"}
            call("register",202,account)
            uid=sql("UPDATE app.users SET status='active' WHERE email=%s RETURNING id",(account["email"],)).fetchone()[0]
            accounts.append(call("login",200,{k:account[k] for k in ("email","password")}))
            rid,vid,pid=uuid4(),uuid4(),uuid4()
            with conn.transaction():
                sql("INSERT INTO app.resumes(id,user_id) VALUES(%s,%s)",(rid,uid))
                sql("""INSERT INTO app.resume_versions(id,resume_id,user_id,object_key,sha256,byte_size,media_type,status)
                    VALUES(%s,%s,%s,%s,%s,100,'application/pdf','clean')""",(vid,rid,uid,uuid4(),uuid4().bytes*2))
                sql("INSERT INTO app.resume_parse_jobs(id,version_id,user_id,status,finished_at) VALUES(%s,%s,%s,'completed',now())",(pid,vid,uid))
                sql("INSERT INTO app.resume_text_blocks(job_id,user_id,ordinal,kind,content,page) VALUES(%s,%s,1,'text',%s,1)",
                    (pid,uid,"Skills\nPython, SQL\nEducation\nBachelor mathematics\nProjects\nPython dashboard"))
            resumes.append(rid)
        engine=create_engine(URL.create("postgresql+psycopg",username="hunter_extract",
            password=os.environ["EXTRACT_DB_PASSWORD"],host="postgres",database=db),hide_parameters=True)
        try:
            assert process_one(engine) and process_one(engine)
        finally: engine.dispose()
        (a,ca),(b,cb)=accounts
        mids=[req("POST",f"/resumes/{rid}/matches",200,t,c,{"job_description":"Required: Python, Rust\nEducation: bachelor"})["match_id"]
              for rid,t,c in ((resumes[0],a,ca),(resumes[1],b,cb))]
        path=f"/resumes/{resumes[0]}/tailored-drafts"; body={"match_id":mids[0]}
        req("POST",path,401,body=body)
        req("POST",path,403,a,body=body)
        req("POST",path,404,b,cb,body)
        req("POST",path,404,a,ca,{"match_id":mids[1]})
        d=req("POST",path,200,a,ca,body)
        assert req("POST",path,200,a,ca,body)==d
        base="/tailored-drafts/"+d["draft_id"]; ver=base+"/versions/"+d["version_id"]
        req("GET",base,404,b)
        doc=req("GET",ver,200,a)["document"]
        assert doc["summary"] and doc["quality"]["unsupported_claims"]==0
        ids=[f["id"] for group in doc["sections"].values() for f in group]
        req("GET",ver+"/comparison",200,a)
        assert req("GET",ver+"/quality",200,a)==doc["quality"]
        req("POST",base+"/versions",422,a,ca,{"claim_ids":[str(uuid4())]})
        v=req("POST",base+"/versions",200,a,ca,{"claim_ids":ids[:1]})
        assert v["version"]==2
        assert req("POST",base+"/versions",200,a,ca,{"claim_ids":ids[:1]})==v
        approval=base+"/versions/"+v["version_id"]+"/approve"
        req("POST",approval,403,a)
        req("POST",approval,404,b,cb)
        assert req("POST",approval,200,a,ca)["approved"]
        from application_stack import check
        check(req,sql,resumes,d,ids,a,ca,b,cb)
        req("DELETE",base,404,b,cb)
        req("DELETE",base,200,a,ca)
        assert sql("SELECT count(*) FROM app.application_history").fetchone()[0]==0
        req("GET",base,404,a)
        assert sql("SELECT count(*) FROM app.resumes WHERE id=%s",(resumes[0],)).fetchone()[0]==1
        print("Tailoring evidence, versioning, approval, isolation and deletion verified.")

if __name__=="__main__": main()
