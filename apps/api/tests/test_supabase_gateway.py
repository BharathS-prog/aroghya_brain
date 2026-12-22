"""HTTP-level tests for the real SupabaseGateway over httpx.MockTransport."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.deps import get_supabase
from app.errors import (
    AuthError,
    DatabaseError,
    ForbiddenError,
    StorageError,
    SupabaseNotConfiguredError,
)
from app.main import create_app
from app.services.ocr import OCRResult
from app.supabase import SupabaseGateway, build_gateway
from tests.conftest import (
    FAMILY_ID,
    MEMBER_APPA,
    OWNER_ID,
    auth_header,
    make_settings,
    now_iso,
)

pytestmark = pytest.mark.anyio

BASE_URL = "https://test-project.supabase.co"
Handler = Callable[[httpx.Request], httpx.Response]


def make_gateway(
    handler: Handler,
    *,
    settings: Settings | None = None,
    token: str = "user-access-token",
) -> tuple[SupabaseGateway, list[httpx.Request]]:
    requests: list[httpx.Request] = []

    def recording_handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return handler(request)

    transport = httpx.MockTransport(recording_handler)
    gateway = SupabaseGateway(
        settings or make_settings(),
        token,
        transport=transport,
    )
    return gateway, requests


def json_response(payload: Any, status_code: int = 200, headers: dict[str, str] | None = None):
    return httpx.Response(status_code, json=payload, headers=headers)


# ---------------------------------------------------------------------------
# PostgREST filters
# ---------------------------------------------------------------------------
async def test_select_sends_filters_headers_and_order():
    rows = [{"id": "doc-1", "title": "Report"}]
    gateway, requests = make_gateway(lambda request: json_response(rows))

    result = await gateway.select(
        "documents",
        columns="id,title",
        eq={
            "member_id": "a0000000-0000-4000-8000-000000000001",
            "file_hash": "abc123",
            "doc_date": None,
            "is_deleted": False,
            "title": 'HbA1c "fasting", report',
        },
        in_={"status": ["uploaded", "needs", "with space", 'a"b']},
        order="created_at.desc",
        limit=5,
    )

    assert result == rows
    assert len(requests) == 1
    request = requests[0]
    assert request.method == "GET"
    assert request.url.path == "/rest/v1/documents"
    assert request.headers["apikey"] == "test-anon-key"
    assert request.headers["Authorization"] == "Bearer user-access-token"
    assert request.headers["Accept"] == "application/json"

    params = request.url.params
    assert params["select"] == "id,title"
    assert params["member_id"] == "eq.a0000000-0000-4000-8000-000000000001"
    assert params["file_hash"] == "eq.abc123"
    assert params["doc_date"] == "is.null"
    assert params["is_deleted"] == "eq.false"
    assert params["title"] == 'eq."HbA1c \\"fasting\\", report"'
    assert params["status"] == 'in.(uploaded,needs,"with space","a\\"b")'
    assert params["order"] == "created_at.desc"
    assert params["limit"] == "5"


async def test_select_escapes_backslashes_in_filter_values():
    gateway, requests = make_gateway(lambda request: json_response([]))

    await gateway.select("family_members", eq={"display_name": r"back\slash"})

    assert requests[0].url.params["display_name"] == r'eq."back\\slash"'


async def test_select_returns_empty_list_for_empty_or_non_list_response():
    gateway, _ = make_gateway(lambda request: httpx.Response(204))
    assert await gateway.select("families") == []

    gateway, _ = make_gateway(lambda request: json_response({"not": "a list"}))
    assert await gateway.select("families") == []


async def test_insert_sends_rows_with_representation_and_normalizes_response():
    gateway, requests = make_gateway(
        lambda request: json_response([{"id": "new-1", "name": "Family"}], status_code=201)
    )

    rows = await gateway.insert("families", {"name": "Family"})

    assert rows == [{"id": "new-1", "name": "Family"}]
    request = requests[0]
    assert request.method == "POST"
    assert request.url.path == "/rest/v1/families"
    assert request.headers["Content-Type"] == "application/json"
    assert request.headers["Prefer"] == "return=representation"
    assert json.loads(request.content) == [{"name": "Family"}]

    gateway, _ = make_gateway(lambda request: json_response({"id": "single"}))
    assert await gateway.insert("families", [{"name": "A"}]) == [{"id": "single"}]

    gateway, _ = make_gateway(lambda request: httpx.Response(201))
    assert await gateway.insert("families", {"name": "A"}) == []


async def test_update_and_delete_require_filter_and_send_it():
    gateway, requests = make_gateway(
        lambda request: json_response([{"id": MEMBER_APPA, "nickname": "Appa"}])
    )

    with pytest.raises(DatabaseError):
        await gateway.update("family_members", {"nickname": "X"}, eq={})
    with pytest.raises(DatabaseError):
        await gateway.delete("family_members", eq={})
    assert requests == []

    updated = await gateway.update(
        "family_members",
        {"nickname": "Appa"},
        eq={"id": MEMBER_APPA, "family_id": FAMILY_ID},
    )
    assert updated == [{"id": MEMBER_APPA, "nickname": "Appa"}]
    patch = requests[0]
    assert patch.method == "PATCH"
    assert patch.url.path == "/rest/v1/family_members"
    assert patch.url.params["id"] == f"eq.{MEMBER_APPA}"
    assert patch.url.params["family_id"] == f"eq.{FAMILY_ID}"
    assert "select" not in patch.url.params
    assert patch.headers["Prefer"] == "return=representation"
    assert json.loads(patch.content) == {"nickname": "Appa"}

    deleted = await gateway.delete("family_members", eq={"id": MEMBER_APPA})
    assert deleted == [{"id": MEMBER_APPA, "nickname": "Appa"}]
    remove = requests[1]
    assert remove.method == "DELETE"
    assert remove.url.params["id"] == f"eq.{MEMBER_APPA}"
    assert "select" not in remove.url.params
    assert remove.headers["Prefer"] == "return=representation"


# ---------------------------------------------------------------------------
# Storage upload and signed URLs
# ---------------------------------------------------------------------------
async def test_storage_upload_sends_bytes_and_quoted_path():
    gateway, requests = make_gateway(lambda request: json_response({"Key": "documents/a"}))

    await gateway.upload_object(
        "documents",
        "family one/member/report 1.pdf",
        b"%PDF-1.4 bytes",
        "application/pdf",
    )

    request = requests[0]
    assert request.method == "POST"
    assert request.url.raw_path.decode() == (
        "/storage/v1/object/documents/family%20one/member/report%201.pdf"
    )
    assert request.content == b"%PDF-1.4 bytes"
    assert request.headers["Content-Type"] == "application/pdf"
    assert request.headers["x-upsert"] == "false"
    assert request.headers["apikey"] == "test-anon-key"
    assert request.headers["Authorization"] == "Bearer user-access-token"


async def test_storage_upload_maps_409_to_storage_error():
    gateway, _ = make_gateway(
        lambda request: json_response(
            {"statusCode": "409", "error": "Duplicate", "message": "The resource already exists"},
            status_code=409,
        )
    )

    with pytest.raises(StorageError) as exc_info:
        await gateway.upload_object("documents", "a/b.pdf", b"x", "application/pdf")

    assert exc_info.value.details == {"upstream_status": 409}
    assert "409" in exc_info.value.message


async def test_delete_object_sends_delete_with_quoted_path():
    gateway, requests = make_gateway(lambda request: json_response({}))

    await gateway.delete_object("documents", "family/member/file name.pdf")

    request = requests[0]
    assert request.method == "DELETE"
    assert request.url.raw_path.decode() == (
        "/storage/v1/object/documents/family/member/file%20name.pdf"
    )


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (
            {
                "signedURL": "https://cdn.example.com/storage/v1/object/sign/documents/a/b.pdf?token=t"
            },
            "https://cdn.example.com/storage/v1/object/sign/documents/a/b.pdf?token=t",
        ),
        (
            {"signedURL": "/storage/v1/object/sign/documents/a/b.pdf?token=t"},
            f"{BASE_URL}/storage/v1/object/sign/documents/a/b.pdf?token=t",
        ),
        (
            {"signedURL": "/object/sign/documents/a/b.pdf?token=t"},
            f"{BASE_URL}/storage/v1/object/sign/documents/a/b.pdf?token=t",
        ),
        (
            {"signedUrl": "object/sign/documents/a/b.pdf?token=t"},
            f"{BASE_URL}/storage/v1/object/sign/documents/a/b.pdf?token=t",
        ),
        (
            {"signed_url": "/storage/v1/object/sign/documents/a/b.pdf?token=t"},
            f"{BASE_URL}/storage/v1/object/sign/documents/a/b.pdf?token=t",
        ),
    ],
)
async def test_create_signed_url_parses_every_response_shape(payload, expected):
    gateway, requests = make_gateway(lambda request: json_response(payload))

    url = await gateway.create_signed_url("documents", "a/b.pdf", 600)

    assert url == expected
    request = requests[0]
    assert request.method == "POST"
    assert request.url.path == "/storage/v1/object/sign/documents/a/b.pdf"
    assert request.headers["Content-Type"] == "application/json"
    assert json.loads(request.content) == {"expiresIn": 600}


async def test_create_signed_url_quotes_path_and_rejects_bad_responses():
    gateway, requests = make_gateway(
        lambda request: json_response({"signedURL": "/object/sign/documents/x?token=t"})
    )
    await gateway.create_signed_url("documents", "family/member/file name.pdf", 60)
    assert requests[0].url.raw_path.decode() == (
        "/storage/v1/object/sign/documents/family/member/file%20name.pdf"
    )

    for payload in ({}, {"signedURL": ""}, {"signedURL": 123}, None, ["x"]):
        gateway, _ = make_gateway(lambda request, payload=payload: json_response(payload))
        with pytest.raises(StorageError, match="signed URL"):
            await gateway.create_signed_url("documents", "a/b.pdf", 60)


async def test_non_json_storage_response_raises_storage_error():
    gateway, _ = make_gateway(
        lambda request: httpx.Response(
            200, content=b"<html>bad gateway</html>", headers={"Content-Type": "text/html"}
        )
    )

    with pytest.raises(StorageError):
        await gateway.create_signed_url("documents", "a/b.pdf", 60)


# ---------------------------------------------------------------------------
# Upstream errors
# ---------------------------------------------------------------------------
async def test_401_raises_auth_error():
    gateway, _ = make_gateway(
        lambda request: json_response({"message": "JWT expired"}, status_code=401)
    )

    with pytest.raises(AuthError) as exc_info:
        await gateway.select("families")

    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "AUTH_ERROR"
    assert exc_info.value.headers == {"WWW-Authenticate": "Bearer"}


async def test_403_raises_forbidden_error():
    gateway, _ = make_gateway(
        lambda request: json_response({"message": "row-level security"}, status_code=403)
    )

    with pytest.raises(ForbiddenError) as exc_info:
        await gateway.select("families")

    assert exc_info.value.status_code == 403
    assert exc_info.value.code == "FORBIDDEN"


async def test_409_raises_database_error_with_upstream_status():
    gateway, _ = make_gateway(
        lambda request: json_response(
            {"code": "23505", "message": "duplicate key value violates unique constraint"},
            status_code=409,
        )
    )

    with pytest.raises(DatabaseError) as exc_info:
        await gateway.insert("documents", {"file_hash": "same"})

    error = exc_info.value
    assert error.status_code == 502
    assert error.code == "DATABASE_ERROR"
    assert error.upstream_status == 409
    assert error.details == {"upstream_status": 409}
    assert "23505" in error.message


async def test_401_and_403_on_storage_raise_auth_and_forbidden():
    for status_code, error_cls in ((401, AuthError), (403, ForbiddenError)):
        gateway, _ = make_gateway(
            lambda request, status_code=status_code: json_response(
                {"message": "denied"}, status_code=status_code
            )
        )
        with pytest.raises(error_cls):
            await gateway.upload_object("documents", "a/b.pdf", b"x", "application/pdf")


async def test_other_errors_and_network_failures_map_to_service_errors():
    gateway, _ = make_gateway(lambda request: json_response({"message": "boom"}, status_code=500))
    with pytest.raises(DatabaseError) as exc_info:
        await gateway.select("families")
    assert exc_info.value.upstream_status == 500
    assert exc_info.value.details == {"upstream_status": 500}
    assert "500" in exc_info.value.message

    gateway, _ = make_gateway(lambda request: json_response({"message": "boom"}, status_code=500))
    with pytest.raises(StorageError):
        await gateway.upload_object("documents", "a/b.pdf", b"x", "application/pdf")


async def test_invalid_json_postgrest_response_raises_database_error():
    gateway, _ = make_gateway(
        lambda request: httpx.Response(
            200, content=b"not json", headers={"Content-Type": "text/plain"}
        )
    )

    with pytest.raises(DatabaseError, match="not JSON"):
        await gateway.select("families")


async def test_network_error_raises_service_error():
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    gateway, _ = make_gateway(fail)
    with pytest.raises(DatabaseError, match="Supabase request failed"):
        await gateway.select("families")

    gateway, _ = make_gateway(fail)
    with pytest.raises(StorageError, match="Supabase request failed"):
        await gateway.upload_object("documents", "a/b.pdf", b"x", "application/pdf")


def test_build_gateway_requires_configuration():
    with pytest.raises(SupabaseNotConfiguredError):
        build_gateway(make_settings(supabase_url="", supabase_anon_key=""), "token")


# ---------------------------------------------------------------------------
# Real gateway wired into the API routes
# ---------------------------------------------------------------------------
class StaticOCR:
    def extract(self, data: bytes, content_type: str, filename: str) -> OCRResult:
        return OCRResult(text="TSH 8.6 HIGH", confidence=0.95, method="test_fake", pages=1)


class FakePostgrest:
    """Tiny in-memory PostgREST + Storage responder behind MockTransport."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.members = [
            {
                "id": MEMBER_APPA,
                "family_id": FAMILY_ID,
                "display_name": "Krishnamurthy R",
                "relation": "father",
            }
        ]
        self.family_users = [
            {"family_id": FAMILY_ID, "user_id": OWNER_ID, "role": "owner"},
        ]
        self.documents: list[dict[str, Any]] = []
        self.objects: dict[str, bytes] = {}
        self.fail_insert_with_409 = False

    def _filter(self, rows: list[dict[str, Any]], request: httpx.Request) -> list[dict[str, Any]]:
        for key, value in request.url.params.multi_items():
            if key in {"select", "order", "limit"}:
                continue
            if value == "is.null":
                rows = [row for row in rows if row.get(key) is None]
            elif value.startswith("eq."):
                wanted = value[3:]
                rows = [row for row in rows if str(row.get(key)) == wanted]
            elif value.startswith("in.(") and value.endswith(")"):
                wanted = {item.strip('"') for item in value[4:-1].split(",")}
                rows = [row for row in rows if str(row.get(key)) in wanted]
        return rows

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path

        if path == "/rest/v1/family_users" and request.method == "GET":
            return json_response(self._filter(self.family_users, request))
        if path == "/rest/v1/family_members" and request.method == "GET":
            cols = request.url.params.get("select", "*")
            rows = self._filter(self.members, request)
            if cols != "*":
                keep = [col.strip() for col in cols.split(",")]
                rows = [{key: row[key] for key in keep if key in row} for row in rows]
            return json_response(rows)
        if path == "/rest/v1/pilot_profiles" and request.method == "GET":
            # Legacy accounts have no pilot profile row; pilot limits stay off.
            return json_response([])
        if path == "/rest/v1/documents" and request.method == "GET":
            return json_response(self._filter(self.documents, request))
        if path == "/rest/v1/documents" and request.method == "POST":
            if self.fail_insert_with_409:
                return json_response(
                    {"code": "23505", "message": "duplicate key value"}, status_code=409
                )
            payload = json.loads(request.content)[0]
            row = {
                "id": "d0000000-0000-4000-8000-000000000010",
                **payload,
                "created_at": now_iso(),
                "updated_at": now_iso(),
            }
            self.documents.append(row)
            return json_response([row], status_code=201)
        if path == "/rest/v1/documents" and request.method == "PATCH":
            payload = json.loads(request.content)
            matched = self._filter(self.documents, request)
            for row in matched:
                row.update(payload)
            return json_response(matched)

        if path.startswith("/storage/v1/object/sign/documents/") and request.method == "POST":
            object_path = path.removeprefix("/storage/v1/object/sign/documents/")
            if object_path not in self.objects:
                return json_response({"message": "not found"}, status_code=404)
            return json_response({"signedURL": f"/object/sign/documents/{object_path}?token=t"})
        if path.startswith("/storage/v1/object/documents/"):
            object_path = path.removeprefix("/storage/v1/object/documents/")
            if request.method == "POST":
                self.objects[object_path] = request.content
                return json_response({"Key": f"documents/{object_path}"})
            if request.method == "DELETE":
                self.objects.pop(object_path, None)
                return json_response({})
        return json_response({"message": f"unexpected {request.method} {path}"}, status_code=500)


