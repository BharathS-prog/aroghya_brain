"""Phase 7 tests: security matrix, upload hardening, privacy and clinical review."""

from __future__ import annotations

import hashlib
import io
import json
import logging
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.agents.care_action import CareActionAgent
from app.agents.clinical_review import (
    UNREVIEWED_NOTICE,
    is_reviewed,
    review_status,
    unreviewed_follow_ups,
    unreviewed_interaction_rules,
    unreviewed_kb_notes,
    unreviewed_lab_ranges,
)
from app.agents.guidance import (
    GUIDANCE_LINE_EN,
    contains_forbidden_medical_wording,
)
from app.agents.lab_expert import LabRangeTable, get_range_table
from app.agents.medicine_safety import MedicineSafetyAgent
from app.agents.rule_parser import rule_extract_document
from app.agents.trend_risk import TrendRiskAgent
from app.deps import get_auth_admin, get_public_gateway, get_supabase
from app.errors import OCRError, StorageError, ValidationAppError
from app.llm.router import LLMRouter, build_providers
from app.logging import JsonFormatter, safe_log_path
from app.main import create_app
from app.services.documents import validate_and_clean_upload
from app.services.ocr import OCRResult
from tests.conftest import (
    EDITOR_ID,
    FAMILY_ID,
    MEMBER_AMMA,
    MEMBER_APPA,
    MEMBER_PAATTI,
    OTHER_FAMILY_ID,
    OUTSIDER_ID,
    OWNER_ID,
    VIEWER_ID,
    FakeEmbeddings,
    auth_header,
    make_settings,
    unit_vector,
)

ROOT = Path(__file__).resolve().parents[3]
DOC_ID = "d1000000-0000-4000-8000-0000000000a1"


class StaticOCR:
    def __init__(self, *, text: str = "TSH 8.6 HIGH", confidence: float = 0.95):
        self.text = text
        self.confidence = confidence

    def extract(self, data: bytes, content_type: str, filename: str) -> OCRResult:
        return OCRResult(
            text=self.text,
            confidence=self.confidence,
            method="test_fake",
            pages=1,
        )


class LeakingFailingOCR:
    """OCR stub whose exception text contains fake health data for log tests."""

    def extract(self, data: bytes, content_type: str, filename: str) -> OCRResult:
        raise OCRError("SENSITIVE_OCR HbA1c 7.8 Krishnamurthy")


def _upload(
    client: TestClient,
    *,
    headers: dict[str, str],
    file_bytes: bytes,
    family_id: str = FAMILY_ID,
    member_id: str = MEMBER_APPA,
    filename: str = "report.pdf",
    content_type: str = "application/pdf",
    doc_type: str = "lab_report",
    title: str = "Report",
):
    return client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data={
            "family_id": family_id,
            "member_id": member_id,
            "doc_type": doc_type,
            "title": title,
            "language": "en",
            "doc_date": "2026-12-01",
        },
        files={"file": (filename, file_bytes, content_type)},
    )


def _seed_document(gateway, *, with_storage: bool = False) -> str:
    relative = f"{FAMILY_ID}/{MEMBER_APPA}/stored.pdf"
    gateway.add(
        "documents",
        id=DOC_ID,
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        doc_type="lab_report",
        title="Stored report",
        language="en",
        status="uploaded",
        source_file_path=f"documents/{relative}",
        file_hash="hash-doc",
        file_name="stored.pdf",
        mime_type="application/pdf",
    )
    gateway.add(
        "lab_results",
        id="lab-p7",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        document_id=DOC_ID,
        test_name="HbA1c",
        test_code="HBA1C",
        value_numeric=7.8,
        unit="%",
        flag="high",
        measured_at="2026-11-18",
        confirmed_by_user=False,
    )
    if with_storage:
        gateway.storage[("documents", relative)] = (b"%PDF-1.4\n", "application/pdf")
    return DOC_ID


def _seed_emergency(gateway) -> None:
    for row in gateway.tables["family_members"]:
        if row["id"] == MEMBER_APPA:
            row["emergency_contact_name"] = "Lakshmi K"
            row["emergency_contact_phone"] = "+91-9000000002"
    gateway.add(
        "medications",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        name="Metformin",
        dosage="500 mg",
        frequency="Twice daily",
        is_active=True,
    )


def _seed_medicine_safety(gateway) -> None:
    gateway.add(
        "family_members",
        id=MEMBER_PAATTI,
        family_id=FAMILY_ID,
        display_name="Saraswathi",
        nickname="Paatti",
        relation="grandmother",
        date_of_birth="1950-01-05",
        gender="female",
        conditions=["osteoarthritis", "hypertension", "ckd_stage_3"],
        allergies=["sulfa_drugs"],
        family_history=[],
        preferred_language="ta",
    )
    gateway.add(
        "medications",
        id="med-p7-amlo",
        family_id=FAMILY_ID,
        member_id=MEMBER_PAATTI,
        name="Amlodipine",
        dosage="5 mg",
        is_active=True,
    )
    gateway.add(
        "medications",
        id="med-p7-ibu",
        family_id=FAMILY_ID,
        member_id=MEMBER_PAATTI,
        name="Ibuprofen",
        dosage="400 mg",
        is_active=True,
    )
    gateway.add(
        "knowledge_chunks",
        chunk_id="kb-p7-nsaid",
        title="NSAIDs in older adults with chronic kidney disease",
        category="elder_caution",
        source="Arogya Brain note",
        content="NSAIDs can reduce kidney blood flow in older adults with CKD.",
        embedding=unit_vector(0),
    )


