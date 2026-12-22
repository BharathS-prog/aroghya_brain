"""Phase 6 backend tests: member contacts, extraction review, export, delete."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.deps import get_public_gateway, get_supabase
from app.main import create_app
from tests.conftest import (
    EDITOR_ID,
    FAMILY_ID,
    MEMBER_AMMA,
    MEMBER_APPA,
    OUTSIDER_ID,
    OWNER_ID,
    VIEWER_ID,
    auth_header,
    make_settings,
)

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).resolve().parents[3]
DOC_ID = "d1000000-0000-4000-8000-000000000001"
OTHER_DOC_ID = "d1000000-0000-4000-8000-000000000002"


def _seed_document(gateway) -> None:
    gateway.add(
        "documents",
        id=DOC_ID,
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        doc_type="lab_report",
        title="Blood report",
        language="en",
        status="needs_confirmation",
        source_file_path=f"{FAMILY_ID}/{MEMBER_APPA}/{DOC_ID}.pdf",
        file_hash="hash-1",
        file_name="report.pdf",
        mime_type="application/pdf",
    )
    gateway.add(
        "documents",
        id=OTHER_DOC_ID,
        family_id=FAMILY_ID,
        member_id=MEMBER_AMMA,
        doc_type="lab_report",
        title="Thyroid report",
        language="en",
        status="uploaded",
    )
    gateway.add(
        "lab_results",
        id="lab-hba1c",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        document_id=DOC_ID,
        test_name="HbA1c",
        test_code="HBA1C",
        value_numeric=7.8,
        value_text=None,
        unit="%",
        reference_low=4.0,
        reference_high=5.6,
        reference_text="4.0 - 5.6",
        flag="high",
        measured_at="2026-11-18",
        confirmed_by_user=False,
    )
    gateway.add(
        "lab_results",
        id="lab-fbs",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        document_id=DOC_ID,
        test_name="Fasting Blood Sugar",
        test_code="FBS",
        value_numeric=142,
        unit="mg/dL",
        reference_low=70,
        reference_high=100,
        reference_text="70 - 100",
        flag="high",
        measured_at="2026-11-18",
        confirmed_by_user=False,
    )
    gateway.add(
        "lab_results",
        id="lab-creat",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        document_id=DOC_ID,
        test_name="Serum Creatinine",
        test_code="CREAT",
        value_numeric=1.1,
        unit="mg/dL",
        reference_low=0.7,
        reference_high=1.3,
        reference_text="0.7 - 1.3",
        flag="normal",
        measured_at="2026-11-18",
        confirmed_by_user=True,
    )
    gateway.add(
        "medications",
        id="med-metformin",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        document_id=DOC_ID,
        name="Metformin",
        dosage="500 mg",
        frequency="Twice daily after food",
        route="oral",
        is_active=True,
        confirmed_by_user=False,
    )
    gateway.add(
        "medications",
        id="med-atorva",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        document_id=DOC_ID,
        name="Atorvastatin",
        dosage="10 mg",
        frequency="Once daily at night",
        route="oral",
        is_active=True,
        confirmed_by_user=False,
    )


# ---------------------------------------------------------------------------
# Member emergency contact fields
# ---------------------------------------------------------------------------
def test_member_create_read_update_emergency_contact(client):
    created = client.post(
        f"/api/v1/families/{FAMILY_ID}/members",
        headers=auth_header(EDITOR_ID),
        json={
            "display_name": "Arjun Krishnamurthy",
            "relation": "son",
            "emergency_contact_name": "  Krishnamurthy R  ",
            "emergency_contact_phone": " +91-9000000001 ",
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    member_id = body["id"]
    assert body["emergency_contact_name"] == "Krishnamurthy R"
    assert body["emergency_contact_phone"] == "+91-9000000001"

    detail = client.get(
        f"/api/v1/families/{FAMILY_ID}/members/{member_id}",
        headers=auth_header(VIEWER_ID),
    )
    assert detail.status_code == 200
    assert detail.json()["emergency_contact_name"] == "Krishnamurthy R"
    assert detail.json()["emergency_contact_phone"] == "+91-9000000001"

    listed = client.get(f"/api/v1/families/{FAMILY_ID}/members", headers=auth_header(VIEWER_ID))
    assert listed.status_code == 200
    match = next(item for item in listed.json() if item["id"] == member_id)
    assert match["emergency_contact_phone"] == "+91-9000000001"

    updated = client.patch(
        f"/api/v1/families/{FAMILY_ID}/members/{member_id}",
        headers=auth_header(EDITOR_ID),
        json={
            "emergency_contact_name": "Lakshmi K",
            "emergency_contact_phone": "  ",
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["emergency_contact_name"] == "Lakshmi K"
    assert updated.json()["emergency_contact_phone"] is None

    cleared = client.patch(
        f"/api/v1/families/{FAMILY_ID}/members/{member_id}",
        headers=auth_header(OWNER_ID),
        json={"emergency_contact_name": None},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["emergency_contact_name"] is None

    viewer_write = client.patch(
        f"/api/v1/families/{FAMILY_ID}/members/{member_id}",
        headers=auth_header(VIEWER_ID),
        json={"emergency_contact_name": "Blocked"},
    )
    assert viewer_write.status_code == 403
    assert viewer_write.json()["error"]["code"] == "FORBIDDEN"


def test_member_contact_fields_reject_long_values(client):
    response = client.post(
        f"/api/v1/families/{FAMILY_ID}/members",
        headers=auth_header(OWNER_ID),
        json={
            "display_name": "Long Contact",
            "relation": "other",
            "emergency_contact_phone": "9" * 41,
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


# ---------------------------------------------------------------------------
# Document read, extraction read, and review
# ---------------------------------------------------------------------------
def test_document_and_extraction_read_endpoints(api_app, client, fake_gateway):
    _seed_document(fake_gateway)

    document = client.get(f"/api/v1/documents/{DOC_ID}", headers=auth_header(VIEWER_ID))
    assert document.status_code == 200
    assert document.json()["title"] == "Blood report"

    extraction = client.get(
        f"/api/v1/documents/{DOC_ID}/extraction", headers=auth_header(VIEWER_ID)
    )
    assert extraction.status_code == 200, extraction.text
    body = extraction.json()
    assert body["document"]["id"] == DOC_ID
    assert len(body["lab_results"]) == 3
    assert len(body["medications"]) == 2
    assert body["all_confirmed"] is False
    assert body["lab_results"][0]["confirmed_by_user"] is False

    listed = client.get(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/documents",
        headers=auth_header(VIEWER_ID),
    )
    assert listed.status_code == 200
    assert [row["id"] for row in listed.json()] == [DOC_ID]

    outsider = client.get(
        f"/api/v1/documents/{DOC_ID}/extraction", headers=auth_header(OUTSIDER_ID)
    )
    assert outsider.status_code == 404
    assert outsider.json()["error"]["code"] == "NOT_FOUND"

    unauthenticated = client.get(f"/api/v1/documents/{DOC_ID}")
    assert unauthenticated.status_code == 401


def test_review_edit_and_confirm_labs_and_medicines(api_app, client, fake_gateway):
    _seed_document(fake_gateway)

    response = client.patch(
        f"/api/v1/documents/{DOC_ID}/extraction",
        headers=auth_header(EDITOR_ID),
        json={
            "confirm": False,
            "lab_results": [
                {"id": "lab-hba1c", "value_numeric": 5.9},
                {"id": "lab-fbs", "value_numeric": 115, "unit": "mg/dL"},
            ],
            "medications": [
                {"id": "med-metformin", "dosage": "1000 mg", "frequency": "Twice daily"},
            ],
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["updated_lab_results"] == 2
    assert body["updated_medications"] == 1
    assert body["confirmed"] is False
    assert body["all_confirmed"] is False
    labs = {row["id"]: row for row in body["lab_results"]}
    # HbA1c 5.9 is borderline (5.7-6.4) and FBS 115 is borderline (>100, <=125).
    assert labs["lab-hba1c"]["value_numeric"] == 5.9
    assert labs["lab-hba1c"]["flag"] == "borderline"
    assert labs["lab-fbs"]["value_numeric"] == 115
    assert labs["lab-fbs"]["flag"] == "borderline"
    meds = {row["id"]: row for row in body["medications"]}
    assert meds["med-metformin"]["dosage"] == "1000 mg"
    assert meds["med-metformin"]["frequency"] == "Twice daily"
    assert meds["med-atorva"]["confirmed_by_user"] is False
    assert body["document"]["status"] == "needs_confirmation"

    calls = [name for name, _ in fake_gateway.rpc_calls]
    assert calls == ["review_document_extraction"]
    rpc_params = fake_gateway.rpc_calls[0][1]
    assert rpc_params["p_confirm"] is False
    assert {row["id"] for row in rpc_params["p_lab_results"]} == {"lab-hba1c", "lab-fbs"}

    confirmed = client.patch(
        f"/api/v1/documents/{DOC_ID}/extraction",
        headers=auth_header(OWNER_ID),
        json={"confirm": True},
    )
    assert confirmed.status_code == 200, confirmed.text
    confirmed_body = confirmed.json()
    assert confirmed_body["confirmed"] is True
    assert confirmed_body["all_confirmed"] is True
    assert confirmed_body["document"]["status"] == "reviewed"
    assert all(row["confirmed_by_user"] for row in confirmed_body["lab_results"])
    assert all(row["confirmed_by_user"] for row in confirmed_body["medications"])
    # Confirm did not overwrite the earlier edits.
    assert {row["id"]: row for row in confirmed_body["lab_results"]}["lab-hba1c"][
        "flag"
    ] == "borderline"

    again = client.get(f"/api/v1/documents/{DOC_ID}/extraction", headers=auth_header(EDITOR_ID))
    assert again.status_code == 200
    assert again.json()["all_confirmed"] is True
    assert again.json()["document"]["status"] == "reviewed"


def test_review_recomputes_flag_and_allows_clearing_fields(api_app, client, fake_gateway):
    _seed_document(fake_gateway)

    response = client.patch(
        f"/api/v1/documents/{DOC_ID}/extraction",
        headers=auth_header(OWNER_ID),
        json={
            "lab_results": [
                {"id": "lab-hba1c", "value_numeric": 6.7},
                {"id": "lab-fbs", "value_numeric": None, "value_text": "120"},
            ],
            "medications": [
                {"id": "med-metformin", "dosage": None, "purpose": "Blood sugar"},
            ],
        },
    )
    assert response.status_code == 200, response.text
    labs = {row["id"]: row for row in response.json()["lab_results"]}
    assert labs["lab-hba1c"]["flag"] == "high"
    assert labs["lab-fbs"]["value_numeric"] is None
    assert labs["lab-fbs"]["value_text"] == "120"
    assert labs["lab-fbs"]["flag"] == "borderline"
    meds = {row["id"]: row for row in response.json()["medications"]}
    assert meds["med-metformin"]["dosage"] is None
    assert meds["med-metformin"]["purpose"] == "Blood sugar"


def test_review_validation_and_access_rules(api_app, client, fake_gateway):
    _seed_document(fake_gateway)
    path = f"/api/v1/documents/{DOC_ID}/extraction"

    viewer = client.patch(path, headers=auth_header(VIEWER_ID), json={"confirm": True})
    assert viewer.status_code == 403
    assert viewer.json()["error"]["code"] == "FORBIDDEN"
    assert fake_gateway.rpc_calls == []

    outsider = client.patch(path, headers=auth_header(OUTSIDER_ID), json={"confirm": True})
    assert outsider.status_code == 404

    # A row from another document is not found in this document.
    wrong_doc = client.patch(
        path,
        headers=auth_header(OWNER_ID),
        json={"lab_results": [{"id": "lab-missing", "value_numeric": 5.0}]},
    )
    assert wrong_doc.status_code == 404
    assert wrong_doc.json()["error"]["code"] == "NOT_FOUND"

    empty_value = client.patch(
        path,
        headers=auth_header(OWNER_ID),
        json={"lab_results": [{"id": "lab-hba1c", "value_numeric": None, "value_text": "  "}]},
    )
    assert empty_value.status_code == 422
    assert empty_value.json()["error"]["code"] == "VALIDATION_ERROR"
    assert fake_gateway.rpc_calls == []

    bad_dates = client.patch(
        path,
        headers=auth_header(OWNER_ID),
        json={
            "medications": [
                {
                    "id": "med-metformin",
                    "start_date": "2026-11-20",
                    "end_date": "2026-11-01",
                }
            ]
        },
    )
    assert bad_dates.status_code == 422
    assert bad_dates.json()["error"]["code"] == "VALIDATION_ERROR"
    assert fake_gateway.rpc_calls == []

    duplicate = client.patch(
        path,
        headers=auth_header(OWNER_ID),
        json={
            "lab_results": [
                {"id": "lab-hba1c", "value_numeric": 6.1},
                {"id": "lab-hba1c", "value_numeric": 6.2},
            ]
        },
    )
    assert duplicate.status_code == 422
    assert fake_gateway.rpc_calls == []

    empty_edit = client.patch(
        path,
        headers=auth_header(OWNER_ID),
        json={"lab_results": [{"id": "lab-hba1c"}]},
    )
    assert empty_edit.status_code == 422

    null_name = client.patch(
        path,
        headers=auth_header(OWNER_ID),
        json={"medications": [{"id": "med-metformin", "name": None}]},
    )
    assert null_name.status_code == 422

    # Failed validation did not change stored rows.
    row = next(r for r in fake_gateway.tables["lab_results"] if r["id"] == "lab-hba1c")
    assert row["value_numeric"] == 7.8
    assert row["confirmed_by_user"] is False

    # Member documents list for another family's member is 404.
    missing_member = client.get(
        f"/api/v1/families/{FAMILY_ID}/members/a0000000-0000-4000-8000-000000000099/documents",
        headers=auth_header(OWNER_ID),
    )
    assert missing_member.status_code == 404


def test_review_clears_stale_flag_and_rejects_inverted_reference_range(
    api_app, client, fake_gateway
):
    _seed_document(fake_gateway)
    path = f"/api/v1/documents/{DOC_ID}/extraction"

    inverted = client.patch(
        path,
        headers=auth_header(OWNER_ID),
        json={"lab_results": [{"id": "lab-hba1c", "reference_low": 9, "reference_high": 2}]},
    )
    assert inverted.status_code == 422
    assert inverted.json()["error"]["code"] == "VALIDATION_ERROR"
    assert fake_gateway.rpc_calls == []

    unmatched = client.patch(
        path,
        headers=auth_header(OWNER_ID),
        json={
            "lab_results": [
                {"id": "lab-hba1c", "test_name": "Zzz Unknown Test", "value_numeric": 12}
            ]
        },
    )
    assert unmatched.status_code == 200, unmatched.text
    renamed = next(row for row in unmatched.json()["lab_results"] if row["id"] == "lab-hba1c")
    assert renamed["flag"] == "unknown"

    unit_only = client.patch(
        path,
        headers=auth_header(OWNER_ID),
        json={"lab_results": [{"id": "lab-creat", "unit": "mg/dL"}]},
    )
    assert unit_only.status_code == 200, unit_only.text
    unchanged = next(row for row in unit_only.json()["lab_results"] if row["id"] == "lab-creat")
    assert unchanged["flag"] == "normal"


# ---------------------------------------------------------------------------
# Reminders list
# ---------------------------------------------------------------------------
def test_member_reminders_endpoint(api_app, client, fake_gateway):
    fake_gateway.add(
        "reminders",
        id="rem-1",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        title="Appa: Metformin 500 mg",
        reminder_type="medication",
        schedule_cron="0 9,21 * * *",
        schedule_description="Every day at 9:00 AM and 9:00 PM",
        channel="telegram",
        is_active=True,
    )
    response = client.get(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/reminders",
        headers=auth_header(VIEWER_ID),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body) == 1
    assert body[0]["title"] == "Appa: Metformin 500 mg"
    assert body[0]["schedule_cron"] == "0 9,21 * * *"

    outsider = client.get(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/reminders",
        headers=auth_header(OUTSIDER_ID),
    )
    assert outsider.status_code == 404


# ---------------------------------------------------------------------------
# Account export and deletion
# ---------------------------------------------------------------------------
def test_export_my_data_returns_health_data(api_app, client, fake_gateway):
    _seed_document(fake_gateway)
    fake_gateway.add(
        "reminders",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        title="Reminder",
        reminder_type="medication",
        schedule_cron="0 9 * * *",
        channel="telegram",
        is_active=True,
    )

    response = client.get("/api/v1/me/export", headers=auth_header(OWNER_ID))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["user"]["id"] == OWNER_ID
    assert len(body["families"]) == 1
    family = body["families"][0]
    assert family["family"]["id"] == FAMILY_ID
    assert len(family["members"]) == 2
    assert len(family["documents"]) == 2
    assert len(family["lab_results"]) == 3
    assert len(family["medications"]) == 2
    assert len(family["reminders"]) == 1
    assert "token_hash" not in str(family["emergency_links"])
    # Seed/imported data for other users is not returned.
    outsider = client.get("/api/v1/me/export", headers=auth_header(OUTSIDER_ID))
    assert outsider.status_code == 200
    assert outsider.json()["families"] == []
    unauthenticated = client.get("/api/v1/me/export")
    assert unauthenticated.status_code == 401


def test_delete_my_data_removes_owned_families_and_auth_user(api_app, client, fake_gateway):
    # Owner gets an owned family plus a viewer membership in another family.
    fake_gateway.add("families", id="f-other", name="Other Family", primary_language="en")
    fake_gateway.add("family_users", family_id="f-other", user_id=OWNER_ID, role="viewer")
    fake_gateway.add(
        "family_members",
        id="m-owner-link",
        family_id="f-other",
        display_name="Owner as member",
        relation="other",
        user_id=OWNER_ID,
    )
    fake_gateway.add(
        "family_members",
        id="m-owner-owned",
        family_id=FAMILY_ID,
        display_name="Owner member",
        relation="self",
        user_id=OWNER_ID,
    )
    fake_gateway.add(
        "documents",
        id="doc-owned",
        family_id=FAMILY_ID,
        member_id="m-owner-owned",
        source_file_path=f"{FAMILY_ID}/m-owner-owned/doc-owned.pdf",
    )
    fake_gateway.add(
        "documents",
        id="doc-other",
        family_id="f-other",
        member_id="m-owner-link",
        source_file_path="f-other/m-owner-link/doc-other.pdf",
    )

    response = client.delete("/api/v1/me", headers=auth_header(OWNER_ID))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body == {
        "deleted": True,
        "user_id": OWNER_ID,
        "deleted_families": 1,
        "removed_memberships": 1,
        "auth_user_deleted": True,
    }
    assert fake_gateway.deleted_auth_users == [OWNER_ID]
    assert (
        "documents",
        f"{FAMILY_ID}/m-owner-owned/doc-owned.pdf",
    ) in fake_gateway.deleted_objects
    assert not any(path.startswith("f-other/") for _, path in fake_gateway.deleted_objects)
    assert not any(row["id"] == FAMILY_ID for row in fake_gateway.tables["families"])
    assert any(row["id"] == "f-other" for row in fake_gateway.tables["families"])
    assert not any(
        row.get("family_id") == "f-other" and row.get("user_id") == OWNER_ID
        for row in fake_gateway.tables["family_users"]
    )
    linked = next(
        row for row in fake_gateway.tables["family_members"] if row["id"] == "m-owner-link"
    )
    assert linked["user_id"] is None

    unauthenticated = client.delete("/api/v1/me")
    assert unauthenticated.status_code == 401


def test_delete_my_data_needs_service_role_configuration():
    settings = make_settings()
    assert settings.supabase_service_configured is False
    application = create_app(settings)
    gateway = None

    class _Gateway:
        async def select(self, *args, **kwargs):
            return []

    gateway = _Gateway()
    application.dependency_overrides[get_supabase] = lambda: gateway
    application.dependency_overrides[get_public_gateway] = lambda: gateway
    with TestClient(application, raise_server_exceptions=False) as client:
        response = client.delete("/api/v1/me", headers=auth_header(OWNER_ID))
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SUPABASE_NOT_CONFIGURED"


def test_delete_my_data_dependency_override_is_not_used_for_other_users(
    api_app, client, fake_gateway
):
    # The fake admin dependency collects the deleted id; a viewer call only
    # removes the viewer membership and never touches other families.
    response = client.delete("/api/v1/me", headers=auth_header(VIEWER_ID))
    assert response.status_code == 200, response.text
    assert response.json()["deleted_families"] == 0
    assert response.json()["removed_memberships"] == 1
    assert fake_gateway.deleted_auth_users == [VIEWER_ID]
    assert any(row["id"] == FAMILY_ID for row in fake_gateway.tables["families"])


# ---------------------------------------------------------------------------
# SQL files
# ---------------------------------------------------------------------------
def test_migration_006_emergency_link_policies_are_owner_only():
    sql = (ROOT / "supabase" / "migrations" / "006_phase5_trends.sql").read_text(encoding="utf-8")
    assert "create policy emergency_share_links_insert_member" not in sql
    assert "create policy emergency_share_links_update_member" not in sql
    assert "create policy emergency_share_links_insert_owner" in sql
    assert "create policy emergency_share_links_update_owner" in sql
    insert_policy = sql.split("create policy emergency_share_links_insert_owner", 1)[1]
    insert_policy = insert_policy.split(";", 1)[0]
    assert "public.is_family_owner(family_id)" in insert_policy
    assert "created_by = auth.uid()" in insert_policy
    update_policy = sql.split("create policy emergency_share_links_update_owner", 1)[1]
    update_policy = update_policy.split(";", 1)[0]
    assert "public.is_family_owner(family_id)" in update_policy
    assert "is_family_member" not in update_policy


def test_migration_007_review_rpc_is_transactional_and_scoped():
    sql = (ROOT / "supabase" / "migrations" / "007_phase6_review.sql").read_text(encoding="utf-8")
    assert "create or replace function public.review_document_extraction" in sql
    assert "p_confirm boolean default false" in sql
    assert "confirmed_by_user = true" in sql
    assert "set status = 'reviewed'" in sql
    for column in (
        "document_id = p_document_id",
        "family_id = p_family_id",
        "member_id = p_member_id",
    ):
        assert column in sql
    assert "security invoker" in sql.lower()
    assert "from public, anon" in sql
    assert "fu.role = 'viewer'" in sql
    assert "grant execute on function public.review_document_extraction" in sql
    assert "lab_result_not_found" in sql
    assert "medication_not_found" in sql
