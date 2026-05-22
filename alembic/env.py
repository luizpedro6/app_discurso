"""Alembic environment configuration.

Imports the SQLAlchemy Base from app.models.base so that autogenerate
can detect all mapped tables. DATABASE_URL is read from the environment.
"""

import os
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool
from sqlalchemy import create_engine

from alembic import context

# ---------------------------------------------------------------------------
# Import Base and all models so Alembic can detect them for autogenerate.
# ---------------------------------------------------------------------------
from app.models.base import Base  # noqa: F401
import app.models  # noqa: F401 — registers User, Analysis, Report on Base.metadata

# ---------------------------------------------------------------------------
# Alembic Config object — provides access to values in alembic.ini.
# ---------------------------------------------------------------------------
config = context.config

# Interpret the config file for Python logging.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Metadata for 'autogenerate' support.
target_metadata = Base.metadata

# ---------------------------------------------------------------------------
# Resolve DATABASE_URL from the environment, falling back to alembic.ini.
# ---------------------------------------------------------------------------
DATABASE_URL = os.environ.get("DATABASE_URL") or config.get_main_option("sqlalchemy.url")

if not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL environment variable is not set and no sqlalchemy.url "
        "was found in alembic.ini."
    )

# Alembic uses a synchronous engine — convert asyncpg URL to psycopg2
SYNC_DATABASE_URL = (
    DATABASE_URL
    .replace("postgresql+asyncpg://", "postgresql+psycopg2://")
    .replace("postgresql+asyncio://", "postgresql+psycopg2://")
)

def run_migrations_offline() -> None:
    context.configure(
        url=SYNC_DATABASE_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = create_engine(SYNC_DATABASE_URL, poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
