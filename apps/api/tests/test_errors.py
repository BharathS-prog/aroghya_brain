"""Error-envelope and request-id tests."""

from __future__ import annotations

import json
import logging

from tests.conftest import (
    FAMILY_ID,
    OWNER_ID,
    VIEWER_ID,
    auth_header,
    make_token,
)


def assert_envelope(response, status_code: int, code: str):
    assert response.status_code == status_code, response.text
    body = response.json()
    assert set(body) == {"error", "request_id"}
    assert set(body["error"]) == {"code", "message", "details"}
    assert body["error"]["code"] == code
    assert isinstance(body["error"]["message"], str) and body["error"]["message"]
    request_id = response.headers.get("X-Request-ID")
    assert request_id
    assert body["request_id"] == request_id
    return body


def test_health_returns_ok_and_request_id(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "api"
    assert response.headers.get("X-Request-ID")


def test_unknown_route_uses_error_envelope(client):
    response = client.get("/api/v1/does-not-exist")
    body = assert_envelope(response, 404, "NOT_FOUND")
    assert body["error"]["details"] is None


def test_missing_token_returns_401_envelope(client):
    response = client.get("/api/v1/families")
    body = assert_envelope(response, 401, "AUTH_ERROR")
    assert response.headers.get("WWW-Authenticate") == "Bearer"
    assert "token" in body["error"]["message"].lower()


def test_invalid_token_returns_401_envelope(client):
    response = client.get("/api/v1/families", headers={"Authorization": "Bearer not-a-jwt"})
    assert_envelope(response, 401, "AUTH_ERROR")


def test_expired_token_returns_401_envelope(client):
    token = make_token(OWNER_ID, expires_delta=-10)
    response = client.get("/api/v1/families", headers={"Authorization": f"Bearer {token}"})
    body = assert_envelope(response, 401, "AUTH_ERROR")
    assert "expired" in body["error"]["message"].lower()


def test_non_user_token_returns_401_envelope(client):
    response = client.get("/api/v1/families", headers=auth_header(OWNER_ID, role="anon"))
    assert_envelope(response, 401, "AUTH_ERROR")


def test_validation_error_envelope_has_details(client):
    response = client.post(
        "/api/v1/families",
        headers=auth_header(OWNER_ID),
        json={"name": ""},
    )
    body = assert_envelope(response, 422, "VALIDATION_ERROR")
    assert isinstance(body["error"]["details"], list)
    assert body["error"]["details"]
    assert body["error"]["details"][0]["loc"]


def test_extra_field_is_rejected(client):
    response = client.post(
        "/api/v1/families",
        headers=auth_header(OWNER_ID),
        json={"name": "Valid name", "unexpected": True},
    )
    assert_envelope(response, 422, "VALIDATION_ERROR")


def test_viewer_write_returns_403_envelope(client):
    response = client.patch(
        f"/api/v1/families/{FAMILY_ID}",
        headers=auth_header(VIEWER_ID),
        json={"name": "Viewer change"},
    )
    body = assert_envelope(response, 403, "FORBIDDEN")
    assert (
        "owner" in body["error"]["message"].lower()
        or "permission" in body["error"]["message"].lower()
    )


def test_request_id_header_is_echoed(client):
    response = client.get(
        "/api/v1/families",
        headers={**auth_header(OWNER_ID), "X-Request-ID": "test-request-id-123"},
    )
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "test-request-id-123"


def test_request_id_echoed_on_error_envelope(client):
    response = client.get(
        "/api/v1/does-not-exist", headers={"X-Request-ID": "error-request-id-456"}
    )
    body = assert_envelope(response, 404, "NOT_FOUND")
    assert response.headers["X-Request-ID"] == "error-request-id-456"
    assert body["request_id"] == "error-request-id-456"


def test_unhandled_error_returns_500_envelope(client, fake_gateway):
    async def boom(*args, **kwargs):
        raise RuntimeError("secret internal detail")

    fake_gateway.select = boom  # type: ignore[method-assign]
    response = client.get("/api/v1/families", headers=auth_header(OWNER_ID))
    body = assert_envelope(response, 500, "INTERNAL_ERROR")
    assert "secret internal detail" not in body["error"]["message"]
    assert body["error"]["details"] is None


def test_json_log_record_uses_request_id():
    from app.logging import JsonFormatter, RequestContextFilter, request_id_var

    token = request_id_var.set("log-request-id-789")
    try:
        record = logging.LogRecord(
            "arogya.test", logging.INFO, __file__, 1, "hello world", (), None
        )
        RequestContextFilter().filter(record)
        payload = json.loads(JsonFormatter().format(record))
    finally:
        request_id_var.reset(token)
    assert payload["request_id"] == "log-request-id-789"
    assert payload["message"] == "hello world"
    assert payload["level"] == "INFO"
    assert "timestamp" in payload
    assert payload["logger"] == "arogya.test"
