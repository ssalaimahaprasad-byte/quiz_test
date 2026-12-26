"""SQLAlchemy database engine, pooling, SSL setup (Aiven MySQL), and session management."""
import ssl
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Generator, Optional

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool, QueuePool

from app.config import get_settings


class Base(DeclarativeBase):
    """Base declarative class for all SQLAlchemy ORM models."""
    pass


_engine_init_error: Optional[str] = None


def _build_mysql_ssl_context(settings) -> ssl.SSLContext:
    """Build a PyMySQL-compatible SSLContext (never passes unsupported `ssl_mode` dicts)."""
    ca_content = (settings.DB_SSL_CA_CONTENT or "").strip()
    ca_value = (settings.DB_SSL_CA or "").strip()

    # Allow pasting the PEM contents into either DB_SSL_CA_CONTENT or DB_SSL_CA
    if not ca_content and "-----BEGIN" in ca_value:
        ca_content = ca_value
        ca_value = ""

    if ca_content:
        pem = ca_content.replace("\\n", "\n")
        ctx = ssl.create_default_context(cadata=pem)
    elif ca_value and Path(ca_value).is_file():
        ctx = ssl.create_default_context(cafile=ca_value)
    else:
        try:
            import certifi
            ctx = ssl.create_default_context(cafile=certifi.where())
        except Exception:
            ctx = ssl.create_default_context()

    if not settings.DB_SSL_VERIFY:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _build_engine() -> Engine:
    settings = get_settings()
    url = settings.normalized_database_url

    if settings.is_sqlite:
        # SQLite for local dev/testing (WAL mode for local concurrency; safely ignored if unsupported)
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
            try:
                cursor.execute("PRAGMA journal_mode=WAL;")
                cursor.execute("PRAGMA synchronous=NORMAL;")
            except Exception:
                pass
            cursor.execute("PRAGMA busy_timeout=30000;")
            cursor.close()

        return engine

    # Primary production configuration: Aiven Cloud MySQL 8.x with QueuePool + SSL
    connect_args = {
        "charset": "utf8mb4",
        "connect_timeout": 10,
        "read_timeout": 25,
        "write_timeout": 25,
    }
    if settings.effective_ssl_required:
        connect_args["ssl"] = _build_mysql_ssl_context(settings)

    pool_kwargs = (
        {"poolclass": NullPool}
        if (settings.is_vercel and settings.DB_USE_NULL_POOL)
        else {
            "poolclass": QueuePool,
            "pool_size": settings.effective_pool_size,
            "max_overflow": settings.effective_max_overflow,
            "pool_timeout": min(settings.DB_POOL_TIMEOUT, 15) if settings.is_vercel else settings.DB_POOL_TIMEOUT,
            "pool_recycle": min(settings.DB_POOL_RECYCLE, 300) if settings.is_vercel else settings.DB_POOL_RECYCLE,
            "pool_pre_ping": True,
        }
    )

    return create_engine(
        url,
        connect_args=connect_args,
        future=True,
        echo=False,
        **pool_kwargs,
    )


def _safe_init_engine() -> Optional[Engine]:
    """Create engine safely so a malformed DATABASE_URL on Vercel surfaces via /api/health instead of crashing import."""
    global _engine_init_error
    try:
        return _build_engine()
    except Exception as exc:
        _engine_init_error = f"{type(exc).__name__}: Invalid DATABASE_URL or database configuration."
        print(f"[DB ENGINE INIT ERROR] {_engine_init_error}", file=sys.stderr, flush=True)
        return None


engine: Optional[Engine] = _safe_init_engine()
SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
    class_=Session,
)


def get_db_init_error() -> Optional[str]:
    return _engine_init_error


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a database session with safe cleanup."""
    if engine is None:
        raise RuntimeError(_engine_init_error or "Database engine is not initialized.")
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
    if engine is None:
        raise RuntimeError(_engine_init_error or "Database engine is not initialized.")
    # Import models so metadata is populated
    from app import models  # noqa: F401
    Base.metadata.create_all(bind=engine)
