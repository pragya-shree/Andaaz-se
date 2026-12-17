"""SQLAlchemy 2.x database engine, session management, and base model utilities."""

from collections.abc import Generator
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import DateTime, Engine, create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import TypeDecorator

from app.core.config import get_settings


def utc_now() -> datetime:
    """Return the current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def normalize_database_url(database_url: str) -> str:
    """Normalize PostgreSQL URLs to use psycopg v3 driver while preserving SQLite URLs."""
    cleaned = database_url.strip()
    if cleaned.startswith("postgres://"):
        return f"postgresql+psycopg://{cleaned[len('postgres://'):]}"
    if cleaned.startswith("postgresql://"):
        return f"postgresql+psycopg://{cleaned[len('postgresql://'):]}"
    return cleaned


class UTCDateTime(TypeDecorator[datetime]):
    """Store timestamps in UTC and guarantee timezone-aware datetimes on read."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class Base(DeclarativeBase):
    """Declarative base for all Andaaz Se ORM models."""


def create_engine_from_url(database_url: str) -> Engine:
    """Create a configured SQLAlchemy engine for PostgreSQL or SQLite."""
    normalized_url = normalize_database_url(database_url)
    is_sqlite = normalized_url.startswith("sqlite")
    connect_args: dict[str, Any] = (
        {"check_same_thread": False, "timeout": 15} if is_sqlite else {}
    )
    engine_kwargs: dict[str, Any] = {
        "connect_args": connect_args,
        "future": True,
        "pool_pre_ping": True,
    }
    if not is_sqlite:
        engine_kwargs["pool_size"] = 5
        engine_kwargs["max_overflow"] = 10

    db_engine = create_engine(normalized_url, **engine_kwargs)

    if is_sqlite:
        is_memory = ":memory:" in normalized_url

        @event.listens_for(db_engine, "connect")
        def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=5000")
            if not is_memory:
                cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

    return db_engine


engine = create_engine_from_url(get_settings().database_url)
SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
    class_=Session,
)


def init_db(target_engine: Engine | None = None) -> None:
    """Create tables in local dev or isolated tests; production uses Alembic migrations."""
    import app.models.domain  # noqa: F401  # Ensure models are registered on Base.metadata

    active_engine = target_engine or engine
    Base.metadata.create_all(bind=active_engine)

    if active_engine.dialect.name == "sqlite":
        inspector = inspect(active_engine)
        if "users" in inspector.get_table_names():
            columns = {col["name"] for col in inspector.get_columns("users")}
            with active_engine.begin() as conn:
                if "cognito_sub" not in columns:
                    conn.execute(text("ALTER TABLE users ADD COLUMN cognito_sub VARCHAR(128)"))
                    conn.execute(
                        text(
                            "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_cognito_sub ON users (cognito_sub)"
                        )
                    )
                if "password_hash" not in columns:
                    conn.execute(text("ALTER TABLE users ADD COLUMN password_hash VARCHAR(255)"))
                if "token_version" not in columns:
                    conn.execute(
                        text(
                            "ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 1"
                        )
                    )


def check_database_connectivity(target_engine: Engine | None = None) -> bool:
    """Verify database connectivity without mutating schema."""
    active_engine = target_engine or engine
    try:
        with active_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def get_db() -> Generator[Session, None, None]:
    """Yield a transactional SQLAlchemy session per request."""
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
