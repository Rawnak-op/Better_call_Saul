"""Production security utilities: admin authentication, rate limiting, and security headers."""
from __future__ import annotations

import hmac
import logging
import time
from collections import defaultdict, deque
from typing import Optional

from fastapi import Header, HTTPException, Request, status
from fastapi.responses import JSONResponse

from config import settings

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Admin Authentication
# ---------------------------------------------------------------------------

def _extract_bearer(authorization: Optional[str]) -> str:
    if not authorization:
        return ""
    parts = authorization.split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return ""


async def require_admin(
    x_admin_key: Optional[str] = Header(default=None, alias="X-Admin-Key"),
    authorization: Optional[str] = Header(default=None),
) -> None:
    """Protect destructive/admin endpoints (document upload/delete, cache clear).

    Fails closed in production if ADMIN_API_KEY is not configured.
    """
    configured_key = settings.ADMIN_API_KEY.strip()
    if not configured_key:
        if settings.ENVIRONMENT.lower() == "production":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Admin endpoints are disabled until ADMIN_API_KEY is configured.",
            )
        return

    provided_key = (x_admin_key or _extract_bearer(authorization)).strip()
    if not provided_key or not hmac.compare_digest(provided_key, configured_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing admin credentials.",
        )


# ---------------------------------------------------------------------------
# Per-IP Sliding Window Rate Limiter
# ---------------------------------------------------------------------------

class SlidingWindowRateLimiter:
    """In-memory per-IP sliding-window rate limiter with bounded key cleanup."""

    def __init__(self, window_seconds: int = 60, max_tracked_keys: int = 10000) -> None:
        self._window = window_seconds
        self._max_keys = max_tracked_keys
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def _evict_if_needed(self, now: float) -> None:
        if len(self._hits) <= self._max_keys:
            return
        cutoff = now - self._window
        stale_keys = [k for k, dq in self._hits.items() if not dq or dq[-1] < cutoff]
        for k in stale_keys:
            del self._hits[k]
        # If still over limit, drop oldest keys
        while len(self._hits) > self._max_keys:
            oldest_key = next(iter(self._hits))
            del self._hits[oldest_key]

    def check(self, key: str, limit: int) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        if limit <= 0:
            return True, 0

        now = time.monotonic()
        cutoff = now - self._window
        dq = self._hits[key]

        while dq and dq[0] <= cutoff:
            dq.popleft()

        if len(dq) >= limit:
            retry_after = max(1, int(self._window - (now - dq[0])) + 1)
            return False, retry_after

        dq.append(now)
        self._evict_if_needed(now)
        return True, 0


rate_limiter = SlidingWindowRateLimiter(window_seconds=60)


def get_client_ip(request: Request) -> str:
    """Extract client IP, respecting X-Forwarded-For behind reverse proxies (e.g. Render)."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _rate_limit_for_path(path: str) -> tuple[str, int]:
    if path.startswith("/api/chat"):
        return "chat", settings.RATE_LIMIT_CHAT_PER_MINUTE
    if path.startswith("/api/tts"):
        return "tts", settings.RATE_LIMIT_TTS_PER_MINUTE
    return "default", settings.RATE_LIMIT_DEFAULT_PER_MINUTE


async def security_and_rate_limit_middleware(request: Request, call_next):
    """Apply per-IP rate limiting to /api/* routes and attach standard security headers."""
    path = request.url.path

    if (
        settings.RATE_LIMIT_ENABLED
        and request.method != "OPTIONS"
        and path.startswith("/api/")
        and path != "/api/health"
    ):
        bucket, limit = _rate_limit_for_path(path)
        client_ip = get_client_ip(request)
        allowed, retry_after = rate_limiter.check(f"{bucket}:{client_ip}", limit)
        if not allowed:
            logger.warning("Rate limit exceeded for %s on %s", client_ip, path)
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"detail": "Too many requests. Slow down, chief, and try again shortly."},
                headers={"Retry-After": str(retry_after)},
            )

    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response
