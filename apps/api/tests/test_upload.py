"""Document upload tests: size, type, duplicate, success, OCR status, rate limit."""

from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi.testclient import TestClient

from app.deps import get_supabase
from app.errors import OCRError
from app.main import create_app
from app.services.ocr import OCRResult
from tests.conftest import (
    FAMILY_ID,
    MEMBER_AMMA,
    MEMBER_APPA,
    OTHER_MEMBER,
    OWNER_ID,
    VIEWER_ID,
    auth_header,
    make_settings,
)
from tests.pdf_utils import make_text_pdf

ROOT = Path(__file__).resolve().parents[3]
SAMPLES = ROOT / "samples"


class StaticOCR:
    def __init__(self, *, text: str = "TSH 8.6 HIGH", confidence: float = 0.95):
        self.text = text
        self.confidence = confidence
        self.calls: list[tuple[int, str, str]] = []

    def extract(self, data: bytes, content_type: str, filename: str) -> OCRResult:
        self.calls.append((len(data), content_type, filename))
        return OCRResult(
            text=self.text,
            confidence=self.confidence,
            method="test_fake",
            pages=1,
        )


class FailingOCR:
    def extract(self, data: bytes, content_type: str, filename: str) -> OCRResult:
        raise OCRError("Synthetic OCR failure")


def _sample_pdf(name: str) -> bytes:
    lines = (SAMPLES / name).read_text(encoding="utf-8").splitlines()
    return make_text_pdf(lines)


def _upload(
    client: TestClient,
    *,
    headers: dict[str, str],
    file_bytes: bytes,
    family_id: str = FAMILY_ID,
    member_id: str = MEMBER_APPA,
    filename: str = "appa_blood_report.pdf",
    content_type: str = "application/pdf",
    doc_type: str = "lab_report",
    title: str = "Appa blood report",
    doc_date: str = "2026-11-18",
):
    data = {
        "family_id": family_id,
        "member_id": member_id,
        "doc_type": doc_type,
        "title": title,
        "language": "en",
        "doc_date": doc_date,
    }
    files = {"file": (filename, file_bytes, content_type)}
    return client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data=data,
        files=files,
    )


def _documents(fake_gateway) -> list[dict]:
    return fake_gateway.tables.get("documents", [])


def test_upload_sample_pdf_stores_row_and_ocr_text(client, fake_gateway):
    pdf = _sample_pdf("appa_blood_report.txt")
    response = _upload(client, headers=auth_header(OWNER_ID), file_bytes=pdf)
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["status"] == "processing"
    assert body["family_id"] == FAMILY_ID
    assert body["member_id"] == MEMBER_APPA
    assert body["doc_type"] == "lab_report"
    assert body["title"] == "Appa blood report"
    assert body["file_hash"] == hashlib.sha256(pdf).hexdigest()
    assert body["file_size_bytes"] == len(pdf)
    assert body["mime_type"] == "application/pdf"
    assert body["source_file_path"].startswith(f"documents/{FAMILY_ID}/{MEMBER_APPA}/")
    assert body["source_file_path"].endswith(".pdf")

    # The file was uploaded to the private "documents" bucket under the family path.
    object_key = f"{FAMILY_ID}/{MEMBER_APPA}/{body['source_file_path'].rsplit('/', 1)[-1]}"
    assert ("documents", object_key) in fake_gateway.storage
    stored_bytes, stored_type = fake_gateway.storage[("documents", object_key)]
    assert stored_bytes == pdf
    assert stored_type == "application/pdf"

    # TestClient waits for the background task, so the row is updated by now.
    rows = _documents(fake_gateway)
    assert len(rows) == 1
    row = rows[0]
    assert row["id"] == body["id"]
    assert row["status"] == "uploaded"
    assert row["ocr_confidence"] == 1.0
    assert "HbA1c" in row["ocr_text"]
    assert "7.8" in row["ocr_text"]
    assert "Fasting Blood Sugar" in row["ocr_text"]
    assert "not a diagnosis" not in row["ocr_text"].lower()