def _client_with_real_gateway(handler: Handler) -> TestClient:
    settings = make_settings()
    gateway = SupabaseGateway(
        settings,
        "user-access-token",
        transport=httpx.MockTransport(handler),
    )
    application = create_app(settings)
    application.state.ocr_service = StaticOCR()
    application.dependency_overrides[get_supabase] = lambda: gateway
    return TestClient(application, raise_server_exceptions=False)


def test_api_upload_and_signed_url_through_real_gateway():
    handler = FakePostgrest()
    with _client_with_real_gateway(handler) as client:
        headers = auth_header(OWNER_ID)
        response = client.post(
            "/api/v1/documents/upload",
            headers=headers,
            data={
                "family_id": FAMILY_ID,
                "member_id": MEMBER_APPA,
                "doc_type": "lab_report",
                "title": "Appa report",
                "language": "en",
            },
            files={"file": ("report.pdf", b"%PDF-1.4 real gateway", "application/pdf")},
        )
        assert response.status_code == 202, response.text
        body = response.json()
        assert body["status"] == "processing"
        assert len(handler.objects) == 1

        document_id = body["id"]
        # TestClient runs the OCR background task through the real gateway.
        assert handler.documents[0]["status"] == "uploaded"
        assert handler.documents[0]["ocr_text"] == "TSH 8.6 HIGH"

        signed = client.get(f"/api/v1/documents/{document_id}/signed-url", headers=headers)
        assert signed.status_code == 200, signed.text
        assert signed.json()["url"].startswith(
            f"{BASE_URL}/storage/v1/object/sign/documents/{FAMILY_ID}/{MEMBER_APPA}/"
        )

        # Uploading the same bytes again returns the duplicate from PostgREST.
        duplicate = client.post(
            "/api/v1/documents/upload",
            headers=headers,
            data={
                "family_id": FAMILY_ID,
                "member_id": MEMBER_APPA,
                "doc_type": "lab_report",
                "title": "Duplicate",
                "language": "en",
            },
            files={"file": ("report.pdf", b"%PDF-1.4 real gateway", "application/pdf")},
        )
        assert duplicate.status_code == 409, duplicate.text
        assert duplicate.json()["error"]["code"] == "DUPLICATE_DOCUMENT"
        assert duplicate.json()["error"]["details"]["document"]["id"] == document_id
        assert len(handler.objects) == 1

    stored_upload = [
        request
        for request in handler.requests
        if request.method == "POST" and request.url.path.startswith("/storage/v1/object/documents/")
    ]
    assert len(stored_upload) == 1
    assert stored_upload[0].headers["Authorization"] == "Bearer user-access-token"


