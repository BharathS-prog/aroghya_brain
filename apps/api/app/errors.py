"""Application error types and the global error-envelope handlers.

Every error response uses the same JSON shape:

    {
      "error": {
        "code": "VALIDATION_ERROR",
        "message": "Request validation failed.",
        "details": {...} or null
      },
      "request_id": "..."
    }

``request_id`` matches the ``X-Request-ID`` response header and the JSON log
entry for the same request.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from starlette.exceptions import HTTPException as StarletteHTTPException

from .logging import safe_log_path

logger = logging.getLogger("arogya.api.errors")


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "") or "-")


def error_payload(
    code: str,
    message: str,
    request_id: str,
    details: Any = None,
) -> dict[str, Any]:
    """Build the standard error envelope."""
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details,
        },
        "request_id": request_id,
    }


def error_response(
    request: Request,
    *,
    status_code: int,
    code: str,
    message: str,
    details: Any = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    merged_headers = dict(headers or {})
    merged_headers["X-Request-ID"] = _request_id(request)
    return JSONResponse(
        status_code=status_code,
        content=error_payload(code, message, _request_id(request), details),
        headers=merged_headers,
    )


class AppError(Exception):
    """Base class for expected application errors."""

    status_code: int = 500
    code: str = "APP_ERROR"
    default_message: str = "The request could not be completed."

    def __init__(
        self,
        message: str | None = None,
        *,
        status_code: int | None = None,
        code: str | None = None,
        details: Any = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.message = message or self.default_message
        if status_code is not None:
            self.status_code = status_code
        if code is not None:
            self.code = code
        self.details = details
        self.headers = headers
        super().__init__(self.message)


class ValidationAppError(AppError):
    status_code = 422
    code = "VALIDATION_ERROR"
    default_message = "Request validation failed."


class OCRError(AppError):
    status_code = 500
    code = "OCR_ERROR"
    default_message = "Could not read text from the document."


class StorageError(AppError):
    status_code = 502
    code = "STORAGE_ERROR"
    default_message = "File storage failed."


class AuthError(AppError):
    status_code = 401
    code = "AUTH_ERROR"
    default_message = "Authentication required."

    def __init__(self, message: str | None = None, **kwargs: Any) -> None:
        kwargs.setdefault("headers", {"WWW-Authenticate": "Bearer"})
        super().__init__(message, **kwargs)


class ForbiddenError(AppError):
    status_code = 403
    code = "FORBIDDEN"
    default_message = "You do not have permission to do this."


class NotFoundError(AppError):
    status_code = 404
    code = "NOT_FOUND"
    default_message = "The requested resource was not found."


class DuplicateDocumentError(AppError):
    status_code = 409
    code = "DUPLICATE_DOCUMENT"
    default_message = "This document has already been uploaded for this member."


class FileTooLargeError(AppError):
    status_code = 413
    code = "FILE_TOO_LARGE"
    default_message = "The uploaded file is too large."


class UnsupportedFileError(AppError):
    status_code = 415
    code = "UNSUPPORTED_FILE"
    default_message = "The uploaded file type is not supported."


class DatabaseError(AppError):
    status_code = 502
    code = "DATABASE_ERROR"
    default_message = "The database request failed."

    def __init__(
        self,
        message: str | None = None,
        *,
        upstream_status: int | None = None,
        **kwargs: Any,
    ) -> None:
        self.upstream_status = upstream_status
        super().__init__(message, **kwargs)


class SupabaseNotConfiguredError(AppError):
    status_code = 503
    code = "SUPABASE_NOT_CONFIGURED"
    default_message = "Supabase is not configured on the server."


class AgentDegradedError(AppError):
    status_code = 503
    code = "AGENT_DEGRADED"
    default_message = "The extraction agents could not produce a result."


class PlanLimitError(AppError):
    status_code = 403
    code = "PLAN_LIMIT_REACHED"
    default_message = "Your current plan limit has been reached."


class PaymentNotConfiguredError(AppError):
    status_code = 503
    code = "PAYMENTS_NOT_CONFIGURED"
    default_message = "Payments are not configured on the server."


class OtpNotConfiguredError(AppError):
    status_code = 503
    code = "OTP_NOT_CONFIGURED"
    default_message = "Sign-up verification is not configured on the server."


class OtpProviderError(AppError):
    status_code = 502
    code = "OTP_PROVIDER_ERROR"
    default_message = "Could not send the verification code. Try again."


class InvalidSignatureError(AppError):
    status_code = 401
    code = "INVALID_SIGNATURE"
    default_message = "The webhook signature is missing or invalid."


class PaymentProviderError(AppError):
    status_code = 502
    code = "PAYMENT_PROVIDER_ERROR"
    default_message = "The payment provider request failed."


def _http_error_code(status_code: int) -> str:
    return {
        400: "BAD_REQUEST",
        401: "AUTH_ERROR",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        405: "METHOD_NOT_ALLOWED",
        409: "CONFLICT",
        413: "FILE_TOO_LARGE",
        415: "UNSUPPORTED_FILE",
        422: "VALIDATION_ERROR",
        429: "RATE_LIMITED",
        500: "INTERNAL_ERROR",
        502: "BAD_GATEWAY",
        503: "SERVICE_UNAVAILABLE",
        504: "GATEWAY_TIMEOUT",
    }.get(status_code, "HTTP_ERROR")


def _validation_details(exc: RequestValidationError) -> list[dict[str, Any]]:
    details: list[dict[str, Any]] = []
    for item in exc.errors():
        location = [
            part if isinstance(part, (str, int)) else str(part) for part in item.get("loc", [])
        ]
        details.append(
            {
                "loc": location,
                "msg": str(item.get("msg", "")),
                "type": str(item.get("type", "")),
            }
        )
    return details


def register_exception_handlers(app: FastAPI) -> None:
    """Attach every exception handler that returns the standard envelope."""

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
        if exc.status_code >= 500:
            # Never log exc.message: upstream errors can contain health data.
            logger.error(
                "Application error %s (%s) on %s %s",
                exc.code,
                type(exc).__name__,
                request.method,
                safe_log_path(request.url.path),
            )
        return error_response(
            request,
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            details=exc.details,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return error_response(
            request,
            status_code=422,
            code="VALIDATION_ERROR",
            message="Request validation failed.",
            details=_validation_details(exc),
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        headers = dict(exc.headers or {})
        return error_response(
            request,
            status_code=exc.status_code,
            code=_http_error_code(exc.status_code),
            message=message,
            details=None,
            headers=headers,
        )

    @app.exception_handler(RateLimitExceeded)
    async def rate_limit_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
        retry_after = 3600
        try:
            expiry = int(exc.limit.limit.get_expiry())
            if expiry > 0:
                retry_after = expiry
        except Exception:  # noqa: BLE001 - keep a safe default window
            pass
        return error_response(
            request,
            status_code=429,
            code="RATE_LIMITED",
            message="Too many requests. Please try again later.",
            details={"limit": str(exc.detail)},
            headers={"Retry-After": str(retry_after)},
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled error on %s %s: %s",
            request.method,
            safe_log_path(request.url.path),
            type(exc).__name__,
        )
        return error_response(
            request,
            status_code=500,
            code="INTERNAL_ERROR",
            message="An unexpected server error occurred.",
            details=None,
        )
