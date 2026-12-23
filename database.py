"""Database configuration and request-scoped SQLAlchemy sessions."""
from collections.abc import Generator
import os

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

load_dotenv()


class Base(DeclarativeBase):
    pass


DATABASE_URL = os.getenv("DATABASE_URL", "")
_engine = None
_SessionLocal = None


def configure_database(url: str | None = None):
    """Configure the engine; tests pass an isolated SQLite URL explicitly."""
    global _engine, _SessionLocal, DATABASE_URL
    selected_url = url or DATABASE_URL
    if not selected_url:
        raise RuntimeError("DATABASE_URL must be configured before using the database")
    if _engine is not None:
        _engine.dispose()
    options = {"check_same_thread": False} if selected_url.startswith("sqlite") else {}
    engine_options = {}
    if selected_url in {"sqlite://", "sqlite:///:memory:"}:
        engine_options["poolclass"] = StaticPool
    _engine = create_engine(selected_url, pool_pre_ping=True, connect_args=options, **engine_options)
    _SessionLocal = sessionmaker(bind=_engine, autoflush=False, expire_on_commit=False)
    DATABASE_URL = selected_url
    return _engine


def get_engine():
    if _engine is None:
        configure_database()
    return _engine


def create_tables() -> None:
    # Import each mapped class before create_all so every table is registered
    # even when this function is called directly (outside the FastAPI app).
    from models import (  # noqa: F401
        AgentRun,
        ApiKey,
        Disruption,
        FactoryLine,
        ProductionEvent,
        UsageCounter,
        User,
    )

    expected_tables = {
        "users",
        "factory_lines",
        "production_events",
        "disruptions",
        "agent_runs",
        "api_keys",
        "usage_counters",
    }
    registered_tables = set(Base.metadata.tables)
    missing_models = expected_tables - registered_tables
    if missing_models:
        raise RuntimeError(
            "Database model registration is incomplete: "
            + ", ".join(sorted(missing_models))
        )

    engine = get_engine()
    # create_all is additive: it creates absent tables and leaves existing
    # tables and their data untouched. Existing tables are then reconciled by
    # the explicit, idempotent User-only migration below.
    Base.metadata.create_all(bind=engine, tables=[Base.metadata.tables[name] for name in sorted(expected_tables)])

    from schema_migrations import migrate_phase2_schema

    migrate_phase2_schema(engine)


def get_db() -> Generator[Session, None, None]:
    if _SessionLocal is None:
        configure_database()
    session = _SessionLocal()
    try:
        yield session
    finally:
        session.close()
