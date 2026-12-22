"""Structured JSON logging with sensitive-value redaction.

Logs never include OCR text, lab values, patient names, access tokens or the
raw emergency-link token. Public emergency paths are logged with the token
masked, and bearer tokens/JWTs are redacted from every message and field.
"""

from __future__ import annotations

import json
import logging
import re
import time
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

_RESERVED_LOG_KEYS = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__) | {
    "message",
    "asctime",
    "request_id",
}

_BEARER_RE = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/\-=]+")
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
_EMERGENCY_PATH_RE = re.compile(r"(/public/emergency/)[^/?#\s]+")
_QUERY_SECRET_RE = re.compile(r"(?i)(token|key|secret|password)=([^&\s]+)")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(self), microphone=(), geolocation=()",
}


def redact_text(value: str) -> str:
    """Mask bearer tokens, JWTs, query secrets and emergency link tokens."""
    text = _BEARER_RE.sub(r"\1[redacted]", value or "")
    text = _JWT_RE.sub("[redacted-token]", text)
    text = _QUERY_SECRET_RE.sub(r"\1=[redacted]", text)
    return _EMERGENCY_PATH_RE.sub(r"\1[redacted]", text)


def safe_log_path(path: str) -> str:
    """Return a log-safe path: emergency tokens are masked, query strings dropped."""
    raw = (path or "").split("?", 1)[0]
    return redact_text(raw)


def _redact_value(value: Any) -> Any:
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        return {key: _redact_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redact_value(item) for item in value]
    return value


class RequestContextFilter(logging.Filter):
    """Add the current request id to every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = getattr(record, "request_id", None) or request_id_var.get()
        return True


class RedactionFilter(logging.Filter):
    """Mask tokens in the record message and arguments before formatting."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            if isinstance(record.msg, str):
                record.msg = redact_text(record.msg)
            if isinstance(record.args, dict):
                record.args = _redact_value(record.args)
            elif isinstance(record.args, tuple):
                record.args = tuple(_redact_value(item) for item in record.args)
        except Exception:  # noqa: BLE001 - logging must never raise
            pass
        return True


class JsonFormatter(logging.Formatter):
    """Format one log record as a single JSON line."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_text(record.getMessage()),
            "request_id": getattr(record, "request_id", None) or request_id_var.get(),
        }
        for key, value in record.__dict__.items():
            if key in _RESERVED_LOG_KEYS or key.startswith("_"):
                continue
            payload[key] = _redact_value(value)
        if record.exc_info:
            payload["exception"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Install one JSON stream handler on the root logger."""
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    handler.addFilter(RequestContextFilter())
    handler.addFilter(RedactionFilter())

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(getattr(logging, level.upper(), logging.INFO))


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Set a request id, add security headers and log the request safely."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = (request.headers.get("X-Request-ID") or "").strip()
        request_id = incoming[:128] if incoming else uuid.uuid4().hex
        request.state.request_id = request_id
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        logger = logging.getLogger("arogya.api.request")
        status_code = 500
        safe_path = safe_log_path(request.url.path)

        metrics = getattr(request.app.state, "error_metrics", None)

        def _record_metric(code: int) -> None:
            if metrics is not None and code >= 400:
                try:
                    metrics.record(request.url.path, code)
                except Exception:  # noqa: BLE001 - metrics must never break a request
                    pass

        try:
            response = await call_next(request)
            status_code = response.status_code
            _record_metric(status_code)
            response.headers["X-Request-ID"] = request_id
            for name, value in SECURITY_HEADERS.items():
                response.headers.setdefault(name, value)
            return response
        except Exception:
            status_code = 500
            _record_metric(status_code)
            logger.exception(
                "Request failed",
                extra={
                    "method": request.method,
                    "path": safe_path,
                    "status_code": status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                },
            )
            raise
        finally:
            logger.info(
                "Request completed",
                extra={
                    "method": request.method,
                    "path": safe_path,
                    "status_code": status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                },
            )
            request_id_var.reset(token)
