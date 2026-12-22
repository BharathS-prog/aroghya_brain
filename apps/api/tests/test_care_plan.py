"""Care plan tests: wording safety, Tamil output, citations, reminders, access."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import pytest

from app.agents.care_action import CareActionAgent, get_follow_up_rules
from app.agents.guidance import (
    GUIDANCE_LINE_EN,
    GUIDANCE_LINE_TA,
    contains_forbidden_medical_wording,
)
from app.services.rag import RAGService
from tests.conftest import (
    FAMILY_ID,
    MEMBER_APPA,
    OUTSIDER_ID,
    OWNER_ID,
    VIEWER_ID,
    FakeEmbeddings,
    auth_header,
    unit_vector,
)

pytestmark = pytest.mark.anyio

TODAY = date(2026, 12, 20)
TAMIL_MARKER = "மருத்துவரிடம்"


def _member(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": MEMBER_APPA,
        "family_id": FAMILY_ID,
        "display_name": "Krishnamurthy R",
        "nickname": "Appa",
        "relation": "father",
        "date_of_birth": "1968-03-12",
        "gender": "male",
        "blood_group": "B+",
        "conditions": ["type_2_diabetes", "hypertension", "dyslipidemia"],
        "allergies": ["penicillin"],
        "preferred_language": "en",
    }
    data.update(overrides)
    return data


def _labs() -> list[dict[str, Any]]:
    return [
        {
            "id": "lab-hba1c",
            "family_id": FAMILY_ID,
            "member_id": MEMBER_APPA,
            "test_name": "HbA1c",
            "test_code": "HBA1C",
            "value_numeric": 7.8,
            "unit": "%",
            "flag": "high",
            "measured_at": "2026-11-18",
            "confirmed_by_user": False,
        },
        {
            "id": "lab-fbs",
            "family_id": FAMILY_ID,
            "member_id": MEMBER_APPA,
            "test_name": "Fasting Blood Sugar",
            "test_code": "FBS",
            "value_numeric": 142,
            "unit": "mg/dL",
            "flag": "high",
            "measured_at": "2026-11-18",
            "confirmed_by_user": False,
        },
        {
            "id": "lab-ldl",
            "family_id": FAMILY_ID,
            "member_id": MEMBER_APPA,
            "test_name": "LDL Cholesterol",
            "test_code": "LDL",
            "value_numeric": 138,
            "unit": "mg/dL",
            "flag": "high",
            "measured_at": "2026-11-18",
            "confirmed_by_user": False,
        },
        {
            "id": "lab-hgb",
            "family_id": FAMILY_ID,
            "member_id": MEMBER_APPA,
            "test_name": "Hemoglobin",
            "test_code": "HGB",
            "value_numeric": 13.4,
            "unit": "g/dL",
            "flag": "normal",
            "measured_at": "2026-11-18",
            "confirmed_by_user": True,
        },
        {
            "id": "lab-creat",
            "family_id": FAMILY_ID,
            "member_id": MEMBER_APPA,
            "test_name": "Serum Creatinine",
            "test_code": "CREAT",
            "value_numeric": 1.1,
            "unit": "mg/dL",
            "flag": "normal",
            "measured_at": "2026-11-18",
            "confirmed_by_user": False,
        },
    ]


def _meds() -> list[dict[str, Any]]:
    return [
        {
            "id": "med-metformin",
            "family_id": FAMILY_ID,
            "member_id": MEMBER_APPA,
            "name": "Metformin",
            "dosage": "500 mg",
            "frequency": "Twice daily after food",
            "is_active": True,
        },
        {
            "id": "med-atorva",
            "family_id": FAMILY_ID,
            "member_id": MEMBER_APPA,
            "name": "Atorvastatin",
            "dosage": "10 mg",
            "frequency": "Once daily at night",
            "is_active": True,
        },
    ]


def _seed_chunks(gateway) -> None:
    for index in range(2):
        gateway.add(
            "knowledge_chunks",
            chunk_id=f"kb-care-{index}",
            title="HbA1c test reference note" if index == 0 else "Indian food and nutrition",
            category="lab_reference" if index == 0 else "nutrition",
            source="Arogya Brain note",
            content=(
                "HbA1c shows the average blood sugar over 2 to 3 months. "
                "Millets and vegetables can help blood sugar control."
            ),
            embedding=unit_vector(0),
        )


def _seed_member_data(gateway) -> None:
    for row in _labs():
        gateway.add("lab_results", **row)
    for row in _meds():
        gateway.add("medications", **row)


def _has_tamil(text: str) -> bool:
    return any("\u0b80" <= char <= "\u0bff" for char in text)


def _all_texts(body: dict[str, Any]) -> list[str]:
    texts = [body.get("disclaimer", "")]
    for item in body.get("simple_explanation", []):
        texts.append(item["text"])
    for item in body.get("suggested_tests", []):
        texts.extend([item["name"], item["timing"], item["reason"]])
    for item in body.get("doctor_questions", []):
        texts.append(item["text"])
    for item in body.get("medicine_reminders", []):
        texts.extend(
            [
                item["instructions"],
                item["schedule_description"],
                item["medicine_name"],
                item["title"],
            ]
        )
    return [text for text in texts if text]


def _assert_statements_are_labelled(body: dict[str, Any]) -> None:
    statements = [*body.get("simple_explanation", []), *body.get("doctor_questions", [])]
    for statement in statements:
        if statement["citations"]:
            assert statement["label"] == "citation"
            assert statement["citation_chunk_ids"] == [
                citation["chunk_id"] for citation in statement["citations"]
            ]
        else:
            assert statement["label"] == "general information"
            assert statement["citation_chunk_ids"] == []
    for test in body.get("suggested_tests", []):
        if test["citations"]:
            assert test["label"] == "citation"
            assert test["citation_chunk_ids"] == [
                citation["chunk_id"] for citation in test["citations"]
            ]
        else:
            assert test["label"] == "general information"
            assert test["citation_chunk_ids"] == []


def test_follow_up_rules_are_bilingual_and_have_queries():
    rules = get_follow_up_rules()
    assert len(rules) >= 6
    for rule in rules:
        assert rule.name_en and rule.name_ta
        assert rule.timing_en and rule.timing_ta
        assert rule.reason_en and rule.reason_ta
        assert rule.rag_query
    ids = {rule.id for rule in rules}
    assert {"hba1c_repeat", "thyroid_repeat", "nsaid_kidney_check"} <= ids


async def test_care_plan_statements_have_citations_or_general_info_label(fake_gateway):
    _seed_chunks(fake_gateway)
    rag = RAGService(fake_gateway, FakeEmbeddings(), top_k=5, similarity_threshold=0.75)
    agent = CareActionAgent(rag=rag)

    result = await agent.analyze(
        member=_member(),
        lab_results=_labs(),
        medications=_meds(),
        family_id=FAMILY_ID,
        language="en",
        today=TODAY,
    )

    assert result.output is not None
    output = result.output
    assert result.status == "ok"
    body = output.model_dump()
    _assert_statements_are_labelled(body)
    assert 5 <= len(output.doctor_questions) <= 7
    assert output.disclaimer == GUIDANCE_LINE_EN
    assert output.language == "en"
    assert output.simple_explanation
    assert any(
        "worth discussing with your doctor" in item.text.lower()
        for item in output.simple_explanation
    )
    assert [item.rule_id for item in output.suggested_tests] == [
        "hba1c_repeat",
        "fasting_sugar_repeat",
        "lipid_panel",
    ]
    for item in output.suggested_tests:
        assert item.citations
        assert item.label == "citation"
    for text in _all_texts(body):
        assert contains_forbidden_medical_wording(text) is None, text
    reminders = {item.medicine_name: item for item in output.medicine_reminders}
    assert set(reminders) == {"Metformin", "Atorvastatin"}
    assert reminders["Metformin"].times == ["09:00", "21:00"]
    assert reminders["Atorvastatin"].times == ["21:00"]


async def test_care_plan_tamil_output_and_no_diagnostic_wording(fake_gateway):
    _seed_chunks(fake_gateway)
    rag = RAGService(fake_gateway, FakeEmbeddings(), top_k=5, similarity_threshold=0.75)
    agent = CareActionAgent(rag=rag)

    base_hba1c = dict(_labs()[0])
    tamil_labs = [
        {
            **base_hba1c,
            "id": "lab-hba1c-history-2",
            "value_numeric": 6.4,
            "measured_at": "2026-05-16",
        },
        {
            **base_hba1c,
            "id": "lab-hba1c-history-1",
            "value_numeric": 6.9,
            "measured_at": "2026-08-17",
        },
        *_labs(),
    ]
    result = await agent.analyze(
        member=_member(preferred_language="ta"),
        lab_results=tamil_labs,
        medications=_meds(),
        family_id=FAMILY_ID,
        language=None,
        today=TODAY,
    )

    assert result.output is not None
    output = result.output
    assert output.language == "ta"
    assert output.disclaimer == GUIDANCE_LINE_TA
    body = output.model_dump()
    joined = json.dumps(body, ensure_ascii=False)
    assert TAMIL_MARKER in joined
    assert TAMIL_MARKER in output.disclaimer
    assert any(TAMIL_MARKER in item.text for item in output.simple_explanation)
    assert any(_has_tamil(item.text) for item in output.doctor_questions)
    assert any(
        "→" in item.text or "காலப்போக்கில்" in item.text for item in output.simple_explanation
    )
    assert 5 <= len(output.doctor_questions) <= 7
    for text in _all_texts(body):
        assert contains_forbidden_medical_wording(text) is None, text
    reminders = {item.medicine_name: item for item in output.medicine_reminders}
    assert reminders["Metformin"].times == ["09:00", "21:00"]
    assert "தினமும்" in reminders["Metformin"].schedule_description


async def test_low_similarity_statements_are_labelled_general_information(fake_gateway):
    _seed_chunks(fake_gateway)
    embeddings = FakeEmbeddings(query_vector=unit_vector(1))
    rag = RAGService(fake_gateway, embeddings, top_k=5, similarity_threshold=0.75)
    agent = CareActionAgent(rag=rag)

    result = await agent.analyze(
        member=_member(),
        lab_results=_labs(),
        medications=_meds(),
        family_id=FAMILY_ID,
        language="en",
        today=TODAY,
    )

    assert result.output is not None
    output = result.output
    assert output.no_reliable_reference_found is True
    body = output.model_dump()
    _assert_statements_are_labelled(body)
    for statement in [*output.simple_explanation, *output.doctor_questions]:
        assert statement.citations == []
        assert statement.label == "general information"
    for test in output.suggested_tests:
        assert test.citations == []
        assert test.label == "general information"
    assert 5 <= len(output.doctor_questions) <= 7
    for text in _all_texts(body):
        assert contains_forbidden_medical_wording(text) is None, text


async def test_care_plan_without_data_still_has_questions(fake_gateway):
    agent = CareActionAgent(rag=None)
    result = await agent.analyze(
        member=_member(conditions=[], allergies=[], preferred_language="en"),
        lab_results=[],
        medications=[],
        family_id=FAMILY_ID,
        language="en",
        today=TODAY,
    )

    assert result.output is not None
    output = result.output
    assert 5 <= len(output.doctor_questions) <= 7
    assert output.suggested_tests == []
    assert output.medicine_reminders == []
    assert any("no recent lab results" in item.text.lower() for item in output.simple_explanation)
    for statement in [*output.simple_explanation, *output.doctor_questions]:
        assert statement.citations == []
        assert statement.label == "general information"


def test_care_plan_endpoint_english_and_tamil(api_app, client, fake_gateway):
    _seed_chunks(fake_gateway)
    _seed_member_data(fake_gateway)
    api_app.state.embeddings = FakeEmbeddings()

    english = client.post(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/care-plan",
        headers=auth_header(OWNER_ID),
        json={"language": "en"},
    )
    assert english.status_code == 200, english.text
    body = english.json()
    assert body["language"] == "en"
    assert body["disclaimer"] == GUIDANCE_LINE_EN
    assert 5 <= len(body["doctor_questions"]) <= 7
    _assert_statements_are_labelled(body)
    for text in _all_texts(body):
        assert contains_forbidden_medical_wording(text) is None, text
    assert body["suggested_tests"]
    assert body["medicine_reminders"]
    rows = fake_gateway.tables["reminders"]
    assert len(rows) == len(body["medicine_reminders"]) == 2
    assert all(item["reminder_id"] for item in body["medicine_reminders"])

    # Calling again reuses the same reminder rows (no duplicates).
    again = client.post(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/care-plan",
        headers=auth_header(OWNER_ID),
        json={"language": "en"},
    )
    assert again.status_code == 200
    assert len(fake_gateway.tables["reminders"]) == 2
    assert [item["reminder_id"] for item in again.json()["medicine_reminders"]] == [
        item["reminder_id"] for item in body["medicine_reminders"]
    ]

    tamil = client.post(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/care-plan",
        headers=auth_header(OWNER_ID),
        json={"language": "ta"},
    )
    assert tamil.status_code == 200, tamil.text
    tamil_body = tamil.json()
    assert tamil_body["language"] == "ta"
    assert tamil_body["disclaimer"] == GUIDANCE_LINE_TA
    assert TAMIL_MARKER in json.dumps(tamil_body, ensure_ascii=False)
    assert 5 <= len(tamil_body["doctor_questions"]) <= 7
    _assert_statements_are_labelled(tamil_body)
    for text in _all_texts(tamil_body):
        assert contains_forbidden_medical_wording(text) is None, text

    # Without a language in the body, the member profile language (ta) is used.
    defaulted = client.post(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/care-plan",
        headers=auth_header(OWNER_ID),
        json={"create_reminders": False},
    )
    assert defaulted.status_code == 200
    assert defaulted.json()["language"] == "ta"


def test_care_plan_endpoint_access_rules(api_app, client, fake_gateway):
    _seed_chunks(fake_gateway)
    _seed_member_data(fake_gateway)
    api_app.state.embeddings = FakeEmbeddings()
    path = f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/care-plan"

    viewer = client.post(path, headers=auth_header(VIEWER_ID), json={"language": "en"})
    assert viewer.status_code == 403
    assert viewer.json()["error"]["code"] == "FORBIDDEN"

    outsider = client.post(path, headers=auth_header(OUTSIDER_ID), json={"language": "en"})
    assert outsider.status_code in {403, 404}
    assert outsider.status_code == 404
    assert outsider.json()["error"]["code"] == "NOT_FOUND"

    unauthenticated = client.post(path, json={"language": "en"})
    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["error"]["code"] == "AUTH_ERROR"
    assert fake_gateway.tables.get("reminders", []) == []
