from alembic import context
from sqlalchemy import create_engine, pool

from services.api import (  # noqa: F401
    application_models,
    discovery_models,
    extraction_models,
    matching_models,
    parse_models,
    resume_models,
    tailor_models,
)
from services.api.config import MigrationSettings
from services.api.models import Base


def include_name(name, kind, parents):
    return kind != "schema" or name in ("app", "audit")


if context.is_offline_mode():
    raise RuntimeError("Online migrations require the scoped migration account")

engine = create_engine(MigrationSettings().url(), poolclass=pool.NullPool, hide_parameters=True)
with engine.begin() as connection:
    connection.exec_driver_sql("SET LOCAL ROLE hunter_owner")
    connection.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        include_schemas=True,
        include_name=include_name,
        version_table_schema="migrations",
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()
