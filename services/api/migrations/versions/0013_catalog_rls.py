"""Enforce schema-wide RLS without assigning shared listings to users."""
from alembic import op

revision = "0013_catalog_rls"
down_revision = "0012_job_discovery_foundation"


def upgrade():
    for table in ("job_sources", "job_listings"):
        op.execute(f"""
            ALTER TABLE app.{table} ENABLE ROW LEVEL SECURITY;
            ALTER TABLE app.{table} FORCE ROW LEVEL SECURITY;
            CREATE POLICY catalog_read ON app.{table} FOR SELECT TO hunter_app USING (true);
            CREATE POLICY catalog_owner ON app.{table} TO hunter_owner
                USING (true) WITH CHECK (true);
        """)


def downgrade():
    for table in ("job_sources", "job_listings"):
        op.execute(f"""
            DROP POLICY catalog_read ON app.{table};
            DROP POLICY catalog_owner ON app.{table};
            ALTER TABLE app.{table} NO FORCE ROW LEVEL SECURITY;
            ALTER TABLE app.{table} DISABLE ROW LEVEL SECURITY;
        """)
