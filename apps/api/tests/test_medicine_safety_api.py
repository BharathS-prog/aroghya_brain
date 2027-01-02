"""GET /families/{id}/medicine-safety endpoint tests, including outsider access."""

from __future__ import annotations

from tests.conftest import (
    EDITOR_ID,
    FAMILY_ID,
    MEMBER_AMMA,
    MEMBER_APPA,
    MEMBER_PAATTI,
    OTHER_FAMILY_ID,
    OTHER_MEMBER,
    OUTSIDER_ID,
    OWNER_ID,
    VIEWER_ID,
    FakeEmbeddings,
    auth_header,
    unit_vector,
)


def _seed_family_medicines(gateway) -> None:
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
        id="med-appa-glycomet",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        name="Glycomet 500",
        dosage="500 mg",
        is_active=True,
    )
    gateway.add(
        "medications",
        id="med-amma-thyro",
        family_id=FAMILY_ID,
        member_id=MEMBER_AMMA,
        name="Thyronorm 50 mcg",
        dosage="50 mcg",
        is_active=True,
    )
    gateway.add(
        "medications",
        id="med-paatti-amlo",
        family_id=FAMILY_ID,
        member_id=MEMBER_PAATTI,
        name="Amlodipine",
        dosage="5 mg",
        is_active=True,
    )
    gateway.add(
        "medications",
        id="med-paatti-ibu",
        family_id=FAMILY_ID,
        member_id=MEMBER_PAATTI,
        name="Ibuprofen",
        dosage="400 mg",
        is_active=True,
    )
    gateway.add(
        "medications",
        id="med-paatti-cal",
        family_id=FAMILY_ID,
        member_id=MEMBER_PAATTI,
        name="Calcium Carbonate + Vitamin D3",
        dosage="500 mg + 250 IU",
        is_active=True,
    )
    for index in range(2):
        gateway.add(
            "knowledge_chunks",
            chunk_id=f"kb-nsaid-{index}",
            title="NSAIDs in older adults with CKD" if index == 0 else "NSAIDs and blood pressure",
            category="elder_caution" if index == 0 else "drug_interaction",
            source="Arogya Brain note",
            content=(
                "NSAIDs can reduce kidney blood flow in older adults with CKD "
                "and raise blood pressure."
            ),
            embedding=unit_vector(0),
        )


