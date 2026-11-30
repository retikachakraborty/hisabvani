from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

from .config import get_settings


class Base(DeclarativeBase):
    pass


def _engine_url() -> str:
    return normalize_database_url(get_settings().database_url)


def normalize_database_url(raw_url: str) -> str:
    raw_url = raw_url.strip()
    if raw_url.startswith("postgres://"):
        return "postgresql+psycopg://" + raw_url[len("postgres://"):]
    if raw_url.startswith("postgresql://"):
        return "postgresql+psycopg://" + raw_url[len("postgresql://"):]
    return raw_url


def _engine_options(database_url: str) -> dict:
    url = make_url(database_url)
    if url.get_backend_name() == "sqlite":
        return {"connect_args": {"check_same_thread": False}}
    if url.get_backend_name() == "postgresql":
        options = {"poolclass": NullPool}
        # Supabase's transaction pooler may route successive transactions to
        # different server connections. Avoid named prepared statements that
        # can outlive the server connection they were prepared on.
        if url.get_driver_name() == "psycopg":
            options["connect_args"] = {"prepare_threshold": None}
        return options
    return {}


database_url = _engine_url()
engine = create_engine(database_url, **_engine_options(database_url))
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
