"""Optional Redis cache helper with safe graceful degradation."""
import json
from typing import Any, Optional

from app.config import get_settings


class CacheService:
    def __init__(self) -> None:
        self._client = None
        self._initialized = False

    def _connect(self):
        if self._initialized:
            return self._client
        self._initialized = True
        settings = get_settings()
        if settings.REDIS_ENABLED:
            try:
                import redis
                client = redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=2)
                client.ping()
                self._client = client
            except Exception:
                self._client = None
        return self._client

    @property
    def enabled(self) -> bool:
        return self._connect() is not None

    def get_json(self, key: str) -> Optional[Any]:
        client = self._connect()
        if not client:
            return None
        try:
            raw = client.get(key)
            return json.loads(raw) if raw else None
        except Exception:
            return None

    def set_json(self, key: str, value: Any, ttl_seconds: int = 60) -> None:
        client = self._connect()
        if not client:
            return
        try:
            client.setex(key, ttl_seconds, json.dumps(value, default=str))
        except Exception:
            pass

    def delete_pattern(self, prefix: str) -> None:
        client = self._connect()
        if not client:
            return
        try:
            for k in client.scan_iter(match=f"{prefix}*"):
                client.delete(k)
        except Exception:
            pass


cache = CacheService()
