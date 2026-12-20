"""Medicine Safety and Cost Saver agent tests."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from app.agents.cost_saver import CostSaverAgent
from app.agents.medicine_safety import MedicineSafetyAgent
from app.services.rag import RAGService
from tests.conftest import (
    FAMILY_ID,
    MEMBER_AMMA,
    MEMBER_APPA,
    MEMBER_PAATTI,
    FakeEmbeddings,
    FakeSupabaseGateway,
    unit_vector,
)

pytestmark = pytest.mark.anyio

TODAY = date(2026, 12, 20)
KNOWLEDGE_CATEGORIES = {"drug_interaction", "elder_caution"}


def make_member(
    member_id: str,
    *,
    name: str,
    dob: str | None,
    conditions: list[str] | None = None,
    allergies: list[str] | None = None,
    relation: str = "other",
    nickname: str | None = None,
) -> dict[str, Any]:
    return {
        "id": member_id,
        "family_id": FAMILY_ID,
        "display_name": name,
        "nickname": nickname,
        "relation": relation,
        "date_of_birth": dob,
        "conditions": list(conditions or []),
        "allergies": list(allergies or []),
    }


def make_medicine(
    medicine_id: str,
    member_id: str,
    name: str,
    *,
    dosage: str | None = None,
    is_active: bool = True,
    end_date: str | None = None,
) -> dict[str, Any]:
    return {
        "id": medicine_id,
        "family_id": FAMILY_ID,
        "member_id": member_id,
        "name": name,
        "dosage": dosage,
        "is_active": is_active,
        "end_date": end_date,
    }


def make_rag(*, query_vector: list[float] | None = None) -> RAGService:
    gateway = FakeSupabaseGateway()
    for index in range(2):
        gateway.add(
            "knowledge_chunks",
            chunk_id=f"kb-{index}-001",
            title=["NSAIDs in CKD", "NSAIDs and blood pressure"][index],
            category="elder_caution" if index == 0 else "drug_interaction",
            source="Arogya Brain note",
            content=(
                "NSAIDs can reduce kidney blood flow and raise blood pressure "
                "in older adults with CKD."
            ),
            embedding=unit_vector(0),
        )
    embeddings = FakeEmbeddings(query_vector=query_vector)
    return RAGService(gateway, embeddings, top_k=5, similarity_threshold=0.75)


def paatti_member() -> dict[str, Any]:
    return make_member(
        MEMBER_PAATTI,
        name="Saraswathi",
        nickname="Paatti",
        relation="grandmother",
        dob="1950-01-05",
        conditions=["osteoarthritis", "hypertension", "ckd_stage_3"],
        allergies=["sulfa_drugs"],
    )


def paatti_medicines() -> list[dict[str, Any]]:
    return [
        make_medicine("med-amlodipine", MEMBER_PAATTI, "Amlodipine", dosage="5 mg"),
        make_medicine("med-paracetamol", MEMBER_PAATTI, "Paracetamol", dosage="650 mg"),
        make_medicine(
            "med-calcium", MEMBER_PAATTI, "Calcium Carbonate + Vitamin D3", dosage="500 mg"
        ),
        make_medicine("med-ibuprofen", MEMBER_PAATTI, "Ibuprofen", dosage="400 mg"),
    ]


async def test_seed_grandmother_ckd_with_nsaid_is_flagged_high_with_citation():
    agent = MedicineSafetyAgent(rag=make_rag())
    result = await agent.analyze(
        members=[paatti_member()],
        medications=paatti_medicines(),
        family_id=FAMILY_ID,
        today=TODAY,
    )

    assert result.status == "ok"
    assert result.output is not None
    findings = result.output.findings

    elder = [
        finding
        for finding in findings
        if finding.category == "elder_caution"
        and finding.member_id == MEMBER_PAATTI
        and "Ibuprofen" in finding.medicine_names
    ]
    assert len(elder) == 1
    assert elder[0].severity == "high"
    assert 0.0 < elder[0].confidence <= 1.0
    assert "discuss with your doctor" in elder[0].description.lower()
    assert "ckd" in elder[0].description.lower() or "kidney" in elder[0].description.lower()
    assert elder[0].citation_chunk_ids
    assert len(elder[0].citations) == len(elder[0].citation_chunk_ids)
    assert {citation.chunk_id for citation in elder[0].citations} == set(
        elder[0].citation_chunk_ids
    )

    interaction = [
        finding
        for finding in findings
        if finding.category == "drug_interaction"
        and set(finding.medicine_names) == {"Ibuprofen", "Amlodipine"}
    ]
    assert len(interaction) == 1
    assert interaction[0].severity == "moderate"
    assert interaction[0].citations
    assert "may interact" in interaction[0].description.lower()

    # Every knowledge-based finding carries at least one citation.
    knowledge_findings = [
        finding for finding in findings if finding.category in KNOWLEDGE_CATEGORIES
    ]
    assert knowledge_findings
    for finding in knowledge_findings:
        assert finding.citations, finding.title
        assert finding.citation_chunk_ids == [item.chunk_id for item in finding.citations]

    matrix = result.output.interaction_matrix
    assert len(matrix) == 1
    rows = {row.name: row for row in matrix[0].medicines}
    assert set(rows) == {
        "Amlodipine",
        "Paracetamol",
        "Calcium Carbonate + Vitamin D3",
        "Ibuprofen",
    }
    assert rows["Ibuprofen"].severity == "high"
    assert rows["Ibuprofen"].citations
    assert rows["Amlodipine"].severity == "moderate"
    assert rows["Amlodipine"].citations
    assert rows["Paracetamol"].severity == "none"
    assert rows["Calcium Carbonate + Vitamin D3"].severity == "none"
    assert rows["Ibuprofen"].ingredients == ["ibuprofen"]


async def test_low_similarity_returns_no_reliable_reference_instead_of_guessing():
    agent = MedicineSafetyAgent(rag=make_rag(query_vector=unit_vector(1)))
    result = await agent.analyze(
        members=[paatti_member()],
        medications=paatti_medicines(),
        family_id=FAMILY_ID,
        today=TODAY,
    )

    assert result.status == "ok"
    assert result.output is not None
    assert result.output.no_reliable_reference_found is True
    knowledge_findings = [
        finding for finding in result.output.findings if finding.category in KNOWLEDGE_CATEGORIES
    ]
    assert knowledge_findings
    for finding in knowledge_findings:
        assert finding.citations == []
        assert finding.citation_chunk_ids == []
        assert "no reliable reference found" in finding.description.lower()

    # The deterministic rules still flag the high-risk pair.
    elder = next(
        finding
        for finding in knowledge_findings
        if finding.category == "elder_caution" and "Ibuprofen" in finding.medicine_names
    )
    assert elder.severity == "high"
    assert result.output.interaction_matrix[0].medicines[3].severity == "high"


async def test_rag_failure_degrades_but_keeps_rule_findings():
    class BrokenEmbeddings:
        async def embed_query(self, text: str) -> list[float]:
            raise RuntimeError("model missing")

    gateway = FakeSupabaseGateway()
    rag = RAGService(gateway, BrokenEmbeddings(), top_k=5, similarity_threshold=0.75)
    agent = MedicineSafetyAgent(rag=rag)

    result = await agent.analyze(
        members=[paatti_member()],
        medications=paatti_medicines(),
        family_id=FAMILY_ID,
        today=TODAY,
    )

    assert result.status == "degraded"
    assert result.mode == "rule_fallback"
    assert "rag" in result.degraded_agents
    assert result.output is not None
    assert result.output.no_reliable_reference_found is True
    assert any(finding.severity == "high" for finding in result.output.findings)
    for finding in result.output.findings:
        if finding.category in KNOWLEDGE_CATEGORIES:
            assert finding.citation_chunk_ids == []
            assert "no reliable reference found" in finding.description.lower()


async def test_cross_member_duplicate_salt_is_detected():
    appa = make_member(MEMBER_APPA, name="Krishnamurthy R", nickname="Appa", dob="1968-03-12")
    amma = make_member(MEMBER_AMMA, name="Lakshmi K", nickname="Amma", dob="1972-08-25")
    medications = [
        make_medicine("med-appa-dolo", MEMBER_APPA, "Dolo 650", dosage="650 mg"),
        make_medicine("med-amma-para", MEMBER_AMMA, "Paracetamol 650 mg", dosage="650 mg"),
        make_medicine("med-appa-atorva", MEMBER_APPA, "Atorva 10 mg", dosage="10 mg"),
    ]
    agent = MedicineSafetyAgent(rag=None)

    result = await agent.analyze(
        members=[appa, amma],
        medications=medications,
        family_id=FAMILY_ID,
        today=TODAY,
    )

    assert result.output is not None
    duplicates = [
        finding for finding in result.output.findings if finding.category == "duplicate_salt"
    ]
    assert len(duplicates) == 1
    duplicate = duplicates[0]
    assert duplicate.member_id is None
    assert "Paracetamol" in (duplicate.title or "")
    assert set(duplicate.medicine_names) == {"Dolo 650", "Paracetamol 650 mg"}
    assert "double dosing" in duplicate.description.lower()
    assert "doctor or pharmacist" in duplicate.description.lower()
    assert duplicate.confidence > 0.0
    matrix = {row.member_id: row for row in result.output.interaction_matrix}
    for member_id in (MEMBER_APPA, MEMBER_AMMA):
        paracetamol_rows = [
            row for row in matrix[member_id].medicines if "paracetamol" in row.ingredients
        ]
        assert paracetamol_rows[0].severity == "moderate"


async def test_allergy_conflict_is_flagged_from_brand_name():
    appa = make_member(
        MEMBER_APPA,
        name="Krishnamurthy R",
        nickname="Appa",
        dob="1968-03-12",
        allergies=["penicillin"],
    )
    medications = [make_medicine("med-mox", MEMBER_APPA, "Mox 500", dosage="500 mg")]
    agent = MedicineSafetyAgent(rag=make_rag())

    result = await agent.analyze(
        members=[appa],
        medications=medications,
        family_id=FAMILY_ID,
        today=TODAY,
    )

    assert result.output is not None
    allergy = [
        finding for finding in result.output.findings if finding.category == "allergy_conflict"
    ]
    assert len(allergy) == 1
    assert allergy[0].severity == "high"
    assert allergy[0].confidence >= 0.9
    assert "penicillin" in allergy[0].description.lower()
    assert "doctor or pharmacist" in allergy[0].description.lower()
    assert "Amoxicillin" in allergy[0].description


async def test_sulfa_allergy_and_expired_or_inactive_medicines():
    appa = make_member(
        MEMBER_APPA,
        name="Krishnamurthy R",
        dob="1968-03-12",
        allergies=["sulfa_drugs"],
    )
    medications = [
        make_medicine("med-bactrim", MEMBER_APPA, "Co-trimoxazole 480 mg"),
        make_medicine("med-old-nsaid", MEMBER_APPA, "Ibuprofen 400 mg", end_date="2025-01-01"),
        make_medicine("med-off", MEMBER_APPA, "Naproxen 250 mg", is_active=False),
    ]
    agent = MedicineSafetyAgent(rag=None)

    result = await agent.analyze(
        members=[appa],
        medications=medications,
        family_id=FAMILY_ID,
        today=TODAY,
    )

    assert result.output is not None
    categories = [finding.category for finding in result.output.findings]
    assert categories == ["allergy_conflict"]
    assert result.output.findings[0].medicine_names == ["Co-trimoxazole 480 mg"]
    assert [row.name for row in result.output.interaction_matrix[0].medicines] == [
        "Co-trimoxazole 480 mg"
    ]


async def test_levothyroxine_and_calcium_interaction_is_flagged_same_member():
    amma = make_member(
        MEMBER_AMMA,
        name="Lakshmi K",
        dob="1972-08-25",
        conditions=["hypothyroidism"],
    )
    medications = [
        make_medicine("med-thyro", MEMBER_AMMA, "Thyronorm 50 mcg"),
        make_medicine("med-cal", MEMBER_AMMA, "Shelcal 500"),
    ]
    agent = MedicineSafetyAgent(rag=make_rag())

    result = await agent.analyze(
        members=[amma],
        medications=medications,
        family_id=FAMILY_ID,
        today=TODAY,
    )

    assert result.output is not None
    interactions = [
        finding for finding in result.output.findings if finding.category == "drug_interaction"
    ]
    assert len(interactions) == 1
    assert interactions[0].severity == "moderate"
    assert set(interactions[0].medicine_names) == {"Thyronorm 50 mcg", "Shelcal 500"}
    assert interactions[0].citations


async def test_cost_saver_lists_generics_with_approximate_prices():
    appa = make_member(MEMBER_APPA, name="Krishnamurthy R", dob="1968-03-12")
    amma = make_member(MEMBER_AMMA, name="Lakshmi K", dob="1972-08-25")
    medications = [
        make_medicine("med-glycomet", MEMBER_APPA, "Glycomet 500", dosage="500 mg"),
        make_medicine("med-metformin", MEMBER_AMMA, "Metformin 500 mg"),
        make_medicine("med-dolo", MEMBER_APPA, "Dolo 650", dosage="650 mg"),
        make_medicine("med-shelcal", MEMBER_APPA, "Shelcal 500"),
        make_medicine("med-unknown", MEMBER_APPA, "Unknown Herbal Tonic"),
        make_medicine("med-inactive", MEMBER_APPA, "Brufen 400 mg", is_active=False),
    ]

    result = await CostSaverAgent().analyze(
        members=[appa, amma], medications=medications, today=TODAY
    )

    assert result.status == "ok"
    assert result.output is not None
    output = result.output
    assert output.prices_approximate is True
    assert "approximate" in output.price_note.lower()

    suggestions = {item.medicine_name: item for item in output.suggestions}
    assert set(suggestions) == {"Glycomet 500", "Metformin 500 mg", "Dolo 650", "Shelcal 500"}
    glycomet = suggestions["Glycomet 500"]
    assert glycomet.salt == "Metformin"
    assert glycomet.generic_name == "Metformin"
    assert glycomet.brand_name == "Glycomet"
    assert glycomet.brand_price_approx_inr == 28.0
    assert glycomet.generic_price_approx_inr == 12.0
    assert glycomet.jan_aushadhi is True
    assert glycomet.jan_aushadhi_price_approx_inr == 6.0
    assert glycomet.estimated_saving_approx_inr == 22.0
    assert glycomet.price_label == "approximate"
    assert glycomet.member_name == "Krishnamurthy R"

    generic = suggestions["Metformin 500 mg"]
    assert generic.generic_name == "Metformin"
    assert generic.brand_name is None
    assert generic.brand_price_approx_inr is None
    assert generic.estimated_saving_approx_inr is None
    assert generic.jan_aushadhi is True

    calcium = suggestions["Shelcal 500"]
    assert calcium.generic_name == "Calcium Carbonate + Vitamin D3"
    assert calcium.jan_aushadhi is True

    assert all(item.price_label == "approximate" for item in output.suggestions)
    assert output.total_potential_saving_approx_inr == pytest.approx(22.0 + 17.0 + 80.0)
