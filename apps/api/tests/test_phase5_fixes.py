"""Phase 5 fixes tests: confirmed rows survive re-extraction; wording guard."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.agents.guidance import (
    FORBIDDEN_MEDICAL_PHRASES,
    GUIDANCE_LINE_EN,
    contains_forbidden_medical_wording,
    is_safe_guidance_text,
)
from tests.conftest import FAMILY_ID, MEMBER_APPA

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).resolve().parents[3]


def _document(gateway, document_id: str = "d1000000-0000-4000-8000-000000000050") -> str:
    gateway.add(
        "documents",
        id=document_id,
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        doc_type="lab_report",
        title="Report",
        language="en",
        status="uploaded",
    )
    return document_id


async def test_extraction_save_deletes_only_unconfirmed_rows(fake_gateway):
    document_id = _document(fake_gateway)
    fake_gateway.add(
        "lab_results",
        id="lab-confirmed",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        document_id=document_id,
        test_name="HbA1c",
        value_numeric=7.4,
        unit="%",
        flag="high",
        confirmed_by_user=True,
    )
    fake_gateway.add(
        "lab_results",
        id="lab-unconfirmed",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        document_id=document_id,
        test_name="HbA1c",
        value_numeric=7.8,
        unit="%",
        flag="high",
        confirmed_by_user=False,
    )
    fake_gateway.add(
        "medications",
        id="med-confirmed",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        document_id=document_id,
        name="Metformin",
        confirmed_by_user=True,
    )
    fake_gateway.add(
        "medications",
        id="med-unconfirmed",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        document_id=document_id,
        name="Old dose",
        confirmed_by_user=False,
    )

    result = await fake_gateway.rpc(
        "save_document_extraction",
        {
            "p_family_id": FAMILY_ID,
            "p_member_id": MEMBER_APPA,
            "p_document_id": document_id,
            "p_lab_results": [
                {"test_name": "HbA1c", "value_numeric": 7.9, "unit": "%", "flag": "high"}
            ],
            "p_medications": [{"name": "Metformin", "dosage": "1000 mg"}],
        },
    )

    assert result == {"lab_results": 1, "medications": 1}
    lab_rows = fake_gateway.tables["lab_results"]
    assert [row["id"] for row in lab_rows if row.get("confirmed_by_user")] == ["lab-confirmed"]
    assert lab_rows[0]["value_numeric"] == 7.4
    unconfirmed_labs = [row for row in lab_rows if not row.get("confirmed_by_user")]
    assert len(unconfirmed_labs) == 1
    assert unconfirmed_labs[0]["value_numeric"] == 7.9

    med_rows = fake_gateway.tables["medications"]
    confirmed_meds = [row for row in med_rows if row.get("confirmed_by_user")]
    assert [row["id"] for row in confirmed_meds] == ["med-confirmed"]
    unconfirmed_meds = [row for row in med_rows if not row.get("confirmed_by_user")]
    assert len(unconfirmed_meds) == 1
    assert unconfirmed_meds[0]["dosage"] == "1000 mg"
    assert all(row["name"] != "Old dose" for row in med_rows)


def test_migration_006_filters_confirmed_rows_and_adds_public_rpc():
    sql = (ROOT / "supabase" / "migrations" / "006_phase5_trends.sql").read_text(encoding="utf-8")
    assert sql.count("confirmed_by_user = false") >= 2
    assert "confirmed_by_user boolean not null default false" in sql
    assert "create table if not exists public.emergency_share_links" in sql
    assert "create table if not exists public.emergency_access_logs" in sql
    assert "create or replace function public.get_emergency_summary" in sql
    assert "security definer" in sql.lower()
    assert "create policy emergency_share_links_insert_owner" in sql
    assert "create policy emergency_share_links_update_owner" in sql
    assert "create policy emergency_share_links_insert_member" not in sql
    assert "create policy emergency_share_links_update_member" not in sql


def test_seed_has_hba1c_history_and_emergency_contacts():
    seed = (ROOT / "supabase" / "seed.sql").read_text(encoding="utf-8")
    assert "1b000000-0000-4000-8000-000000000014" in seed
    assert "1b000000-0000-4000-8000-000000000015" in seed
    assert "1b000000-0000-4000-8000-000000000016" in seed
    assert "emergency_contact_name" in seed
    assert "emergency_contact_phone" in seed


def test_guidance_wording_guard():
    assert is_safe_guidance_text(GUIDANCE_LINE_EN) is True
    assert is_safe_guidance_text("HbA1c is rising. This is worth discussing with your doctor.")
    for phrase_text in (
        "You have diabetes.",
        "This proves that you have anaemia.",
        "The report predicts a heart attack.",
        "You should take this medicine twice a day.",
        "It will develop into kidney failure.",
        "நோய் உள்ளது என்று சொல்லலாம்.",
    ):
        assert is_safe_guidance_text(phrase_text) is False, phrase_text
        assert contains_forbidden_medical_wording(phrase_text) in FORBIDDEN_MEDICAL_PHRASES
    assert contains_forbidden_medical_wording(GUIDANCE_LINE_EN) is None
