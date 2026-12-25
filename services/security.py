"""Security helpers: admin auth, rate limiting, and safe input utilities."""

from __future__ import annotations

import hmac
import threading
import time
from collections import defaultdict, deque
from functools import wraps
from flask import current_app, jsonify, request


class InMemoryRateLimiter:
    """Simple thread-safe sliding-window per-IP rate limiter.

    Note: In multi-worker Gunicorn deployments, each worker tracks its own window.
    For multi-instance scale, swap this for Redis-backed rate limiting.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(window_seconds - (now - bucket[0])))
                return False, retry_after
            bucket.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


rate_limiter = InMemoryRateLimiter()


def client_ip() -> str:
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.remote_addr or "unknown"


def rate_limit(max_per_minute: int | None = None):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            limit = max_per_minute or current_app.config.get("RATE_LIMIT_PER_MINUTE", 60)
            key = f"{client_ip()}:{request.endpoint}"
            allowed, retry_after = rate_limiter.allow(key, limit=limit, window_seconds=60)
            if not allowed:
                return (
                    jsonify(
                        {
                            "error": "rate_limit_exceeded",
                            "message": f"Too many requests. Please wait {retry_after} seconds and retry.",
                            "retry_after_seconds": retry_after,
                        }
                    ),
                    429,
                )
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def require_admin(fn):
    """Protect administrative endpoints using ADMIN_API_TOKEN."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        configured = current_app.config.get("ADMIN_API_TOKEN", "")
        if not configured:
            return (
                jsonify(
                    {
                        "error": "admin_not_configured",
                        "message": "Admin endpoints are disabled because ADMIN_API_TOKEN is not set on the server.",
                    }
                ),
                503,
            )

        provided = ""
        auth_header = request.headers.get("Authorization", "")
        if auth_header.lower().startswith("bearer "):
            provided = auth_header[7:].strip()
        if not provided:
            provided = request.headers.get("X-Admin-Token", "").strip()

        if not provided or not hmac.compare_digest(provided, configured):
            return (
                jsonify(
                    {
                        "error": "unauthorized",
                        "message": "Valid admin authentication token is required.",
                    }
                ),
                401,
            )
        return fn(*args, **kwargs)

    return wrapper