# ---------------------------------------------------------------------------
# Privacy: consent versioning, grant, withdrawal and export
# ---------------------------------------------------------------------------
def test_consent_versioning_grant_withdraw_and_export(client, fake_gateway):
    current = "2026-12-22"

    initial = client.get("/api/v1/me/consents", headers=auth_header(OWNER_ID))
    assert initial.status_code == 200, initial.text
    body = initial.json()
    assert body["notice_version"] == current
    assert body["active"] is False
    assert body["latest"] is None
    assert body["history"] == []

    wrong_version = client.post(
        "/api/v1/me/consents",
        headers=auth_header(OWNER_ID),
        json={"notice_version": "old-2025-01-01"},
    )
    assert wrong_version.status_code == 422
    assert wrong_version.json()["error"]["code"] == "VALIDATION_ERROR"
    assert wrong_version.json()["error"]["details"]["current_notice_version"] == current

    first = client.post(
        "/api/v1/me/consents",
        headers=auth_header(OWNER_ID),
        json={"notice_version": current},
    )
    assert first.status_code == 201, first.text
    first_body = first.json()
    assert first_body["user_id"] == OWNER_ID
    assert first_body["notice_version"] == current
    assert first_body["purpose"] == "health_data_processing"
    assert first_body["granted"] is True
    assert first_body["withdrawn_at"] is None
    assert first_body["granted_at"]

    active = client.get("/api/v1/me/consents", headers=auth_header(OWNER_ID)).json()
    assert active["active"] is True
    assert active["latest"]["id"] == first_body["id"]

    # Granting again supersedes the earlier active row.
    second = client.post(
        "/api/v1/me/consents",
        headers=auth_header(OWNER_ID),
        json={"notice_version": current},
    )
    assert second.status_code == 201
    second_body = second.json()
    history = client.get("/api/v1/me/consents", headers=auth_header(OWNER_ID)).json()
    assert len(history["history"]) == 2
    superseded = next(row for row in history["history"] if row["id"] == first_body["id"])
    assert superseded["withdrawn_at"] is not None
    assert history["latest"]["id"] == second_body["id"]

    exported = client.get("/api/v1/me/export", headers=auth_header(OWNER_ID))
    assert exported.status_code == 200
    export_body = exported.json()
    assert len(export_body["consents"]) == 2
    assert all(row["user_id"] == OWNER_ID for row in export_body["consents"])

    withdrawn = client.delete("/api/v1/me/consents", headers=auth_header(OWNER_ID))
    assert withdrawn.status_code == 200, withdrawn.text
    assert withdrawn.json()["withdrawn"] is True
    assert withdrawn.json()["withdrawn_count"] == 1
    assert withdrawn.json()["withdrawn_at"]

    after = client.get("/api/v1/me/consents", headers=auth_header(OWNER_ID)).json()
    assert after["active"] is False
    assert after["latest"]["withdrawn_at"] is not None

    again = client.delete("/api/v1/me/consents", headers=auth_header(OWNER_ID))
    assert again.status_code == 200
    assert again.json()["withdrawn"] is False
    assert again.json()["withdrawn_count"] == 0

    for method in ("get", "post", "delete"):
        if method == "post":
            unauth = client.post("/api/v1/me/consents", json={"notice_version": current})
        else:
            unauth = getattr(client, method)("/api/v1/me/consents")
        assert unauth.status_code == 401
        assert unauth.json()["error"]["code"] == "AUTH_ERROR"


def test_delete_my_data_removes_all_rows_files_embeddings_and_consents(
    api_app, client, fake_gateway
):
    relative = f"{FAMILY_ID}/{MEMBER_APPA}/owned.pdf"
    fake_gateway.storage[("documents", relative)] = (b"%PDF-1.4\n", "application/pdf")
    fake_gateway.add(
        "documents",
        id="doc-owned-p7",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        source_file_path=f"documents/{relative}",
    )
    fake_gateway.add(
        "family_members",
        id="m-owner-p7",
        family_id=FAMILY_ID,
        display_name="Owner member",
        relation="self",
        user_id=OWNER_ID,
    )
    fake_gateway.add(
        "lab_results",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        test_name="HbA1c",
        value_numeric=7.8,
    )
    fake_gateway.add(
        "medications", family_id=FAMILY_ID, member_id=MEMBER_APPA, name="Metformin", is_active=True
    )
    fake_gateway.add(
        "reminders",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        title="Reminder",
        schedule_cron="0 9 * * *",
    )
    fake_gateway.add(
        "vitals", family_id=FAMILY_ID, member_id=MEMBER_APPA, metric="bp", value_numeric=130
    )
    fake_gateway.add(
        "memory_embeddings",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        source_type="document",
        source_id="doc-owned-p7",
        content="HbA1c 7.8",
        embedding=unit_vector(0),
    )
    fake_gateway.add(
        "emergency_share_links",
        id="link-p7",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        token_hash="hash-p7",
    )
    fake_gateway.add(
        "emergency_access_logs",
        link_id="link-p7",
        family_id=FAMILY_ID,
        accessed_at="2026-12-22T10:00:00+00:00",
    )
    fake_gateway.add("notifications", family_id=FAMILY_ID, member_id=MEMBER_APPA, title="Alert")
    fake_gateway.add(
        "chat_messages", family_id=FAMILY_ID, member_id=MEMBER_APPA, user_id=OWNER_ID, message="Hi"
    )
    fake_gateway.add(
        "agent_runs", family_id=FAMILY_ID, member_id=MEMBER_APPA, run_type="document_upload"
    )
    fake_gateway.add(
        "consents",
        user_id=OWNER_ID,
        notice_version="2026-12-22",
        purpose="health_data_processing",
        granted=True,
        granted_at="2026-12-22T09:00:00+00:00",
    )
    fake_gateway.add("family_users", family_id=OTHER_FAMILY_ID, user_id=OWNER_ID, role="viewer")

    response = client.delete("/api/v1/me", headers=auth_header(OWNER_ID))
    assert response.status_code == 200, response.text
    assert fake_gateway.deleted_auth_users == [OWNER_ID]
    assert ("documents", relative) in fake_gateway.deleted_objects
    assert ("documents", relative) not in fake_gateway.storage

    assert not any(row["id"] == FAMILY_ID for row in fake_gateway.tables["families"])
    assert any(row["id"] == OTHER_FAMILY_ID for row in fake_gateway.tables["families"])
    for table, rows in fake_gateway.tables.items():
        if table == "families":
            continue
        assert not any(
            str(row.get("family_id")) == FAMILY_ID for row in rows
        ), f"row left in {table}"
    assert not any(row.get("user_id") == OWNER_ID for row in fake_gateway.tables["consents"])
    assert not any(
        row.get("family_id") == OTHER_FAMILY_ID and row.get("user_id") == OWNER_ID
        for row in fake_gateway.tables["family_users"]
    )


