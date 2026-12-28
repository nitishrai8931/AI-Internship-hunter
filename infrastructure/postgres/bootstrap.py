"""Provision the dedicated development database. Never run inside the API."""
import os
import sys

import psycopg
from psycopg import sql


def bootstrap():
    env = os.environ
    secrets = {
        "hunter_scheduler": env["SCHEDULER_DB_PASSWORD"],
        "hunter_extract": env["EXTRACT_DB_PASSWORD"],
        "hunter_parse": env["PARSE_DB_PASSWORD"],
        "hunter_scan": env["SCAN_DB_PASSWORD"],
        "hunter_mailer": env["MAILER_DB_PASSWORD"],
        "hunter_auth": env["AUTH_DB_PASSWORD"],
        "hunter_app": env["APP_DB_PASSWORD"],
        "hunter_migrator": env["MIGRATOR_DB_PASSWORD"],
    }
    if len({env["POSTGRES_PASSWORD"], *secrets.values()}) != len(secrets) + 1:
        raise ValueError("Database credentials must be independent")
    db = env["POSTGRES_DB"]
    host = env["POSTGRES_HOST"]
    with psycopg.connect(
        host=host, dbname=db, user="hunter_local",
        password=env["POSTGRES_PASSWORD"], connect_timeout=5
    ) as conn:
        execute = conn.execute
        execute("SET LOCAL search_path = pg_catalog")
        execute("SELECT pg_advisory_xact_lock(21001)")
        for name in ("hunter_owner", "hunter_ingest", "hunter_schedule", *secrets):
            role = sql.Identifier(name)
            existing = execute(
                "SELECT oid, shobj_description(oid, 'pg_authid') FROM pg_roles "
                "WHERE rolname = %s", (name,)
            ).fetchone()
            if existing and existing[1] != "AI Internship Hunter managed role":
                raise RuntimeError("Unmanaged role collision")
            if not existing:
                execute(sql.SQL("CREATE ROLE {}").format(role))
                execute(sql.SQL("COMMENT ON ROLE {} IS 'AI Internship Hunter managed role'")
                        .format(role))
            flags = sql.SQL("LOGIN") if name in secrets else sql.SQL("NOLOGIN")
            execute(sql.SQL(
                "ALTER ROLE {} {} NOSUPERUSER NOCREATEDB NOCREATEROLE "
                "NOREPLICATION NOBYPASSRLS NOINHERIT"
            ).format(role, flags))
            if name in secrets and not existing:
                verifier = conn.pgconn.encrypt_password(
                    secrets[name].encode(), name.encode(), b"scram-sha-256"
                )
                execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                    role, sql.Literal(verifier.decode())
                ))
        execute("GRANT hunter_owner TO hunter_migrator WITH INHERIT FALSE, SET TRUE")
        if execute(
            "SELECT 1 FROM pg_auth_members WHERE member IN "
            "('hunter_extract'::regrole,'hunter_parse'::regrole,'hunter_scan'::regrole,'hunter_mailer'::regrole,'hunter_auth'::regrole,'hunter_app'::regrole,'hunter_owner'::regrole,'hunter_migrator'::regrole) "
            "AND NOT (member='hunter_migrator'::regrole AND roleid='hunter_owner'::regrole)"
        ).fetchone():
            raise RuntimeError("Unexpected role membership")
        execute("GRANT hunter_schedule TO hunter_scheduler WITH INHERIT FALSE, SET TRUE")
        if execute("""
            SELECT 1 FROM pg_auth_members WHERE
              (member IN ('hunter_schedule'::regrole,'hunter_scheduler'::regrole)
               OR roleid IN ('hunter_schedule'::regrole,'hunter_scheduler'::regrole))
              AND NOT (member='hunter_scheduler'::regrole AND roleid='hunter_schedule'::regrole
                AND NOT admin_option AND NOT inherit_option AND set_option)
        """).fetchone():
            raise RuntimeError("Unexpected scheduler membership")
        database = sql.Identifier(db)
        execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(database))
        execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO hunter_app, hunter_auth, hunter_mailer, hunter_scan, hunter_parse, hunter_extract, hunter_scheduler, hunter_migrator")
                .format(database))
        execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        for name in ("app", "audit", "migrations"):
            schema = sql.Identifier(name)
            execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {} AUTHORIZATION hunter_owner")
                    .format(schema))
            if not execute(
                "SELECT 1 FROM pg_namespace WHERE nspname=%s "
                "AND nspowner='hunter_owner'::regrole", (name,)
            ).fetchone():
                raise RuntimeError("Unexpected schema owner")
            execute(sql.SQL("REVOKE ALL ON SCHEMA {} FROM PUBLIC").format(schema))
        execute("ALTER DEFAULT PRIVILEGES FOR ROLE hunter_owner "
                "REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC")
    for name, password in secrets.items():
        with psycopg.connect(host=host, dbname=db, user=name,
                             password=password, connect_timeout=5):
            pass


if __name__ == "__main__":
    try:
        bootstrap()
    except (psycopg.Error, ValueError, KeyError, RuntimeError) as exc:
        sys.exit(f"Database bootstrap failed ({type(exc).__name__}). Check roles and credentials.")
    print("Database role and schema bootstrap verified.")
