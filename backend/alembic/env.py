from logging.config import fileConfig
from pathlib import Path

from sqlalchemy import create_engine, pool
from sqlalchemy.engine import make_url

from alembic import context
from app.core.settings import settings
from app.db import models  # noqa: F401 — import all models for metadata discovery.
from app.db.base import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def database_sync_url() -> str:
    database_url = config.attributes.get("database_url", settings.database_url)
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite":
        raise RuntimeError("Phase 3 migrations currently support SQLite only.")
    return str(url.set(drivername="sqlite", username=None, password=None))


def run_migrations_offline() -> None:
    context.configure(
        url=database_sync_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    url = database_sync_url()
    database_path = make_url(url).database
    if (
        database_path
        and database_path != ":memory:"
        and not database_path.startswith("file:")
    ):
        Path(database_path).expanduser().resolve().parent.mkdir(
            parents=True, exist_ok=True
        )
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.begin() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")
        context.configure(
            connection=connection, target_metadata=target_metadata, compare_type=True
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
