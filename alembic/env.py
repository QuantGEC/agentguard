from __future__ import annotations

import os
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

from alembic import context

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# AgentGuard uses raw DDL (no ORM metadata), so autogenerate is not used.
# Migrations are written manually in versions/.
target_metadata = None

# Read the database URL from the environment, falling back to the ini file.
# In production, AGENTGUARD_DATABASE_URL is set via secrets management.
# Convert asyncpg DSN to sync psycopg2 DSN for Alembic's synchronous runner.
_async_url = os.getenv("AGENTGUARD_DATABASE_URL", "")
if _async_url.startswith("postgresql+asyncpg://"):
    _sync_url = _async_url.replace("postgresql+asyncpg://", "postgresql+psycopg2://", 1)
    config.set_main_option("sqlalchemy.url", _sync_url)
elif _async_url.startswith("sqlite+aiosqlite://"):
    _sync_url = _async_url.replace("sqlite+aiosqlite://", "sqlite:///", 1)
    config.set_main_option("sqlalchemy.url", _sync_url)

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
