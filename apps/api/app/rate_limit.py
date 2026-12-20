"""Rate limiter shared by the API routers."""

from __future__ import annotations

from fastapi import Request
from slowapi import Limiter

from .config import Settings, get_settings
from .deps import AuthError, AuthUser, verify_token

_upload_rate_limit = "20/hour"


def set_upload_rate_limit(value: str) -> None:
    global _upload_rate_limit
    _upload_rate_limit = value


def get_upload_rate_limit() -> str:
    return _upload_rate_limit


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
