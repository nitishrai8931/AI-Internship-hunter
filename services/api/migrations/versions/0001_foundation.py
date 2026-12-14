"""Establish a versioned baseline without identity tables."""
from alembic import op

revision = "0001_foundation"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute("GRANT USAGE ON SCHEMA app TO hunter_app")


def downgrade():
    op.execute("REVOKE USAGE ON SCHEMA app FROM hunter_app")
