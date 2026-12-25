"""SQLAlchemy database engine, pooling, SSL setup (Aiven MySQL), and session management."""
from contextlib import contextmanager
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import QueuePool

from app.config import get_settings


class Base(DeclarativeBase):
    """Base declarative class for all SQLAlchemy ORM models."""
    pass


def _build_engine() -> Engine:
    settings = get_settings()
    url = settings.DATABASE_URL

    if settings.is_sqlite:
        # SQLite for local dev/testing (single-file with WAL mode for concurrency)
        engine = create_engine(
            url,
            connect_args={"check_same_thread": False, "timeout": 30},
            future=True,
            echo=False,
        )

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA synchronous=NORMAL;")
            cursor.execute("PRAGMA busy_timeout=30000;")
            cursor.close()

        return engine

    # Primary production configuration: Aiven Cloud MySQL 8.x with QueuePool + SSL
    connect_args = {"charset": "utf8mb4"}
    if settings.DB_SSL_REQUIRED or settings.DB_SSL_CA:
        if settings.DB_SSL_CA:
            connect_args["ssl"] = {"ca": settings.DB_SSL_CA}
        else:
            # Verify SSL using system trust store when required without custom CA file
            connect_args["ssl"] = {"ssl_mode": "VERIFY_IDENTITY"}

    return create_engine(
        url,
        poolclass=QueuePool,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_timeout=settings.DB_POOL_TIMEOUT,
        pool_recycle=settings.DB_POOL_RECYCLE,
        pool_pre_ping=True,
        connect_args=connect_args,
        future=True,
        echo=False,
    )


engine: Engine = _build_engine()
SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
    class_=Session,
)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a database session with safe cleanup."""
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@contextmanager
def transaction(db: Session):
    """Explicit transaction helper supporting nested commits/rollbacks safely."""
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise


def init_db() -> None:
    """Create all database tables if they do not exist."""
    # Import models so metadata is populated
    from app import models  # noqa: F401
    Base.metadata.create_all(bind=engine)