def test_medicine_safety_endpoint_returns_matrix_findings_and_cost_savings(
    api_app, client, fake_gateway
):
    _seed_family_medicines(fake_gateway)
    api_app.state.embeddings = FakeEmbeddings()

    response = client.get(
        f"/api/v1/families/{FAMILY_ID}/medicine-safety",
        headers=auth_header(OWNER_ID),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["family_id"] == FAMILY_ID
    assert body["prices_approximate"] is True
    assert "approximate" in body["price_note"].lower()
    assert "not a doctor" in body["disclaimer"].lower()

    matrix = {row["member_id"]: row for row in body["interaction_matrix"]}
    assert set(matrix) == {MEMBER_APPA, MEMBER_AMMA, MEMBER_PAATTI}
    paatti_rows = {row["name"]: row for row in matrix[MEMBER_PAATTI]["medicines"]}
    assert paatti_rows["Ibuprofen"]["severity"] == "high"
    assert paatti_rows["Ibuprofen"]["citations"]
    assert paatti_rows["Ibuprofen"]["citations"][0]["chunk_id"]
    assert paatti_rows["Amlodipine"]["severity"] == "moderate"
    assert paatti_rows["Calcium Carbonate + Vitamin D3"]["severity"] == "none"

    findings = body["findings"]
    high_elder = [
        finding
        for finding in findings
        if finding["category"] == "elder_caution"
        and finding["member_id"] == MEMBER_PAATTI
        and "Ibuprofen" in finding["medicine_names"]
    ]
    assert high_elder and high_elder[0]["severity"] == "high"
    assert high_elder[0]["citation_chunk_ids"]
    assert high_elder[0]["citations"]
    assert 0.0 < high_elder[0]["confidence"] <= 1.0
    for finding in findings:
        if finding["category"] in {"drug_interaction", "elder_caution"}:
            assert finding["citations"], finding["title"]
            assert finding["citation_chunk_ids"] == [
                citation["chunk_id"] for citation in finding["citations"]
            ]

    savings = {item["medicine_name"]: item for item in body["cost_savings"]}
    assert {
        "Glycomet 500",
        "Thyronorm 50 mcg",
        "Amlodipine",
        "Ibuprofen",
        "Calcium Carbonate + Vitamin D3",
    } <= set(savings)
    glycomet = savings["Glycomet 500"]
    assert glycomet["generic_name"] == "Metformin"
    assert glycomet["jan_aushadhi"] is True
    assert glycomet["price_label"] == "approximate"
    assert glycomet["estimated_saving_approx_inr"] == 22.0
    assert all(item["price_label"] == "approximate" for item in body["cost_savings"])
    assert body["total_potential_saving_approx_inr"] > 0
    assert body["degraded_agents"] == []


def test_viewer_can_read_and_outsider_from_another_family_gets_404(api_app, client, fake_gateway):
    _seed_family_medicines(fake_gateway)
    api_app.state.embeddings = FakeEmbeddings()
    fake_gateway.add("family_users", family_id=OTHER_FAMILY_ID, user_id=OUTSIDER_ID, role="owner")

    viewer = client.get(
        f"/api/v1/families/{FAMILY_ID}/medicine-safety",
        headers=auth_header(VIEWER_ID),
    )
    assert viewer.status_code == 200

    outsider = client.get(
        f"/api/v1/families/{FAMILY_ID}/medicine-safety",
        headers=auth_header(OUTSIDER_ID),
    )
    assert outsider.status_code in {403, 404}
    assert outsider.status_code == 404
    assert outsider.json()["error"]["code"] == "NOT_FOUND"

    # The same user can read the family they belong to (empty family here).
    own = client.get(
        f"/api/v1/families/{OTHER_FAMILY_ID}/medicine-safety",
        headers=auth_header(OUTSIDER_ID),
    )
    assert own.status_code == 200
    assert all(row["medicines"] == [] for row in own.json()["interaction_matrix"])
    assert own.json()["cost_savings"] == []


def test_unauthenticated_request_is_rejected(client):
    response = client.get(f"/api/v1/families/{FAMILY_ID}/medicine-safety")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_ERROR"


def test_endpoint_degrades_cleanly_when_embeddings_are_unavailable(api_app, client, fake_gateway):
    class BrokenEmbeddings:
        async def embed_query(self, text: str) -> list[float]:
            raise RuntimeError("embedding model not available")

    _seed_family_medicines(fake_gateway)
    api_app.state.embeddings = BrokenEmbeddings()

    response = client.get(
        f"/api/v1/families/{FAMILY_ID}/medicine-safety",
        headers=auth_header(OWNER_ID),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert "rag" in body["degraded_agents"]
    knowledge_findings = [
        finding
        for finding in body["findings"]
        if finding["category"] in {"drug_interaction", "elder_caution"}
    ]
    assert knowledge_findings
    for finding in knowledge_findings:
        assert finding["citations"] == []
        assert "no reliable reference found" in finding["description"].lower()
    assert any(
        finding["category"] == "elder_caution" and finding["severity"] == "high"
        for finding in body["findings"]
    )
    assert body["cost_savings"]


def test_member_medicine_safety_endpoint_uses_medicines_and_latest_labs(
    api_app, client, fake_gateway
):
    _seed_family_medicines(fake_gateway)
    fake_gateway.add(
        "lab_results",
        id="lab-appa-creatinine",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        test_name="Creatinine",
        test_code="creatinine",
        value_numeric=2.2,
        unit="mg/dL",
        flag="high",
        measured_at="2026-06-10",
    )
    api_app.state.embeddings = FakeEmbeddings()
    base = f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/medicine-safety"

    response = client.get(base, headers=auth_header(OWNER_ID))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["family_id"] == FAMILY_ID
    assert body["member_id"] == MEMBER_APPA
    assert body["member_name"] == "Krishnamurthy R"
    assert body["overall_level"] == "high_risk"
    assert body["active_medicine_count"] == 1
    assert body["total_medicine_count"] == 1
    assert "not a doctor" in body["disclaimer"].lower()
    lab_findings = [f for f in body["findings"] if f["category"] == "lab_flag"]
    assert len(lab_findings) == 1
    finding = lab_findings[0]
    assert finding["member_id"] == MEMBER_APPA
    assert finding["medicine_names"] == ["Glycomet 500"]
    assert finding["title"] == "Metformin with kidney lab changes"
    assert finding["question"]
    assert finding["title_ta"] and finding["description_ta"] and finding["question_ta"]
    assert all(f["member_id"] == MEMBER_APPA for f in body["findings"])

    rerun = client.post(base, headers=auth_header(EDITOR_ID))
    assert rerun.status_code == 200
    assert rerun.json()["overall_level"] == "high_risk"

    viewer = client.get(base, headers=auth_header(VIEWER_ID))
    assert viewer.status_code == 200

    outsider = client.get(base, headers=auth_header(OUTSIDER_ID))
    assert outsider.status_code == 404
    assert outsider.json()["error"]["code"] == "NOT_FOUND"

    # A member with no medicines and no lab flags is safe.
    safe_member = fake_gateway.add(
        "family_members",
        family_id=FAMILY_ID,
        display_name="New Member",
        relation="other",
        conditions=[],
        allergies=[],
    )
    safe = client.get(
        f"/api/v1/families/{FAMILY_ID}/members/{safe_member['id']}/medicine-safety",
        headers=auth_header(OWNER_ID),
    )
    assert safe.status_code == 200
    assert safe.json()["overall_level"] == "safe"
    assert safe.json()["findings"] == []

    missing = client.get(
        f"/api/v1/families/{FAMILY_ID}/members/{OTHER_MEMBER}/medicine-safety",
        headers=auth_header(OWNER_ID),
    )
    assert missing.status_code == 404


def test_family_safety_endpoint_includes_lab_flags(api_app, client, fake_gateway):
    _seed_family_medicines(fake_gateway)
    fake_gateway.add(
        "lab_results",
        id="lab-appa-creatinine",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        test_name="Creatinine",
        test_code="creatinine",
        value_numeric=2.2,
        unit="mg/dL",
        flag="high",
        measured_at="2026-06-10",
    )
    api_app.state.embeddings = FakeEmbeddings()

    response = client.get(
        f"/api/v1/families/{FAMILY_ID}/medicine-safety",
        headers=auth_header(OWNER_ID),
    )
    assert response.status_code == 200, response.text
    lab_flags = [f for f in response.json()["findings"] if f["category"] == "lab_flag"]
    assert any(f["member_id"] == MEMBER_APPA for f in lab_flags)