# ---------------------------------------------------------------------------
# Retention: delete raw upload after OCR when the family opts in
# ---------------------------------------------------------------------------
def test_family_can_enable_delete_raw_uploads_after_ocr(api_app, client, fake_gateway):
    api_app.state.ocr_service = StaticOCR()

    denied = client.patch(
        f"/api/v1/families/{FAMILY_ID}",
        headers=auth_header(VIEWER_ID),
        json={"delete_raw_uploads_after_ocr": True},
    )
    assert denied.status_code == 403

    patched = client.patch(
        f"/api/v1/families/{FAMILY_ID}",
        headers=auth_header(OWNER_ID),
        json={"delete_raw_uploads_after_ocr": True},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["delete_raw_uploads_after_ocr"] is True

    pdf = b"%PDF-1.4\n% synthetic report for retention test\n"
    created = _upload(client, headers=auth_header(OWNER_ID), file_bytes=pdf)
    assert created.status_code == 202, created.text
    stored_path = created.json()["source_file_path"]
    relative = stored_path.removeprefix("documents/")
    assert ("documents", relative) in fake_gateway.deleted_objects
    assert ("documents", relative) not in fake_gateway.storage
    row = next(r for r in fake_gateway.tables["documents"] if r["id"] == created.json()["id"])
    assert row["source_file_path"] is None
    assert row["ocr_text"] == "TSH 8.6 HIGH"
    assert row["status"] == "uploaded"

    # With the default (off) the file stays in storage.
    off = client.patch(
        f"/api/v1/families/{FAMILY_ID}",
        headers=auth_header(OWNER_ID),
        json={"delete_raw_uploads_after_ocr": False},
    )
    assert off.status_code == 200
    kept = _upload(
        client,
        headers=auth_header(OWNER_ID),
        file_bytes=b"%PDF-1.4\n% synthetic report kept\n",
        title="Kept report",
    )
    assert kept.status_code == 202
    kept_relative = kept.json()["source_file_path"].removeprefix("documents/")
    assert ("documents", kept_relative) in fake_gateway.storage


# ---------------------------------------------------------------------------
# Upload hardening: magic bytes, executables, EXIF strip, size limits
# ---------------------------------------------------------------------------
def test_upload_rejects_executables_and_fake_documents(client, fake_gateway):
    executable = _upload(
        client,
        headers=auth_header(OWNER_ID),
        file_bytes=b"MZ\x90\x00\x03\x00\x00\x00fake exe",
        filename="report.pdf",
        content_type="application/pdf",
    )
    assert executable.status_code == 415
    assert executable.json()["error"]["code"] == "UNSUPPORTED_FILE"

    script = _upload(
        client,
        headers=auth_header(OWNER_ID),
        file_bytes=b"#!/bin/sh\necho hello\n",
        filename="notes.png",
        content_type="image/png",
    )
    assert script.status_code == 415

    fake_pdf = _upload(
        client,
        headers=auth_header(OWNER_ID),
        file_bytes=b"plain text labelled as a pdf",
        filename="report.pdf",
        content_type="application/pdf",
    )
    assert fake_pdf.status_code == 415
    assert fake_pdf.json()["error"]["code"] == "UNSUPPORTED_FILE"

    # A JPEG renamed as PNG must fail the real content check.
    buffer = io.BytesIO()
    Image.new("RGB", (30, 20), "white").save(buffer, format="JPEG")
    mismatch = _upload(
        client,
        headers=auth_header(OWNER_ID),
        file_bytes=buffer.getvalue(),
        filename="scan.png",
        content_type="image/png",
    )
    assert mismatch.status_code == 415
    assert fake_gateway.uploads == []
    assert fake_gateway.tables.get("documents", []) == []


def test_upload_strips_image_exif_and_metadata(api_app, client, fake_gateway):
    api_app.state.ocr_service = StaticOCR(text="Report text", confidence=0.95)
    image = Image.new("RGB", (80, 60), "white")
    exif = Image.Exif()
    exif[0x010E] = "SENSITIVE_NAME_EXIF"
    exif[0x010F] = "SENSITIVE_CAMERA_MAKE"
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif)
    raw = buffer.getvalue()
    assert b"SENSITIVE_NAME_EXIF" in raw

    response = _upload(
        client,
        headers=auth_header(OWNER_ID),
        file_bytes=raw,
        filename="phone_photo.jpg",
        content_type="image/jpeg",
        doc_type="other",
        title="Phone photo",
    )
    assert response.status_code == 202, response.text
    body = response.json()
    relative = body["source_file_path"].removeprefix("documents/")
    stored_bytes, stored_type = fake_gateway.storage[("documents", relative)]
    assert stored_type == "image/jpeg"
    assert stored_bytes != raw
    assert b"SENSITIVE_NAME_EXIF" not in stored_bytes
    assert b"SENSITIVE_CAMERA_MAKE" not in stored_bytes
    assert body["file_hash"] == hashlib.sha256(stored_bytes).hexdigest()
    assert body["file_size_bytes"] == len(stored_bytes)
    with Image.open(io.BytesIO(stored_bytes)) as cleaned:
        assert cleaned.format == "JPEG"
        assert not cleaned.getexif()


