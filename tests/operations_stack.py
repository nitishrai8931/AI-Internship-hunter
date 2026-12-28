"""Isolated retention, suspension and role regression tests."""

import os
from time import perf_counter

from sqlalchemy import URL, create_engine, text

assert os.environ["POSTGRES_DB"] == "hunter_registration_test"
db = create_engine(
    URL.create(
        "postgresql+psycopg",
        username="hunter_local",
        host="postgres",
        password=os.environ["POSTGRES_PASSWORD"],
        database=os.environ["POSTGRES_DB"],
    ),
    hide_parameters=True,
)
with db.connect() as conn:
    sql = conn.exec_driver_sql
    assert sql("""SELECT count(*)=1 AND bool_and(roleid='hunter_schedule'::regrole AND NOT admin_option
        AND NOT inherit_option AND set_option) FROM pg_auth_members WHERE member='hunter_scheduler'::regrole""").scalar()
    for role in ("hunter_schedule", "hunter_scheduler"):
        assert not conn.scalar(
            text("""SELECT rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR
          has_table_privilege(:r,'app.resume_text_blocks','SELECT') OR
          has_table_privilege(:r,'app.discovery_settings','SELECT') OR
          oid=(SELECT datdba FROM pg_database WHERE datname=current_database())
          FROM pg_roles WHERE rolname=:r"""),
            {"r": role},
        )
    sql("""INSERT INTO app.discovery_settings SELECT gen_random_uuid(),u.id,'search','{}',NULL,NULL,now()-interval '1 day'
        FROM (SELECT id FROM app.users WHERE status='active' LIMIT 1) u CROSS JOIN generate_series(1,12)""")
    sql("""INSERT INTO app.discovery_settings SELECT gen_random_uuid(),id,'preferences','{}',NULL,NULL,now()-interval '1 day'
        FROM app.users WHERE status='active' LIMIT 1""")
    sql("""INSERT INTO app.discovery_runs SELECT id,now()-interval '31 days',user_id,NULL,NULL,1,'done',0
        FROM app.discovery_settings WHERE expires>now() LIMIT 1""")
    active = sql(
        "SELECT count(*) FROM app.discovery_settings WHERE expires>now()"
    ).scalar()
    assert active > 0
    sql("""INSERT INTO app.job_attempts SELECT gen_random_uuid(),'synthetic',now()-interval '31 days',1,'failed',NULL
        FROM generate_series(1,101)""")
    sql("""INSERT INTO app.job_listings SELECT gen_random_uuid(),'synthetic','retention-test','expired',
        now()-interval '31 days','{"synthetic":true}'""")
    sql(
        "INSERT INTO app.job_attempts VALUES(gen_random_uuid(),'synthetic',clock_timestamp(),1,'failed',NULL)"
    )

    def clean():
        sql("SET LOCAL ROLE hunter_schedule")
        result = sql("SELECT app.discovery_maintain()").scalar()
        sql("RESET ROLE")
        return result

    start = perf_counter()
    a = clean()
    assert (
        a["settings_removed"],
        a["history_removed"],
        a["observations_removed"],
        a["expired_removed"],
    ) == (10, 1, 100, 0)
    sql(
        "INSERT INTO app.job_attempts VALUES(gen_random_uuid(),'synthetic',clock_timestamp(),1,'success',NULL)"
    )
    b = clean()
    assert (b["settings_removed"], b["observations_removed"], b["expired_removed"]) == (
        3,
        1,
        1,
    )
    assert clean()["settings_removed"] == 0
    print("Three maintenance ticks ms", round((perf_counter() - start) * 1000, 1))
    assert sql("SELECT count(*) FROM app.discovery_settings").scalar() == active
    sql(
        "UPDATE app.discovery_settings SET hours=1,due=now() WHERE id=(SELECT id FROM app.discovery_settings WHERE kind='search' LIMIT 1)"
    )
    token = sql("SELECT token FROM app.discovery_claim()").scalar()
    assert token
    sql(
        "UPDATE app.users SET status='suspended' WHERE id IN (SELECT user_id FROM app.discovery_runs WHERE state='running')"
    )
    assert conn.scalar(text("SELECT app.discovery_finish(:token,1)"), {"token": token})
    assert sql(
        "SELECT count(*) FROM app.discovery_runs WHERE state='cancelled'"
    ).scalar()
    conn.rollback()
print("Dedicated identity, retention, outage preservation and suspension passed")
