-- Synthetic migration rehearsal data. Run only in a restored isolated database.
DO $fixture$
DECLARE u uuid:=gen_random_uuid(); r uuid:=gen_random_uuid(); v uuid:=gen_random_uuid(); p uuid:=gen_random_uuid();
BEGIN
    INSERT INTO app.users(id,email,password_hash,status,email_verified_at)
        VALUES(u,'synthetic-rehearsal@example.invalid','synthetic-nonlogin','active',now());
    INSERT INTO app.resumes(id,user_id) VALUES(r,u);
    INSERT INTO app.resume_versions(id,resume_id,user_id,object_key,sha256,byte_size,media_type,status)
        VALUES(v,r,u,gen_random_uuid(),decode(repeat('01',32),'hex'),100,'application/pdf','clean');
    INSERT INTO app.resume_parse_jobs(id,version_id,user_id,status,finished_at) VALUES(p,v,u,'completed',now());
    INSERT INTO app.resume_text_blocks(job_id,user_id,ordinal,kind,content,page)
        VALUES(p,u,1,'text',E'Skills\nPython, SQL\nEducation\nBSc Mathematics',1);
END $fixture$;