def test_upload_blocks_oversized_image_pixels_and_too_many_pdf_pages(monkeypatch):
    buffer = io.BytesIO()
    Image.new("RGB", (50, 50), "white").save(buffer, format="PNG")
    settings = make_settings(max_image_pixels=100)
    with pytest.raises(ValidationAppError) as image_error:
        validate_and_clean_upload(buffer.getvalue(), "png", settings)
    assert image_error.value.status_code == 422
    assert image_error.value.details["max_image_pixels"] == 100

    class _Pages:
        pages = [object(), object(), object()]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    import pdfplumber

    monkeypatch.setattr(pdfplumber, "open", lambda *args, **kwargs: _Pages())
    with pytest.raises(ValidationAppError) as pdf_error:
        validate_and_clean_upload(b"%PDF-1.4\n% multi page", "pdf", make_settings(max_pdf_pages=2))
    assert pdf_error.value.status_code == 422
    assert pdf_error.value.details["pages"] == 3
    assert pdf_error.value.details["max_pages"] == 2


def test_signed_url_ttl_is_capped_at_five_minutes(fake_gateway):
    settings = make_settings(signed_url_ttl_seconds=3600)
    assert settings.effective_signed_url_ttl == 300
    assert make_settings(signed_url_ttl_seconds=60).effective_signed_url_ttl == 60

    application = create_app(settings)
    application.dependency_overrides[get_supabase] = lambda: fake_gateway
    application.state.ocr_service = StaticOCR()
    with TestClient(application, raise_server_exceptions=False) as local_client:
        created = _upload(
            local_client,
            headers=auth_header(OWNER_ID),
            file_bytes=b"%PDF-1.4\n% signed url cap test\n",
        )
        assert created.status_code == 202
        signed = local_client.get(
            f"/api/v1/documents/{created.json()['id']}/signed-url",
            headers=auth_header(OWNER_ID),
        )
    assert signed.status_code == 200, signed.text
    assert signed.json()["expires_in"] == 300
    assert fake_gateway.signed_url_requests[-1] == (
        "documents",
        created.json()["source_file_path"].removeprefix("documents/"),
        300,
    )


# ---------------------------------------------------------------------------
# Rate limits on care plan and emergency links; emergency headers/noindex
# ---------------------------------------------------------------------------
def test_care_plan_rate_limit_returns_429(fake_gateway):
    settings = make_settings(care_plan_rate_limit="2/hour")
    application = create_app(settings)
    application.dependency_overrides[get_supabase] = lambda: fake_gateway
    application.state.embeddings = FakeEmbeddings()
    path = f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/care-plan"
    with TestClient(application, raise_server_exceptions=False) as local_client:
        for _ in range(2):
            allowed = local_client.post(
                path, headers=auth_header(OWNER_ID), json={"language": "en"}
            )
            assert allowed.status_code == 200, allowed.text
        limited = local_client.post(path, headers=auth_header(OWNER_ID), json={"language": "en"})
    assert limited.status_code == 429, limited.text
    body = limited.json()
    assert body["error"]["code"] == "RATE_LIMITED"
    assert body["error"]["details"]["limit"]
    assert limited.headers.get("Retry-After") == "3600"


def test_emergency_public_rate_limit_headers_and_read_only(fake_gateway):
    _seed_emergency(fake_gateway)
    settings = make_settings(emergency_public_rate_limit="1/minute")
    application = create_app(settings)
    application.dependency_overrides[get_supabase] = lambda: fake_gateway
    application.dependency_overrides[get_public_gateway] = lambda: fake_gateway

    async def _fake_admin_delete(user_id: str) -> None:
        fake_gateway.deleted_auth_users.append(user_id)

    application.dependency_overrides[get_auth_admin] = lambda: _fake_admin_delete
    with TestClient(application, raise_server_exceptions=False) as local_client:
        created = local_client.post(
            f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/emergency-summary",
            headers=auth_header(OWNER_ID),
        )
        assert created.status_code == 201, created.text
        token = created.json()["url"].rstrip("/").split("/")[-1]
        public = local_client.get(f"/api/v1/public/emergency/{token}")
        assert public.status_code == 200
        assert "noindex" in public.headers["X-Robots-Tag"]
        assert public.headers["Cache-Control"] == "no-store"
        assert public.headers["Referrer-Policy"] == "no-referrer"

        limited = local_client.get(f"/api/v1/public/emergency/{token}")
        assert limited.status_code == 429
        assert limited.json()["error"]["code"] == "RATE_LIMITED"
        assert limited.headers.get("Retry-After") == "60"
        # The blocked request was not logged as an access.
        assert len(fake_gateway.tables["emergency_access_logs"]) == 1

        not_allowed = local_client.post(f"/api/v1/public/emergency/{token}")
        assert not_allowed.status_code == 405