def test_duplicate_upload_returns_existing_document(client, fake_gateway):
    pdf = _sample_pdf("amma_thyroid_report.txt")
    headers = auth_header(OWNER_ID)
    first = _upload(
        client,
        headers=headers,
        file_bytes=pdf,
        member_id=MEMBER_AMMA,
        filename="amma_thyroid_report.pdf",
        title="Amma thyroid report",
    )
    assert first.status_code == 202
    first_id = first.json()["id"]

    second = _upload(
        client,
        headers=headers,
        file_bytes=pdf,
        member_id=MEMBER_AMMA,
        filename="amma_thyroid_report.pdf",
        title="Amma thyroid report again",
    )
    assert second.status_code == 409, second.text
    body = second.json()
    assert body["error"]["code"] == "DUPLICATE_DOCUMENT"
    assert body["error"]["details"]["document"]["id"] == first_id
    assert body["error"]["details"]["document"]["file_hash"] == hashlib.sha256(pdf).hexdigest()
    assert body["request_id"] == second.headers["X-Request-ID"]

    assert len(_documents(fake_gateway)) == 1
    assert len(fake_gateway.uploads) == 1


def test_same_file_for_different_member_is_allowed(client, fake_gateway):
    pdf = _sample_pdf("amma_thyroid_report.txt")
    headers = auth_header(OWNER_ID)
    first = _upload(
        client,
        headers=headers,
        file_bytes=pdf,
        member_id=MEMBER_AMMA,
        filename="amma_thyroid_report.pdf",
    )
    second = _upload(
        client,
        headers=headers,
        file_bytes=pdf,
        member_id=MEMBER_APPA,
        filename="amma_thyroid_report.pdf",
    )
    assert first.status_code == 202
    assert second.status_code == 202
    assert len(_documents(fake_gateway)) == 2


def test_upload_file_too_large_returns_413(fake_gateway):
    settings = make_settings(max_upload_bytes=64)
    application = create_app(settings)
    application.dependency_overrides[get_supabase] = lambda: fake_gateway
    with TestClient(application, raise_server_exceptions=False) as local_client:
        response = _upload(
            local_client,
            headers=auth_header(OWNER_ID),
            file_bytes=b"x" * 65,
        )
    assert response.status_code == 413, response.text
    body = response.json()
    assert body["error"]["code"] == "FILE_TOO_LARGE"
    assert body["error"]["details"]["max_bytes"] == 64
    assert fake_gateway.uploads == []
    assert _documents(fake_gateway) == []


def test_upload_unsupported_file_type_returns_415(client, fake_gateway):
    text_response = _upload(
        client,
        headers=auth_header(OWNER_ID),
        file_bytes=b"plain notes",
        filename="notes.txt",
        content_type="text/plain",
    )
    assert text_response.status_code == 415, text_response.text
    assert text_response.json()["error"]["code"] == "UNSUPPORTED_FILE"

    mismatch = _upload(
        client,
        headers=auth_header(OWNER_ID),
        file_bytes=b"not really a pdf",
        filename="report.pdf",
        content_type="application/x-msdownload",
    )
    assert mismatch.status_code == 415
    assert mismatch.json()["error"]["code"] == "UNSUPPORTED_FILE"

    extension_mismatch = _upload(
        client,
        headers=auth_header(OWNER_ID),
        file_bytes=b"not a png",
        filename="report.pdf",
        content_type="image/png",
    )
    assert extension_mismatch.status_code == 415
    assert fake_gateway.uploads == []
    assert _documents(fake_gateway) == []


