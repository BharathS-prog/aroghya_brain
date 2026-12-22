"""Rate limiter shared by the API routers.

Uploads, care plans and emergency links have separate limits. The limiter
uses Redis storage when ``RATE_LIMIT_STORAGE_URI`` (or ``REDIS_URL``) is set,
so several API workers share the same counters. Empty means in-process memory
storage, which is only safe with one worker.
"""

from __future__ import annotations

import logging
import os

from fastapi import Request
from slowapi import Limiter

from .config import Settings, get_settings
from .deps import AuthError, AuthUser, verify_token

logger = logging.getLogger(__name__)

_upload_rate_limit = "20/hour"
_care_plan_rate_limit = "30/hour"
_emergency_rate_limit = "10/hour"
_emergency_public_rate_limit = "60/minute"
_storage_uri = "memory://"


def set_upload_rate_limit(value: str) -> None:
    global _upload_rate_limit
    _upload_rate_limit = value


def get_upload_rate_limit() -> str:
    return _upload_rate_limit


def set_care_plan_rate_limit(value: str) -> None:
    global _care_plan_rate_limit
    _care_plan_rate_limit = value


def get_care_plan_rate_limit() -> str:
    return _care_plan_rate_limit


def set_emergency_rate_limit(value: str) -> None:
    global _emergency_rate_limit
    _emergency_rate_limit = value


def get_emergency_rate_limit() -> str:
    return _emergency_rate_limit


def set_emergency_public_rate_limit(value: str) -> None:
    global _emergency_public_rate_limit
    _emergency_public_rate_limit = value


def get_emergency_public_rate_limit() -> str:
    return _emergency_public_rate_limit


def configure_rate_limit_storage(settings: Settings) -> str:
    """Point slowapi at Redis when configured; return the storage label."""
    global _storage_uri
    uri = (settings.rate_limit_storage_uri or "").strip()
    if not uri:
        uri = (os.getenv("RATE_LIMIT_STORAGE_URI") or os.getenv("REDIS_URL") or "").strip()
    if not uri:
        _storage_uri = "memory://"
        return "memory"
    try:
        from limits.storage import storage_from_string

        storage = storage_from_string(uri)
        limiter._storage = storage  # noqa: SLF001 - slowapi has no public setter
        _storage_uri = uri
        return "redis" if uri.startswith(("redis://", "rediss://")) else uri.split(":", 1)[0]
    except Exception as exc:  # noqa: BLE001 - keep the API up if Redis is unreachable
        logger.warning("Rate limit storage unavailable, using memory: %s", type(exc).__name__)
        _storage_uri = "memory://"
        return "memory"


def rate_limit_storage_label() -> str:
    if _storage_uri.startswith(("redis://", "rediss://")):
        return "redis"
    if _storage_uri == "memory://":
        return "memory"
    return "custom"


def rate_limit_key(request: Request) -> str:
    """Use the signed-in user id when possible; otherwise the client IP."""
    header = request.headers.get("Authorization", "")
    if header.lower().startswith("bearer "):
        token = header.split(" ", 1)[1].strip()
        settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
        try:
            user: AuthUser = verify_token(token, settings)
            return f"user:{user.id}"
        except AuthError:
            pass
    host = request.client.host if request.client else "unknown"
    return f"ip:{host}"


limiter = Limiter(key_func=rate_limit_key)
