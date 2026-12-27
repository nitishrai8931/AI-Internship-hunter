"""Email verification and encrypted delivery outbox."""
import sqlalchemy as sa
from alembic import op

revision = "0006_email_verification"
down_revision = "0005_auth_hardening"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "email_verifications",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("app.users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_digest", sa.LargeBinary(), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("octet_length(token_digest)=32", name="digest"),
        sa.CheckConstraint("expires_at > created_at", name="expiry"),
        sa.CheckConstraint("consumed_at IS NULL OR revoked_at IS NULL", name="single_use"),
        schema="app",
    )
    op.create_index("ix_email_verifications_user_id", "email_verifications", ["user_id"], schema="app")
    op.create_table(
        "email_outbox",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("verification_id", sa.Uuid(), sa.ForeignKey("app.email_verifications.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("payload", sa.LargeBinary()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("lease_id", sa.Uuid()),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
        sa.Column("discarded_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("attempts BETWEEN 0 AND 5", name="attempts"),
        sa.CheckConstraint("expires_at > created_at", name="expiry"),
        sa.CheckConstraint("payload IS NOT NULL OR delivered_at IS NOT NULL OR discarded_at IS NOT NULL", name="payload"),
        schema="app",
    )
    op.create_index("ix_email_outbox_ready", "email_outbox", ["next_attempt_at"], schema="app",
                    postgresql_where=sa.text("delivered_at IS NULL AND discarded_at IS NULL"))
    for table in ("email_verifications", "email_outbox"):
        op.execute(f"ALTER TABLE app.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE app.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY owner_operations ON app.{table} TO hunter_owner USING (true) WITH CHECK (true)")
    op.execute("GRANT USAGE ON SCHEMA app TO hunter_mailer")
    subject = "id=nullif(current_setting('hunter.verify_user',true),'')::uuid"
    email = "email_normalized=current_setting('hunter.verify_email',true)"
    op.execute(f"""
        CREATE POLICY verification_read ON app.users FOR SELECT TO hunter_owner USING ({subject} OR {email});
        CREATE POLICY verification_update ON app.users FOR UPDATE TO hunter_owner
            USING ({subject}) WITH CHECK ({subject});
        CREATE POLICY verification_audit ON audit.security_events FOR INSERT TO hunter_owner
            WITH CHECK (event_type='email_verification' AND
                user_id=nullif(current_setting('hunter.verify_user',true),'')::uuid);
    """)
    op.execute("""
        CREATE FUNCTION app.queue_verification(candidate uuid, digest bytea, encrypted bytea)
        RETURNS void LANGUAGE plpgsql SET search_path=pg_catalog,pg_temp AS $fn$
        DECLARE vid uuid; deadline timestamptz := clock_timestamp()+interval '1 hour';
        BEGIN
            IF digest IS NULL OR octet_length(digest)<>32 OR encrypted IS NULL
               OR octet_length(encrypted) NOT BETWEEN 32 AND 8192 THEN
                RAISE EXCEPTION 'Invalid verification payload';
            END IF;
            UPDATE app.email_verifications SET revoked_at=clock_timestamp()
            WHERE user_id=candidate AND consumed_at IS NULL AND revoked_at IS NULL;
            UPDATE app.email_outbox SET discarded_at=clock_timestamp(),payload=NULL,
                lease_id=NULL,lease_until=NULL WHERE delivered_at IS NULL AND discarded_at IS NULL
                AND verification_id IN (SELECT id FROM app.email_verifications WHERE user_id=candidate);
            INSERT INTO app.email_verifications(user_id,token_digest,expires_at)
                VALUES(candidate,digest,deadline) RETURNING id INTO vid;
            INSERT INTO app.email_outbox(verification_id,payload,expires_at) VALUES(vid,encrypted,deadline);
        END $fn$;
        REVOKE ALL ON FUNCTION app.queue_verification(uuid,bytea,bytea) FROM PUBLIC;
    """)
    op.execute("""
        CREATE FUNCTION app.register_with_verification(address text, password_digest text, full_name text,
            req uuid, digest bytea, encrypted bytea)
        RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp
        SET row_security=on AS $fn$
        DECLARE candidate uuid := gen_random_uuid(); previous_actor text := current_setting('hunter.user_id',true);
        BEGIN
            IF password_digest IS NULL OR left(password_digest,10)<>'$argon2id$'
               OR length(password_digest)>256 THEN RAISE EXCEPTION 'Invalid registration digest'; END IF;
            PERFORM set_config('hunter.user_id',candidate::text,true);
            INSERT INTO app.users(id,email,password_hash) VALUES(candidate,address,password_digest)
            ON CONFLICT DO NOTHING;
            IF FOUND THEN
                INSERT INTO app.user_profiles(user_id,full_name) VALUES(candidate,full_name);
                PERFORM app.queue_verification(candidate,digest,encrypted);
                INSERT INTO audit.security_events(user_id,event_type,outcome,request_id)
                    VALUES(candidate,'registration','success',req);
            ELSE
                PERFORM set_config('hunter.user_id','',true);
                INSERT INTO audit.security_events(event_type,outcome,request_id,metadata)
                    VALUES('registration','denied',req,jsonb_build_object('reason_code','duplicate'));
            END IF;
            PERFORM set_config('hunter.user_id',coalesce(previous_actor,''),true);
        EXCEPTION WHEN integrity_constraint_violation OR data_exception THEN
            RAISE EXCEPTION 'Registration integrity failure';
        END $fn$;
    """)
    op.execute("""
        CREATE FUNCTION app.resend_verification(address text, digest bytea, encrypted bytea, req uuid)
        RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp
        SET row_security=on AS $fn$
        DECLARE candidate uuid; state text;
        BEGIN
            PERFORM set_config('hunter.verify_email',address,true);
            SELECT id INTO candidate FROM app.users WHERE email_normalized=address;
            PERFORM set_config('hunter.verify_email','',true);
            IF candidate IS NULL THEN RETURN; END IF;
            PERFORM set_config('hunter.verify_user',candidate::text,true);
            SELECT status INTO state FROM app.users WHERE id=candidate FOR UPDATE;
            IF state='pending' THEN
                PERFORM app.queue_verification(candidate,digest,encrypted);
                INSERT INTO audit.security_events(user_id,event_type,outcome,request_id,metadata)
                    VALUES(candidate,'email_verification','success',req,jsonb_build_object('reason_code','resent'));
            END IF;
            PERFORM set_config('hunter.verify_user','',true);
        END $fn$;
    """)
    op.execute("""
        CREATE FUNCTION app.confirm_verification(digest bytea, req uuid)
        RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp
        SET row_security=on AS $fn$
        DECLARE candidate uuid; state text; vid uuid;
        BEGIN
            IF digest IS NULL OR octet_length(digest)<>32 THEN RETURN false; END IF;
            SELECT user_id INTO candidate FROM app.email_verifications WHERE token_digest=digest;
            IF candidate IS NULL THEN RETURN false; END IF;
            PERFORM set_config('hunter.verify_user',candidate::text,true);
            SELECT status INTO state FROM app.users WHERE id=candidate FOR UPDATE;
            IF state IS DISTINCT FROM 'pending' THEN
                PERFORM set_config('hunter.verify_user','',true); RETURN false;
            END IF;
            UPDATE app.email_verifications SET consumed_at=clock_timestamp()
            WHERE token_digest=digest AND user_id=candidate AND consumed_at IS NULL
                AND revoked_at IS NULL AND expires_at>clock_timestamp() RETURNING id INTO vid;
            IF NOT FOUND THEN
                PERFORM set_config('hunter.verify_user','',true); RETURN false;
            END IF;
            UPDATE app.users SET status='active',email_verified_at=clock_timestamp() WHERE id=candidate;
            UPDATE app.email_outbox SET discarded_at=clock_timestamp(),payload=NULL,
                lease_id=NULL,lease_until=NULL WHERE verification_id=vid AND delivered_at IS NULL
                AND discarded_at IS NULL;
            INSERT INTO audit.security_events(user_id,event_type,outcome,request_id,metadata)
                VALUES(candidate,'email_verification','success',req,jsonb_build_object('reason_code','confirmed'));
            PERFORM set_config('hunter.verify_user','',true);
            RETURN true;
        END $fn$;
    """)
    op.execute("""
        CREATE FUNCTION app.cancel_verification() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp SET row_security=on AS $fn$
        BEGIN
            UPDATE app.email_verifications SET revoked_at=clock_timestamp()
            WHERE user_id=NEW.id AND consumed_at IS NULL AND revoked_at IS NULL;
            UPDATE app.email_outbox SET discarded_at=clock_timestamp(),payload=NULL,
                lease_id=NULL,lease_until=NULL WHERE delivered_at IS NULL AND discarded_at IS NULL
                AND verification_id IN (SELECT id FROM app.email_verifications WHERE user_id=NEW.id);
            RETURN NEW;
        END $fn$;
        REVOKE ALL ON FUNCTION app.cancel_verification() FROM PUBLIC;
        CREATE TRIGGER cancel_verification AFTER UPDATE OF status ON app.users FOR EACH ROW
            WHEN (NEW.status IN ('suspended','disabled')) EXECUTE FUNCTION app.cancel_verification();
    """)
    op.execute("""
        CREATE FUNCTION app.claim_email()
        RETURNS TABLE(message_id uuid, lease uuid, encrypted bytea)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp SET row_security=on AS $fn$
        DECLARE item uuid; lid uuid := gen_random_uuid();
        BEGIN
            UPDATE app.email_outbox SET discarded_at=clock_timestamp(),payload=NULL,
                lease_id=NULL,lease_until=NULL WHERE delivered_at IS NULL AND discarded_at IS NULL
                AND (expires_at<=clock_timestamp() OR
                    (attempts>=5 AND (lease_until IS NULL OR lease_until<=clock_timestamp())));
            SELECT id INTO item FROM app.email_outbox WHERE delivered_at IS NULL AND discarded_at IS NULL
                AND attempts<5 AND next_attempt_at<=clock_timestamp()
                AND (lease_until IS NULL OR lease_until<=clock_timestamp())
            ORDER BY created_at,id FOR UPDATE SKIP LOCKED LIMIT 1;
            IF item IS NULL THEN RETURN; END IF;
            RETURN QUERY UPDATE app.email_outbox SET lease_id=lid,lease_until=clock_timestamp()+interval '60 seconds',
                attempts=attempts+1 WHERE id=item RETURNING id,lease_id,payload;
        END $fn$;
        CREATE FUNCTION app.finish_email(message uuid, lease uuid, sent boolean)
        RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp
        SET row_security=on AS $fn$
        BEGIN
            UPDATE app.email_outbox SET
                delivered_at=CASE WHEN sent THEN clock_timestamp() END,
                discarded_at=CASE WHEN NOT sent AND attempts>=5 THEN clock_timestamp() END,
                payload=CASE WHEN sent OR attempts>=5 THEN NULL ELSE payload END,
                next_attempt_at=clock_timestamp()+make_interval(secs=>least(300,attempts*30)),
                lease_id=NULL,lease_until=NULL
            WHERE id=message AND lease_id=lease AND lease_until>clock_timestamp()
                AND delivered_at IS NULL AND discarded_at IS NULL;
            RETURN FOUND;
        END $fn$;
    """)
    for signature, role in (
        ("app.register_with_verification(text,text,text,uuid,bytea,bytea)", "hunter_app"),
        ("app.resend_verification(text,bytea,bytea,uuid)", "hunter_app"),
        ("app.confirm_verification(bytea,uuid)", "hunter_app"),
        ("app.claim_email()", "hunter_mailer"),
        ("app.finish_email(uuid,uuid,boolean)", "hunter_mailer"),
    ):
        op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO {role}")
    op.execute("REVOKE EXECUTE ON FUNCTION app.register_candidate(text,text,text,uuid) FROM hunter_app")


def downgrade():
    raise RuntimeError("Forward-only migration. Restore a verified backup for recovery.")