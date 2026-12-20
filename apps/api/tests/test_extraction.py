"""End-to-end extraction tests: OCR output -> ExtractedDocument -> lab_results."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from app.agents.state import LabValue
from app.errors import DatabaseError
from app.llm.base import LLMProviderError
from app.services.extraction import calculate_age
from app.services.extraction_store import ExtractionStore
from tests.conftest import (
    FAMILY_ID,
    MEMBER_APPA,
    OWNER_ID,
    VIEWER_ID,
    FakeLLMProvider,
    auth_header,
    make_router,
)
from tests.test_upload import StaticOCR, _sample_pdf, _upload

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).resolve().parents[3]
SAMPLES = ROOT / "samples"

VISION_APPA_JSON = json.dumps(
    {
        "doc_type": "lab_report",
        "doc_date": "2026-11-18",
        "title": "Master Health Checkup - Blood Report",
        "lab_values": [
            {
                "test_name": "HbA1c",
                "value_numeric": 7.8,
                "unit": "%",
                "reference_text": "4.0 - 5.6",
            },
            {
                "test_name": "Fasting Blood Sugar (FBS)",
                "value_numeric": 142,
                "unit": "mg/dL",
                "reference_text": "70 - 100",
            },
            {
                "test_name": "Hemoglobin",
                "value_numeric": 13.4,
                "unit": "g/dL",
                "reference_text": "13.0 - 17.0",
            },
            {
                "test_name": "LDL Cholesterol",
                "value_numeric": 138,
                "unit": "mg/dL",
                "reference_text": "< 100",
            },
            {
                "test_name": "Serum Creatinine",
                "value_numeric": 1.1,
                "unit": "mg/dL",
                "reference_text": "0.7 - 1.3",
            },
        ],
        "medicines": [
            {
                "name": "Metformin",
                "dosage": "500 mg",
                "frequency": "Twice daily after food",
                "route": "oral",
            }
        ],
    }
)

EXPLANATIONS_APPA_JSON = json.dumps(
    {
        "explanations": [
            {
                "test_name": "HbA1c",
                "explanation": (
                    "HbA1c is above the expected range. Please discuss it with your doctor."
                ),
            },
            {
                "test_name": "Fasting Blood Sugar",
                "explanation": (
                    "Fasting sugar is above the expected range. Please discuss it with your doctor."
                ),
            },
            {
                "test_name": "Hemoglobin",
                "explanation": "Hemoglobin is within the expected range.",
            },
            {
                "test_name": "LDL Cholesterol",
                "explanation": (
                    "LDL is above the expected range. Please discuss it with your doctor."
                ),
            },
            {
                "test_name": "Serum Creatinine",
                "explanation": "Creatinine is within the expected range.",
            },
        ]
    }
)


def _install_router(api_app, *providers: FakeLLMProvider):
    settings = api_app.state.settings
    router = make_router(settings, *providers)
    api_app.state.llm_router = router
    return router


def _install_failing_router(api_app) -> None:
    provider = FakeLLMProvider("gemini", responses=[LLMProviderError("provider offline")])
    _install_router(api_app, provider)


def test_calculate_age():
    assert calculate_age("1968-03-12", date(2026, 11, 18)) == 58
    assert calculate_age("1968-03-12", date(2026, 3, 11)) == 57
    assert calculate_age(None, date(2026, 11, 18)) is None
    assert calculate_age("not-a-date", date(2026, 11, 18)) is None


def test_end_to_end_sample_report_creates_lab_results(api_app, client, fake_gateway):
    uploaded = _upload(
        client,
        headers=auth_header(OWNER_ID),
        file_bytes=_sample_pdf("appa_blood_report.txt"),
    )
    assert uploaded.status_code == 202, uploaded.text
    document_id = uploaded.json()["id"]
    assert uploaded.json()["status"] == "processing"
    # Background OCR finished in TestClient.
    document_row = next(row for row in fake_gateway.tables["documents"] if row["id"] == document_id)
    assert "HbA1c" in document_row["ocr_text"]
    assert document_row["ocr_confidence"] == 1.0

    provider = FakeLLMProvider("gemini", responses=[VISION_APPA_JSON, EXPLANATIONS_APPA_JSON])
    _install_router(api_app, provider)

    response = client.post(
        f"/api/v1/documents/{document_id}/extract",
        headers=auth_header(OWNER_ID),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    document = body["document"]
    assert document["doc_type"] == "lab_report"
    assert document["doc_date"] == "2026-11-18"
    assert document["status"] == "extracted"
    assert document["overall_ocr_confidence"] == 1.0
    assert document["patient_age"] == 58
    assert document["patient_gender"] == "male"
    assert body["saved"] == {"lab_results_saved": 5, "medications_saved": 1}
    assert body["degraded_agents"] == []

    by_name = {value["test_name"]: value for value in document["lab_values"]}
    assert by_name["HbA1c"]["classification"] == "high"
    assert by_name["HbA1c"]["test_code"] == "HBA1C"
    assert by_name["HbA1c"]["confirmed_by_user"] is False
    assert "above the expected range" in by_name["HbA1c"]["explanation"]
    assert by_name["Fasting Blood Sugar"]["classification"] == "high"
    assert by_name["Hemoglobin"]["classification"] == "normal"
    assert by_name["LDL Cholesterol"]["classification"] == "high"
    assert by_name["Serum Creatinine"]["classification"] == "normal"

    # Rows in lab_results: one RPC call wrote the labs and medicines together.
    assert len(fake_gateway.rpc_calls) == 1
    function, params = fake_gateway.rpc_calls[0]
    assert function == "save_document_extraction"
    assert params["p_family_id"] == FAMILY_ID
    assert params["p_member_id"] == MEMBER_APPA
    assert params["p_document_id"] == document_id
    assert len(params["p_lab_results"]) == 5
    assert len(params["p_medications"]) == 1

    lab_rows = fake_gateway.tables["lab_results"]
    assert len(lab_rows) == 5
    for row in lab_rows:
        assert row["document_id"] == document_id
        assert row["family_id"] == FAMILY_ID
        assert row["member_id"] == MEMBER_APPA
        assert row["confirmed_by_user"] is False
        assert row["flag"] in {"low", "normal", "borderline", "high", "critical", "unknown"}
    saved_by_name = {row["test_name"]: row for row in lab_rows}
    assert saved_by_name["HbA1c"]["flag"] == "high"
    assert saved_by_name["Fasting Blood Sugar"]["flag"] == "high"
    assert saved_by_name["Hemoglobin"]["flag"] == "normal"
    assert saved_by_name["LDL Cholesterol"]["flag"] == "high"
    assert saved_by_name["Serum Creatinine"]["flag"] == "normal"

    medication_rows = fake_gateway.tables["medications"]
    assert len(medication_rows) == 1
    assert medication_rows[0]["name"] == "Metformin"
    assert medication_rows[0]["dosage"] == "500 mg"
    assert medication_rows[0]["document_id"] == document_id

    # The document row now carries the extraction status.
    document_row = next(row for row in fake_gateway.tables["documents"] if row["id"] == document_id)
    assert document_row["status"] == "extracted"


def test_low_ocr_confidence_leads_to_needs_confirmation(api_app, client, fake_gateway):
    api_app.state.ocr_service = StaticOCR(text="HbA1c 7.8 % 4.0 - 5.6 HIGH", confidence=0.42)
    uploaded = _upload(
        client,
        headers=auth_header(OWNER_ID),
        file_bytes=b"%PDF-1.4 synthetic low confidence scan",
        filename="scan.pdf",
    )
    assert uploaded.status_code == 202
    document_id = uploaded.json()["id"]
    assert fake_gateway.tables["documents"][0]["status"] == "needs_confirmation"

    provider = FakeLLMProvider("gemini", responses=[VISION_APPA_JSON, EXPLANATIONS_APPA_JSON])
    _install_router(api_app, provider)

    response = client.post(
        f"/api/v1/documents/{document_id}/extract",
        headers=auth_header(OWNER_ID),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["document"]["status"] == "needs_confirmation"
    assert body["document"]["overall_ocr_confidence"] == 0.42
    document_row = next(row for row in fake_gateway.tables["documents"] if row["id"] == document_id)
    assert document_row["status"] == "needs_confirmation"
    # Values are still saved, marked unconfirmed for the user to check.
    saved_rows = fake_gateway.tables["lab_results"]
    assert saved_rows
    assert all(row["confirmed_by_user"] is False for row in saved_rows)


def test_end_to_end_rule_fallback_without_llm(api_app, client, fake_gateway):
    uploaded = _upload(
        client,
        headers=auth_header(OWNER_ID),
        file_bytes=_sample_pdf("appa_blood_report.txt"),
    )
    assert uploaded.status_code == 202
    document_id = uploaded.json()["id"]
    _install_failing_router(api_app)

    response = client.post(
        f"/api/v1/documents/{document_id}/extract",
        headers=auth_header(OWNER_ID),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert "gemini" in body["degraded_agents"]
    lab_rows = fake_gateway.tables["lab_results"]
    assert len(lab_rows) == len(body["document"]["lab_values"])
    assert lab_rows
    by_name = {row["test_name"]: row for row in lab_rows}
    assert by_name["HbA1c"]["value_numeric"] == 7.8
    assert by_name["HbA1c"]["flag"] == "high"
    assert by_name["Fasting Blood Sugar"]["value_numeric"] == 142
    assert by_name["Fasting Blood Sugar"]["flag"] == "high"
    assert by_name["Hemoglobin"]["flag"] == "normal"
    assert by_name["LDL Cholesterol"]["flag"] == "high"
    assert by_name["Serum Creatinine"]["flag"] == "normal"
    assert all(row["confirmed_by_user"] is False for row in lab_rows)
    # Rule explanations were written even though the LLM was down.
    explanations = {
        value["test_name"]: value["explanation"] for value in body["document"]["lab_values"]
    }
    assert "classified as high" in explanations["HbA1c"]
    assert "doctor" in explanations["HbA1c"].lower()


def test_prescription_rule_fallback_saves_medicines(api_app, client, fake_gateway):
    uploaded = _upload(
        client,
        headers=auth_header(OWNER_ID),
        file_bytes=_sample_pdf("paatti_prescription.txt"),
        filename="paatti_prescription.pdf",
        doc_type="prescription",
        title="Paatti prescription",
    )
    assert uploaded.status_code == 202, uploaded.text
    document_id = uploaded.json()["id"]
    _install_failing_router(api_app)

    response = client.post(
        f"/api/v1/documents/{document_id}/extract",
        headers=auth_header(OWNER_ID),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["document"]["doc_type"] == "prescription"
    assert body["saved"]["medications_saved"] == 3
    names = {row["name"] for row in fake_gateway.tables["medications"]}
    assert {"Amlodipine", "Paracetamol", "Calcium Carbonate"} <= names


def test_viewer_cannot_extract(api_app, client, fake_gateway):
    uploaded = _upload(
        client,
        headers=auth_header(OWNER_ID),
        file_bytes=_sample_pdf("appa_blood_report.txt"),
    )
    document_id = uploaded.json()["id"]
    _install_router(
        api_app,
        FakeLLMProvider("gemini", responses=[VISION_APPA_JSON, EXPLANATIONS_APPA_JSON]),
    )

    response = client.post(
        f"/api/v1/documents/{document_id}/extract",
        headers=auth_header(VIEWER_ID),
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"
    assert fake_gateway.rpc_calls == []
    assert fake_gateway.tables.get("lab_results", []) == []


def test_extract_document_without_text_is_rejected(api_app, client, fake_gateway):
    document_id = "d1000000-0000-4000-8000-000000000099"
    fake_gateway.add(
        "documents",
        id=document_id,
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        doc_type="lab_report",
        title="Empty",
        language="en",
        status="needs_confirmation",
        ocr_text="",
        ocr_confidence=0.0,
        doc_date=None,
    )
    _install_router(api_app, FakeLLMProvider("gemini", responses=[VISION_APPA_JSON]))

    response = client.post(
        f"/api/v1/documents/{document_id}/extract",
        headers=auth_header(OWNER_ID),
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert fake_gateway.rpc_calls == []


def test_missing_document_returns_404(client):
    response = client.post(
        "/api/v1/documents/d1000000-0000-4000-8000-000000000098/extract",
        headers=auth_header(OWNER_ID),
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


async def test_save_step_is_one_transactional_rpc_call(fake_gateway):
    fake_gateway.add(
        "documents",
        id="d1000000-0000-4000-8000-000000000001",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        doc_type="lab_report",
        title="Report",
        language="en",
        status="uploaded",
    )
    store = ExtractionStore(fake_gateway)
    result = await store.save_extraction(
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        document_id="d1000000-0000-4000-8000-000000000001",
        lab_values=[
            LabValue(test_name="HbA1c", value_numeric=7.8, unit="%", classification="high")
        ],
        medicines=[],
    )

    assert result.lab_results_saved == 1
    assert result.medications_saved == 0
    assert len(fake_gateway.rpc_calls) == 1
    assert len(fake_gateway.tables["lab_results"]) == 1
    assert fake_gateway.tables["lab_results"][0]["confirmed_by_user"] is False


async def test_failed_transaction_writes_no_rows(fake_gateway):
    fake_gateway.add(
        "documents",
        id="d1000000-0000-4000-8000-000000000002",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        doc_type="lab_report",
        title="Report",
        language="en",
        status="uploaded",
    )
    with pytest.raises(DatabaseError):
        await fake_gateway.rpc(
            "save_document_extraction",
            {
                "p_family_id": FAMILY_ID,
                "p_member_id": MEMBER_APPA,
                "p_document_id": "d1000000-0000-4000-8000-000000000002",
                "p_lab_results": [
                    {"test_name": "HbA1c", "value_numeric": 7.8, "flag": "high"},
                    {"test_name": "Bad", "value_numeric": 1.0, "flag": "not-a-class"},
                ],
                "p_medications": [{"name": "Metformin"}],
            },
        )
    assert fake_gateway.tables.get("lab_results", []) == []
    assert fake_gateway.tables.get("medications", []) == []