def test_viewer_cannot_upload(client, fake_gateway):
    response = _upload(
        client,
        headers=auth_header(VIEWER_ID),
        file_bytes=_sample_pdf("appa_blood_report.txt"),
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"
    assert fake_gateway.uploads == []
    assert _documents(fake_gateway) == []


def test_upload_for_member_of_other_family_is_not_found(client, fake_gateway):
    response = _upload(
        client,
        headers=auth_header(OWNER_ID),
        file_bytes=_sample_pdf("appa_blood_report.txt"),
        member_id=OTHER_MEMBER,
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
    assert fake_gateway.uploads == []
    assert _documents(fake_gateway) == []


def test_low_confidence_sets_needs_confirmation(api_app, client, fake_gateway):
    api_app.state.ocr_service = StaticOCR(text="TSH 8.6", confidence=0.42)
    response = _upload(
        client,
        headers=auth_header(OWNER_ID),
        file_bytes=b"%PDF-1.4 synthetic low confidence",
        filename="scan.pdf",
    )
    assert response.status_code == 202
    row = _documents(fake_gateway)[0]
    assert row["status"] == "needs_confirmation"
    assert row["ocr_confidence"] == 0.42
    assert row["ocr_text"] == "TSH 8.6"


def test_high_confidence_sets_uploaded(api_app, client, fake_gateway):
    api_app.state.ocr_service = StaticOCR(text="HbA1c 7.8 HIGH", confidence=0.6)
    response = _upload(
        client,
        headers=auth_header(OWNER_ID),
        file_bytes=b"%PDF-1.4 synthetic exactly threshold",
        filename="scan.pdf",
    )
    assert response.status_code == 202
    row = _documents(fake_gateway)[0]
    assert row["status"] == "uploaded"
    assert row["ocr_confidence"] == 0.6


def test_ocr_failure_marks_needs_confirmation(api_app, client, fake_gateway):
    api_app.state.ocr_service = FailingOCR()
    response = _upload(
        client,
        headers=auth_header(OWNER_ID),
        file_bytes=b"%PDF-1.4 synthetic ocr failure",
        filename="scan.pdf",
    )
    assert response.status_code == 202
    row = _documents(fake_gateway)[0]
    assert row["status"] == "needs_confirmation"
    assert row["ocr_confidence"] == 0.0
    assert row["ocr_text"] == ""


def test_signed_url_endpoint_for_owner_and_viewer(api_app, client, fake_gateway):
    api_app.state.ocr_service = StaticOCR()
    created = _upload(
        client,
        headers=auth_header(OWNER_ID),
        file_bytes=b"%PDF-1.4 signed url test",
        filename="scan.pdf",
    )
    assert created.status_code == 202
    document_id = created.json()["id"]

    for user_id in (OWNER_ID, VIEWER_ID):
        response = client.get(
            f"/api/v1/documents/{document_id}/signed-url",
            headers=auth_header(user_id),
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert "/storage/v1/object/sign/documents/" in body["url"]
        assert body["expires_in"] == 3600
    assert len(fake_gateway.signed_url_requests) == 2


def test_signed_url_for_missing_document_returns_404(client):
    response = client.get(
        "/api/v1/documents/d1000000-0000-4000-8000-000000000099/signed-url",
        headers=auth_header(OWNER_ID),
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_upload_rate_limit_is_20_per_hour(api_app, client):
    api_app.state.ocr_service = StaticOCR()
    headers = auth_header(OWNER_ID)
    for index in range(20):
        response = _upload(
            client,
            headers=headers,
            file_bytes=f"%PDF-1.4 synthetic file {index}".encode(),
            filename=f"report-{index}.pdf",
            title=f"Report {index}",
        )
        assert response.status_code == 202, f"upload {index} failed: {response.text}"

    limited = _upload(
        client,
        headers=headers,
        file_bytes=b"%PDF-1.4 synthetic file 20",
        filename="report-20.pdf",
        title="Report 20",
    )
    assert limited.status_code == 429, limited.text
    body = limited.json()
    assert body["error"]["code"] == "RATE_LIMITED"
    assert body["error"]["details"]["limit"]
    assert limited.headers.get("Retry-After") == "3600"
    assert body["request_id"] == limited.headers["X-Request-ID"]