def test_emergency_responses_have_noindex_headers(client, fake_gateway):
    _seed_emergency(fake_gateway)
    created = client.post(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/emergency-summary",
        headers=auth_header(OWNER_ID),
    )
    assert created.status_code == 201, created.text
    token = created.json()["url"].rstrip("/").split("/")[-1]
    path = f"/api/v1/public/emergency/{token}"

    for headers in ({"Accept": "application/json"}, {"Accept": "text/html"}):
        response = client.get(path, headers=headers)
        assert response.status_code == 200, response.text
        assert "noindex" in response.headers["X-Robots-Tag"]
        assert "nofollow" in response.headers["X-Robots-Tag"]
        assert response.headers["Cache-Control"] == "no-store"
        assert response.headers["Referrer-Policy"] == "no-referrer"
        assert response.headers["X-Content-Type-Options"] == "nosniff"

    missing = client.get("/api/v1/public/emergency/unknown-token-1234567890")
    assert missing.status_code == 404
    assert "noindex" in missing.headers["X-Robots-Tag"]
    assert missing.headers["Cache-Control"] == "no-store"
    assert token not in json.dumps(missing.json())


# ---------------------------------------------------------------------------
# Logs never contain OCR text, lab values, names, tokens or emergency tokens
# ---------------------------------------------------------------------------
class _CaptureHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(self.format(record))


def test_logs_never_contain_health_data_tokens_or_emergency_tokens(fake_gateway):
    _seed_emergency(fake_gateway)
    settings = make_settings(log_level="INFO")
    application = create_app(settings)
    application.dependency_overrides[get_supabase] = lambda: fake_gateway
    application.dependency_overrides[get_public_gateway] = lambda: fake_gateway
    application.state.ocr_service = StaticOCR(
        text="HbA1c 7.8 SENSITIVE_OCR Krishnamurthy", confidence=0.95
    )
    capture = _CaptureHandler()
    capture.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.addHandler(capture)
    try:
        with TestClient(application, raise_server_exceptions=False) as local_client:
            headers = auth_header(OWNER_ID)
            token_value = headers["Authorization"].split(" ", 1)[1]
            uploaded = _upload(
                local_client,
                headers=headers,
                file_bytes=b"%PDF-1.4\n% log test report\n",
            )
            assert uploaded.status_code == 202, uploaded.text

            created = local_client.post(
                f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/emergency-summary",
                headers=headers,
            )
            assert created.status_code == 201, created.text
            emergency_token = created.json()["url"].rstrip("/").split("/")[-1]
            public = local_client.get(
                f"/api/v1/public/emergency/{emergency_token}",
                headers={"User-Agent": "log-test"},
            )
            assert public.status_code == 200

            # OCR failure exception text with fake health data must also stay out.
            application.state.ocr_service = LeakingFailingOCR()
            failed = _upload(
                local_client,
                headers=headers,
                file_bytes=b"%PDF-1.4\n% log failure report\n",
                title="Failure report",
            )
            assert failed.status_code == 202
    finally:
        root.removeHandler(capture)

    output = "\n".join(capture.lines)
    assert output
    assert "SENSITIVE_OCR" not in output
    assert "SENSITIVE_HEALTH" not in output
    assert "HbA1c 7.8" not in output
    assert "Krishnamurthy" not in output
    assert token_value not in output
    assert emergency_token not in output
    assert "/api/v1/public/emergency/[redacted]" in output
    assert "Request completed" in output


def test_log_safe_path_and_redaction_helpers():
    raw_path = "/api/v1/public/emergency/raw-token-abc123"
    assert safe_log_path(raw_path) == "/api/v1/public/emergency/[redacted]"
    assert safe_log_path("/api/v1/families?token=secret") == "/api/v1/families"

    formatter = JsonFormatter()
    record = logging.LogRecord(
        "arogya.test",
        logging.INFO,
        __file__,
        1,
        "Authorization: Bearer abc.def.ghi",
        (),
        None,
    )
    formatted = formatter.format(record)
    assert "abc.def.ghi" not in formatted
    assert "[redacted]" in formatted

    jwt_like = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyLTEifQ.signaturepart123"
    record = logging.LogRecord("arogya.test", logging.INFO, __file__, 1, jwt_like, (), None)
    assert jwt_like not in formatter.format(record)


