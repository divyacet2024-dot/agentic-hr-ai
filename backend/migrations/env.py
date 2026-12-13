"""Alembic environment using the application's database configuration."""
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")
load_dotenv(BACKEND_DIR / ".env")

from database import Base, get_engine
import models  # noqa: F401 - register ORM tables before migration configuration

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def application_engine():
    """Return the same SQLAlchemy engine configuration used by the app."""
    try:
        return get_engine()
    except Exception as exc:
        raise RuntimeError(
            "Alembic could not create the application's database engine. "
            "Set DATABASE_URL to a valid SQLAlchemy database URL in the project/backend .env "
            "or process environment; do not put it in alembic.ini."
        ) from exc


def run_migrations_offline() -> None:
    connectable = application_engine()
    try:
        context.configure(
            url=connectable.url,
            target_metadata=target_metadata,
            literal_binds=True,
            dialect_opts={"paramstyle": "named"},
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()
    finally:
        connectable.dispose()


def run_migrations_online() -> None:
    connectable = application_engine()
    try:
        with connectable.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
