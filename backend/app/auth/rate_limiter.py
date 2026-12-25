"""Login rate limiter using Redis when enabled, with thread-safe in-memory fallback."""
import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Tuple

from fastapi import HTTPException, status

from app.config import get_settings


class LoginRateLimiter:
    """Sliding-window rate limiter keyed by (portal, client_ip, username)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._attempts: Dict[str, Deque[float]] = defaultdict(deque)
        self._redis = None
        self._redis_checked = False

    def _get_redis(self):
        if self._redis_checked:
            return self._redis
        self._redis_checked = True
        settings = get_settings()
        if settings.REDIS_ENABLED:
            try:
                import redis
                client = redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=2)
                client.ping()
                self._redis = client
            except Exception:
                self._redis = None
        return self._redis

    def check_and_record(self, key: str) -> Tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        settings = get_settings()
        max_attempts = settings.LOGIN_RATE_LIMIT_MAX_ATTEMPTS
        window = settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS

        client = self._get_redis()
        if client is not None:
            try:
                redis_key = f"ratelimit:login:{key}"
                count = client.incr(redis_key)
                if count == 1:
                    client.expire(redis_key, window)
                if count > max_attempts:
                    ttl = client.ttl(redis_key)
                    return False, max(1, int(ttl if ttl and ttl > 0 else window))
                return True, 0
            except Exception:
                pass  # Gracefully fall back to local sliding window

        now = time.monotonic()
        cutoff = now - window
        with self._lock:
            q = self._attempts[key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= max_attempts:
                retry_after = max(1, int(window - (now - q[0])))
                return False, retry_after
            q.append(now)
            # Periodic cleanup to prevent unbounded growth
            if len(self._attempts) > 5000:
                empty_keys = [k for k, v in self._attempts.items() if not v or v[-1] <= cutoff]
                for k in empty_keys:
                    self._attempts.pop(k, None)
            return True, 0

    def reset(self, key: str) -> None:
        client = self._get_redis()
        if client is not None:
            try:
                client.delete(f"ratelimit:login:{key}")
            except Exception:
                pass
        with self._lock:
            self._attempts.pop(key, None)

    def enforce(self, portal: str, client_ip: str, identifier: str) -> None:
        key = f"{portal}:{client_ip}:{identifier.lower().strip()}"
        allowed, retry_after = self.check_and_record(key)
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Too many login attempts. Please try again in {retry_after} seconds.",
                headers={"Retry-After": str(retry_after)},
            )

    def clear_success(self, portal: str, client_ip: str, identifier: str) -> None:
        key = f"{portal}:{client_ip}:{identifier.lower().strip()}"
        self.reset(key)


login_rate_limiter = LoginRateLimiter()