# ---------------------------------------------------------------------------
# Security matrix: auth (401) and cross-family access (404) for every route
# ---------------------------------------------------------------------------
CROSS_FAMILY_ROUTES = [
    ("GET", f"/api/v1/families/{FAMILY_ID}", {}),
    ("PATCH", f"/api/v1/families/{FAMILY_ID}", {"json": {"name": "Taken"}}),
    ("DELETE", f"/api/v1/families/{FAMILY_ID}", {}),
    ("GET", f"/api/v1/families/{FAMILY_ID}/members", {}),
    (
        "POST",
        f"/api/v1/families/{FAMILY_ID}/members",
        {"json": {"display_name": "Taken", "relation": "other"}},
    ),
    ("GET", f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}", {}),
    (
        "PATCH",
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}",
        {"json": {"nickname": "Taken"}},
    ),
    ("DELETE", f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_AMMA}", {}),
    ("GET", f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/documents", {}),
    ("GET", f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/trends", {}),
    (
        "POST",
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/care-plan",
        {"json": {"language": "en"}},
    ),
    ("GET", f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/reminders", {}),
    ("POST", f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/emergency-summary", {}),
    ("DELETE", f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/emergency-summary", {}),
    ("GET", f"/api/v1/families/{FAMILY_ID}/medicine-safety", {}),
    ("GET", f"/api/v1/documents/{DOC_ID}", {}),
    ("GET", f"/api/v1/documents/{DOC_ID}/signed-url", {}),
    ("GET", f"/api/v1/documents/{DOC_ID}/extraction", {}),
    ("POST", f"/api/v1/documents/{DOC_ID}/extract", {}),
    ("PATCH", f"/api/v1/documents/{DOC_ID}/extraction", {"json": {"confirm": True}}),
]


@pytest.mark.parametrize(("method", "path", "kwargs"), CROSS_FAMILY_ROUTES)
def test_every_endpoint_requires_auth_and_blocks_other_families(
    api_app, client, fake_gateway, method, path, kwargs
):
    _seed_document(fake_gateway, with_storage=True)
    api_app.state.embeddings = FakeEmbeddings()

    unauthenticated = client.request(method, path, **kwargs)
    assert unauthenticated.status_code == 401, (method, path, unauthenticated.text)
    assert unauthenticated.json()["error"]["code"] == "AUTH_ERROR"

    outsider = client.request(method, path, headers=auth_header(OUTSIDER_ID), **kwargs)
    assert outsider.status_code == 404, (method, path, outsider.text)
    assert outsider.json()["error"]["code"] == "NOT_FOUND"


def test_upload_requires_auth_and_blocks_other_families(client, fake_gateway):
    pdf = b"%PDF-1.4\n% family boundary upload\n"
    unauthenticated = _upload(client, headers={}, file_bytes=pdf)
    assert unauthenticated.status_code == 401
    outsider = _upload(client, headers=auth_header(OUTSIDER_ID), file_bytes=pdf)
    assert outsider.status_code == 404
    assert outsider.json()["error"]["code"] == "NOT_FOUND"
    assert fake_gateway.uploads == []
    assert fake_gateway.tables.get("documents", []) == []


def test_viewer_is_read_only_on_every_write_route(api_app, client, fake_gateway):
    _seed_document(fake_gateway, with_storage=True)
    api_app.state.embeddings = FakeEmbeddings()
    api_app.state.ocr_service = StaticOCR()
    viewer = auth_header(VIEWER_ID)
    writes = [
        ("PATCH", f"/api/v1/families/{FAMILY_ID}", {"json": {"name": "No"}}),
        ("DELETE", f"/api/v1/families/{FAMILY_ID}", {}),
        (
            "POST",
            f"/api/v1/families/{FAMILY_ID}/members",
            {"json": {"display_name": "No", "relation": "other"}},
        ),
        (
            "PATCH",
            f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}",
            {"json": {"nickname": "No"}},
        ),
        ("DELETE", f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_AMMA}", {}),
        ("POST", f"/api/v1/documents/{DOC_ID}/extract", {}),
        ("PATCH", f"/api/v1/documents/{DOC_ID}/extraction", {"json": {"confirm": True}}),
        (
            "POST",
            f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/care-plan",
            {"json": {"language": "en"}},
        ),
        ("POST", f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/emergency-summary", {}),
        ("DELETE", f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/emergency-summary", {}),
    ]
    for method, path, kwargs in writes:
        response = client.request(method, path, headers=viewer, **kwargs)
        assert response.status_code == 403, (method, path, response.text)
        assert response.json()["error"]["code"] == "FORBIDDEN"

    upload = _upload(
        client,
        headers=viewer,
        file_bytes=b"%PDF-1.4\n% viewer upload\n",
    )
    assert upload.status_code == 403
    assert upload.json()["error"]["code"] == "FORBIDDEN"

    reads = [
        f"/api/v1/families/{FAMILY_ID}",
        f"/api/v1/families/{FAMILY_ID}/members",
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}",
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/documents",
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/trends",
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/reminders",
        f"/api/v1/families/{FAMILY_ID}/medicine-safety",
        f"/api/v1/documents/{DOC_ID}",
        f"/api/v1/documents/{DOC_ID}/signed-url",
        f"/api/v1/documents/{DOC_ID}/extraction",
    ]
    for path in reads:
        response = client.get(path, headers=viewer)
        assert response.status_code == 200, (path, response.text)


def test_public_emergency_link_never_requires_or_uses_user_auth(client, fake_gateway):
    _seed_emergency(fake_gateway)
    created = client.post(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/emergency-summary",
        headers=auth_header(OWNER_ID),
    )
    assert created.status_code == 201
    token = created.json()["url"].rstrip("/").split("/")[-1]
    path = f"/api/v1/public/emergency/{token}"

    for headers in ({}, auth_header(OUTSIDER_ID), auth_header(VIEWER_ID)):
        response = client.get(path, headers=headers)
        assert response.status_code == 200
        body = response.json()
        assert set(body) == {
            "name",
            "age",
            "blood_group",
            "allergies",
            "conditions",
            "active_medicines",
            "emergency_contact",
            "preferred_language",
            "generated_at",
        }
        assert FAMILY_ID not in response.text
        assert token not in response.text
        assert created.json()["link_id"] not in response.text


# ---------------------------------------------------------------------------
# External LLM is off by default (production privacy rule)
# ---------------------------------------------------------------------------
def test_external_llm_is_blocked_by_default_and_opt_in_works(client):
    settings = make_settings(
        gemini_api_key="real-gemini-key",
        groq_api_key="real-groq-key",
        ollama_base_url="",
    )
    assert settings.allow_external_llm is False
    assert build_providers(settings) == {}
    router = LLMRouter(settings)
    assert router.provider_chain == []
    assert "gemini" in router._missing and "groq" in router._missing

    allowed = make_settings(
        gemini_api_key="real-gemini-key",
        groq_api_key="real-groq-key",
        ollama_base_url="",
        allow_external_llm=True,
    )
    providers = build_providers(allowed)
    assert set(providers) == {"gemini", "groq"}

    health = client.get("/api/health").json()
    assert health["external_llm_allowed"] is False
    assert health["rate_limit_storage"] == "memory"


# ---------------------------------------------------------------------------
# Clinical review metadata and unreviewed notice
# ---------------------------------------------------------------------------
def test_clinical_items_start_unreviewed_with_visible_notice():
    assert is_reviewed("", "") is False
    assert is_reviewed("Dr A. Rao", "2026-12-22") is True
    assert is_reviewed("Dr A. Rao", "") is False
    assert review_status([]) == ([], None)
    assert review_status(["HbA1c"]) == (["HbA1c"], UNREVIEWED_NOTICE)

    assert len(unreviewed_kb_notes()) == 11
    assert "HbA1c test reference note" in unreviewed_kb_notes()
    assert len(unreviewed_interaction_rules()) == 15
    assert len(unreviewed_lab_ranges()) == 7
    assert len(unreviewed_follow_ups()) == 9

    # Custom reviewed data produces no notice through the same helper.
    custom = LabRangeTable(
        [
            type(next(iter(get_range_table().tests())))(
                key="hba1c",
                name="HbA1c",
                code="HBA1C",
                unit="%",
                aliases=("hba1c",),
                ranges=next(iter(get_range_table().tests())).ranges,
                reviewed_by="Dr A. Rao",
                reviewed_at="2026-12-22",
            )
        ]
    )
    test = custom.tests()[0]
    assert is_reviewed(test.reviewed_by, test.reviewed_at) is True


def test_trends_care_plan_and_medicine_safety_return_unreviewed_notice(
    api_app, client, fake_gateway
):
    _seed_document(fake_gateway)
    _seed_medicine_safety(fake_gateway)
    api_app.state.embeddings = FakeEmbeddings()

    trends = client.get(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/trends",
        headers=auth_header(VIEWER_ID),
    )
    assert trends.status_code == 200, trends.text
    assert "HbA1c" in trends.json()["unreviewed_items"]
    assert trends.json()["review_notice"] == UNREVIEWED_NOTICE

    care = client.post(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/care-plan",
        headers=auth_header(EDITOR_ID),
        json={"language": "en"},
    )
    assert care.status_code == 200, care.text
    assert "hba1c_repeat" in care.json()["unreviewed_items"]
    assert "HbA1c" in care.json()["unreviewed_items"]
    assert care.json()["review_notice"] == UNREVIEWED_NOTICE

    safety = client.get(
        f"/api/v1/families/{FAMILY_ID}/medicine-safety",
        headers=auth_header(VIEWER_ID),
    )
    assert safety.status_code == 200, safety.text
    safety_body = safety.json()
    assert safety_body["findings"]
    assert safety_body["unreviewed_items"]
    assert safety_body["review_notice"] == UNREVIEWED_NOTICE


# ---------------------------------------------------------------------------
# No output contains diagnostic or prescription wording
# ---------------------------------------------------------------------------
@pytest.mark.anyio
async def test_agent_outputs_contain_no_diagnostic_wording():
    member = {
        "id": MEMBER_APPA,
        "display_name": "Krishnamurthy R",
        "preferred_language": "en",
        "date_of_birth": "1968-03-12",
        "gender": "male",
        "conditions": ["type_2_diabetes", "hypertension"],
        "allergies": ["penicillin"],
    }
    labs = [
        {
            "id": "l1",
            "test_name": "HbA1c",
            "test_code": "HBA1C",
            "value_numeric": 7.8,
            "unit": "%",
            "flag": "high",
            "measured_at": "2026-11-18",
            "confirmed_by_user": True,
        },
        {
            "id": "l2",
            "test_name": "Fasting Blood Sugar",
            "value_numeric": 142,
            "unit": "mg/dL",
            "flag": "high",
            "measured_at": "2026-11-18",
        },
    ]
    meds = [
        {
            "id": "m1",
            "name": "Glycomet 500",
            "dosage": "500 mg",
            "frequency": "Twice daily after food",
            "is_active": True,
        }
    ]

    for language in ("en", "ta"):
        care = await CareActionAgent(rag=None).analyze(
            member=member,
            lab_results=labs,
            medications=meds,
            family_id=FAMILY_ID,
            language=language,
            today=date(2026, 12, 22),
        )
        assert care.output is not None
        care_text = json.dumps(care.output.model_dump(mode="json"), ensure_ascii=False)
        assert contains_forbidden_medical_wording(care_text) is None
        assert care.output.disclaimer

    trend = await TrendRiskAgent(router=None).analyze(
        member=member,
        lab_results=labs,
        family_id=FAMILY_ID,
        today=date(2026, 12, 22),
    )
    assert trend.output is not None
    trend_text = json.dumps(trend.output.model_dump(mode="json"), ensure_ascii=False)
    assert contains_forbidden_medical_wording(trend_text) is None
    assert GUIDANCE_LINE_EN in trend.output.guidance_line

    paatti = {
        "id": MEMBER_PAATTI,
        "display_name": "Saraswathi",
        "date_of_birth": "1950-01-05",
        "gender": "female",
        "conditions": ["osteoarthritis", "hypertension", "ckd_stage_3"],
        "allergies": ["sulfa_drugs"],
    }
    safety_meds = [
        {"id": "s1", "member_id": MEMBER_PAATTI, "name": "Amlodipine", "is_active": True},
        {"id": "s2", "member_id": MEMBER_PAATTI, "name": "Ibuprofen", "is_active": True},
    ]
    safety = await MedicineSafetyAgent(rag=None).analyze(
        members=[paatti],
        medications=safety_meds,
        family_id=FAMILY_ID,
        today=date(2026, 12, 22),
    )
    assert safety.output is not None
    safety_text = json.dumps(safety.output.model_dump(mode="json"), ensure_ascii=False)
    assert contains_forbidden_medical_wording(safety_text) is None


def test_single_line_prescription_splits_dosage_and_frequency():
    doc = rule_extract_document(
        "Rx:\n"
        "1. Tab. Metformin 500 mg - Twice daily after food\n"
        "2. Tab. Calcium Carbonate + Vitamin D3 500 mg - Once daily after lunch\n"
    )
    assert [(m.name, m.dosage, m.frequency) for m in doc.medicines] == [
        ("Metformin", "500 mg", "Twice daily after food"),
        ("Calcium Carbonate + Vitamin D3", "500 mg", "Once daily after lunch"),
    ]

    # The older two-line format and a strength continuation still work.
    two_line = rule_extract_document(
        "Rx:\n1. Tab. Amlodipine 5 mg\n   Morning once daily, after breakfast\n"
    )
    assert two_line.medicines[0].dosage == "5 mg"
    assert two_line.medicines[0].frequency == "Morning once daily, after breakfast"

    combo = rule_extract_document(
        "Rx:\n1. Tab. Calcium Carbonate 500 mg + Vitamin D3 250 IU\n" "   Once daily after lunch\n"
    )
    medicine = combo.medicines[0]
    assert medicine.name == "Calcium Carbonate"
    assert medicine.dosage == "500 mg + Vitamin D3 250 IU"
    assert medicine.frequency == "Once daily after lunch"


def test_image_decompression_bomb_error_is_a_validation_error(monkeypatch):
    def _bomb(*args, **kwargs):
        raise Image.DecompressionBombError("image too large")

    monkeypatch.setattr(Image, "open", _bomb)
    with pytest.raises(ValidationAppError) as error:
        validate_and_clean_upload(b"fake image bytes", "png", make_settings())
    assert error.value.status_code == 422
    assert error.value.details["max_image_pixels"] == 25_000_000


def test_delete_family_removes_stored_files(client, fake_gateway):
    relative = f"{FAMILY_ID}/{MEMBER_APPA}/family-delete.pdf"
    fake_gateway.storage[("documents", relative)] = (b"%PDF-1.4\n", "application/pdf")
    fake_gateway.add(
        "documents",
        id="doc-family-delete",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        source_file_path=f"documents/{relative}",
    )
    response = client.delete(f"/api/v1/families/{FAMILY_ID}", headers=auth_header(OWNER_ID))
    assert response.status_code == 204, response.text
    assert ("documents", relative) in fake_gateway.deleted_objects
    assert ("documents", relative) not in fake_gateway.storage


def test_delete_my_data_refuses_non_creator_before_any_change(api_app, client, fake_gateway):
    relative = f"{FAMILY_ID}/{MEMBER_APPA}/keep.pdf"
    fake_gateway.storage[("documents", relative)] = (b"%PDF-1.4\n", "application/pdf")
    fake_gateway.add(
        "documents",
        id="doc-keep",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        source_file_path=f"documents/{relative}",
    )
    fake_gateway.add(
        "consents",
        user_id=OWNER_ID,
        notice_version="2026-12-22",
        purpose="health_data_processing",
        granted=True,
        granted_at="2026-12-22T09:00:00+00:00",
    )
    family = next(row for row in fake_gateway.tables["families"] if row["id"] == FAMILY_ID)
    family["created_by"] = "another-user"

    response = client.delete("/api/v1/me", headers=auth_header(OWNER_ID))
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"
    assert any(row["id"] == FAMILY_ID for row in fake_gateway.tables["families"])
    assert ("documents", relative) in fake_gateway.storage
    assert not fake_gateway.deleted_objects
    assert fake_gateway.deleted_auth_users == []
    assert any(row.get("user_id") == OWNER_ID for row in fake_gateway.tables["consents"])
    assert any(
        row.get("family_id") == FAMILY_ID and row.get("user_id") == OWNER_ID
        for row in fake_gateway.tables["family_users"]
    )


def test_delete_my_data_aborts_before_rows_when_storage_delete_fails(api_app, client, fake_gateway):
    relative = f"{FAMILY_ID}/{MEMBER_APPA}/stuck.pdf"
    fake_gateway.storage[("documents", relative)] = (b"%PDF-1.4\n", "application/pdf")
    fake_gateway.add(
        "documents",
        id="doc-stuck",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        source_file_path=f"documents/{relative}",
    )
    fake_gateway.add(
        "consents",
        user_id=OWNER_ID,
        notice_version="2026-12-22",
        purpose="health_data_processing",
        granted=True,
        granted_at="2026-12-22T09:00:00+00:00",
    )

    async def _fail(bucket: str, path: str) -> None:
        raise StorageError("storage down")

    fake_gateway.delete_object = _fail  # type: ignore[method-assign]

    response = client.delete("/api/v1/me", headers=auth_header(OWNER_ID))
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "STORAGE_ERROR"
    assert any(row["id"] == FAMILY_ID for row in fake_gateway.tables["families"])
    assert any(row.get("user_id") == OWNER_ID for row in fake_gateway.tables["consents"])
    assert fake_gateway.deleted_auth_users == []


def test_phase7_migration_and_precommit_files_present():
    migration = (ROOT / "supabase" / "migrations" / "008_phase7_privacy.sql").read_text(
        encoding="utf-8"
    )
    assert "create table if not exists public.consents" in migration
    assert "enable row level security" in migration
    assert "consents_select_own" in migration
    assert "delete_raw_uploads_after_ocr boolean not null default false" in migration
    assert "reviewed_by" in migration
    assert "reviewed_at" in migration
