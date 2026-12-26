"""Application configuration loaded from environment variables."""
import os
from functools import lru_cache
from pathlib import Path
from typing import List, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


def normalize_mysql_url(raw_url: str) -> Tuple[str, bool]:
    """Normalize MySQL URIs (e.g. Aiven's `mysql://...?ssl-mode=REQUIRED`) for SQLAlchemy + PyMySQL.

    Returns (normalized_url, ssl_mode_implied).
    """
    url = (raw_url or "").strip()
    # Strip accidental matching surrounding quotes pasted into env var UIs
    if len(url) >= 2 and url[0] == url[-1] and url[0] in ('"', "'"):
        url = url[1:-1].strip()
    ssl_implied = False
    if not url:
        return url, False

    if url.startswith("mysql://"):
        url = "mysql+pymysql://" + url[len("mysql://"):]
    elif url.startswith("mysql+mysqldb://"):
        url = "mysql+pymysql://" + url[len("mysql+mysqldb://"):]

    if url.startswith("mysql+pymysql://"):
        parts = urlsplit(url)
        query_items = []
        for k, v in parse_qsl(parts.query, keep_blank_values=True):
            kl = k.lower()
            if kl in ("ssl-mode", "ssl_mode", "sslmode"):
                if v.strip().upper() not in ("DISABLED", "OFF", "0", "FALSE", "NONE"):
                    ssl_implied = True
                continue
            query_items.append((k, v))
        if not any(k.lower() == "charset" for k, _ in query_items):
            query_items.append(("charset", "utf8mb4"))
        url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query_items), parts.fragment))

    return url, ssl_implied


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Smart AI Quiz Application"
    APP_ENV: str = "development"
    DEBUG: bool = False
    ALLOWED_ORIGINS: str = "http://localhost:8000,http://127.0.0.1:8000"

    # Security / JWT
    JWT_SECRET_KEY: str = "dev-only-insecure-secret-change-in-production-32chars"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 120
    ADMIN_JWT_EXPIRE_MINUTES: int = 480

    # Rate Limiting
    LOGIN_RATE_LIMIT_MAX_ATTEMPTS: int = 10
    LOGIN_RATE_LIMIT_WINDOW_SECONDS: int = 300

    # Bootstrap Admin (seed script / initial empty DB setup only)
    DEFAULT_ADMIN_USERNAME: str = "admin"
    DEFAULT_ADMIN_PASSWORD: str = "ChangeMe@Admin123"
    DEFAULT_ADMIN_EMAIL: str = "admin@example.com"
    DEFAULT_ADMIN_FULL_NAME: str = "System Administrator"

    # Database (Aiven Cloud MySQL in production, SQLite supported for local dev)
    DATABASE_URL: str = ""
    DB_SSL_REQUIRED: bool = False
    DB_SSL_VERIFY: bool = True
    DB_SSL_CA: str = ""
    DB_SSL_CA_CONTENT: str = ""
    DB_POOL_SIZE: int = 25
    DB_MAX_OVERFLOW: int = 35
    DB_POOL_TIMEOUT: int = 30
    DB_POOL_RECYCLE: int = 1800
    DB_USE_NULL_POOL: bool = True  # Applies on Vercel serverless only; avoids exhausting Aiven max_connections
    SKIP_DB_INIT_ON_STARTUP: bool = False

    # Optional Redis
    REDIS_ENABLED: bool = False
    REDIS_URL: str = "redis://localhost:6379/0"

    # AI Integration (backend only)
    AI_PROVIDER: str = "auto"  # gemini | openai | auto
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.0-flash"
    OPENAI_API_KEY: str = ""
    LLM_BASE_URL: str = "https://api.openai.com/v1"
    LLM_MODEL: str = "gpt-4o-mini"
    AI_REQUEST_TIMEOUT_SECONDS: int = 45
    AI_ALLOW_DEMO_FALLBACK: bool = True

    @property
    def is_vercel(self) -> bool:
        return os.getenv("VERCEL", "").lower() in ("1", "true", "yes") or bool(os.getenv("VERCEL_ENV"))

    @property
    def is_production(self) -> bool:
        return self.APP_ENV.lower() == "production" or os.getenv("VERCEL_ENV", "").lower() == "production"

    @property
    def normalized_database_url(self) -> str:
        raw = (self.DATABASE_URL or "").strip()
        if not raw:
            # On Vercel serverless, the deployment folder is read-only; /tmp avoids boot crashes
            # so /api/health can report a clear misconfiguration instead of FUNCTION_INVOCATION_FAILED.
            if self.is_vercel:
                return "sqlite:////tmp/smart_quiz.db"
            return f"sqlite:///{(BACKEND_DIR / 'smart_quiz.db').as_posix()}"
        norm, _ = normalize_mysql_url(raw)
        if self.is_vercel and norm.startswith("sqlite:///") and not norm.startswith("sqlite:////tmp/"):
            return "sqlite:////tmp/smart_quiz.db"
        return norm

    @property
    def effective_ssl_required(self) -> bool:
        _, implied = normalize_mysql_url(self.DATABASE_URL)
        return bool(self.DB_SSL_REQUIRED or self.DB_SSL_CA or self.DB_SSL_CA_CONTENT or implied)

    @property
    def has_external_database(self) -> bool:
        raw = (self.DATABASE_URL or "").strip().lower()
        return raw.startswith("mysql") or raw.startswith("postgres")

    @property
    def effective_pool_size(self) -> int:
        # On serverless, keep per-instance pool small so horizontal scaling never exhausts Aiven max_connections
        if self.is_vercel:
            return max(1, min(self.DB_POOL_SIZE, 3))
        return self.DB_POOL_SIZE

    @property
    def effective_max_overflow(self) -> int:
        if self.is_vercel:
            return max(0, min(self.DB_MAX_OVERFLOW, 4))
        return self.DB_MAX_OVERFLOW

    @property
    def cors_origins(self) -> List[str]:
        origins = [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]
        for env_key in ("VERCEL_URL", "VERCEL_PROJECT_PRODUCTION_URL"):
            host = os.getenv(env_key, "").strip()
            if host:
                candidate = host if host.startswith("http") else f"https://{host}"
                if candidate not in origins:
                    origins.append(candidate)
        return origins or ["http://localhost:8000"]

    @property
    def is_mysql(self) -> bool:
        return self.normalized_database_url.startswith("mysql")

    @property
    def is_sqlite(self) -> bool:
        return self.normalized_database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()