def test_api_upload_maps_postgrest_409_on_insert_and_removes_stored_file():
    handler = FakePostgrest()
    handler.documents.append(
        {
            "id": "d0000000-0000-4000-8000-000000000099",
            "family_id": FAMILY_ID,
            "member_id": MEMBER_APPA,
            "uploaded_by": OWNER_ID,
            "doc_type": "lab_report",
            "title": "Existing",
            "language": "en",
            "status": "uploaded",
            "source_file_path": f"documents/{FAMILY_ID}/{MEMBER_APPA}/old.pdf",
            "file_hash": hashlib.sha256(b"%PDF-1.4 race").hexdigest(),
            "created_at": now_iso(),
            "updated_at": now_iso(),
        }
    )
    # The pre-insert duplicate lookup misses; the insert then hits the unique index.
    original_call = handler.__call__
    state = {"missed_select": False}

    def racing_handler(request: httpx.Request) -> httpx.Response:
        if (
            request.url.path == "/rest/v1/documents"
            and request.method == "GET"
            and not state["missed_select"]
        ):
            state["missed_select"] = True
            handler.requests.append(request)
            return json_response([])
        if request.url.path == "/rest/v1/documents" and request.method == "POST":
            handler.fail_insert_with_409 = True
        return original_call(request)

    with _client_with_real_gateway(racing_handler) as client:
        response = client.post(
            "/api/v1/documents/upload",
            headers=auth_header(OWNER_ID),
            data={
                "family_id": FAMILY_ID,
                "member_id": MEMBER_APPA,
                "doc_type": "lab_report",
                "title": "Race",
                "language": "en",
            },
            files={"file": ("race.pdf", b"%PDF-1.4 race", "application/pdf")},
        )

    assert response.status_code == 409, response.text
    body = response.json()
    assert body["error"]["code"] == "DUPLICATE_DOCUMENT"
    assert body["error"]["details"]["document"]["id"] == "d0000000-0000-4000-8000-000000000099"
    # The newly uploaded copy was deleted after the failed row insert.
    assert handler.objects == {}
    delete_requests = [
        request
        for request in handler.requests
        if request.method == "DELETE"
        and request.url.path.startswith("/storage/v1/object/documents/")
    ]
    assert len(delete_requests) == 1


async def test_rpc_posts_params_to_postgrest_function():
    gateway, requests = make_gateway(
        lambda request: json_response({"lab_results": 2, "medications": 1})
    )

    result = await gateway.rpc(
        "save_document_extraction",
        {"p_family_id": FAMILY_ID, "p_lab_results": [{"test_name": "HbA1c"}]},
    )

    assert result == {"lab_results": 2, "medications": 1}
    assert len(requests) == 1
    request = requests[0]
    assert request.method == "POST"
    assert request.url.path == "/rest/v1/rpc/save_document_extraction"
    assert request.headers["Authorization"] == "Bearer user-access-token"
    assert json.loads(request.content) == {
        "p_family_id": FAMILY_ID,
        "p_lab_results": [{"test_name": "HbA1c"}],
    }
