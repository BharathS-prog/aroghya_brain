"""Member medicine CRUD tests: add, edit, stop/start, delete and access."""

from __future__ import annotations

from tests.conftest import (
    EDITOR_ID,
    FAMILY_ID,
    MEMBER_APPA,
    OUTSIDER_ID,
    OWNER_ID,
    VIEWER_ID,
    auth_header,
)

BASE = f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/medications"


def test_medicine_crud_round_trip(client, fake_gateway):
    created = client.post(
        BASE,
        headers=auth_header(OWNER_ID),
        json={
            "name": "  Metformin 500  ",
            "dosage": "500 mg",
            "frequency": "Morning, After food",
            "is_active": True,
        },
    )
    assert created.status_code == 201, created.text
    medicine = created.json()
    assert medicine["name"] == "Metformin 500"
    assert medicine["dosage"] == "500 mg"
    assert medicine["frequency"] == "Morning, After food"
    assert medicine["family_id"] == FAMILY_ID
    assert medicine["member_id"] == MEMBER_APPA
    assert medicine["is_active"] is True
    assert medicine["confirmed_by_user"] is True
    medicine_id = medicine["id"]

    listing = client.get(BASE, headers=auth_header(VIEWER_ID))
    assert listing.status_code == 200
    assert [row["id"] for row in listing.json()] == [medicine_id]

    stopped = client.patch(
        f"{BASE}/{medicine_id}",
        headers=auth_header(OWNER_ID),
        json={"is_active": False, "frequency": "Night, Before food", "dosage": "1000 mg"},
    )
    assert stopped.status_code == 200, stopped.text
    assert stopped.json()["is_active"] is False
    assert stopped.json()["frequency"] == "Night, Before food"
    assert stopped.json()["dosage"] == "1000 mg"

    restarted = client.patch(
        f"{BASE}/{medicine_id}",
        headers=auth_header(OWNER_ID),
        json={"is_active": True},
    )
    assert restarted.status_code == 200
    assert restarted.json()["is_active"] is True

    deleted = client.delete(f"{BASE}/{medicine_id}", headers=auth_header(OWNER_ID))
    assert deleted.status_code == 204
    assert client.get(BASE, headers=auth_header(OWNER_ID)).json() == []
    assert fake_gateway.tables.get("medications", []) == []


def test_medicine_validation_errors(client):
    blank_name = client.post(
        BASE,
        headers=auth_header(OWNER_ID),
        json={"name": "   "},
    )
    assert blank_name.status_code == 422
    assert blank_name.json()["error"]["code"] == "VALIDATION_ERROR"

    empty_patch = client.patch(
        f"{BASE}/00000000-0000-4000-8000-000000000099",
        headers=auth_header(OWNER_ID),
        json={},
    )
    assert empty_patch.status_code == 422
    assert empty_patch.json()["error"]["code"] == "VALIDATION_ERROR"

    null_name = client.patch(
        f"{BASE}/00000000-0000-4000-8000-000000000099",
        headers=auth_header(OWNER_ID),
        json={"name": None},
    )
    assert null_name.status_code == 422


def test_medicine_access_control(client, fake_gateway):
    viewer_create = client.post(
        BASE,
        headers=auth_header(VIEWER_ID),
        json={"name": "Blocked Medicine"},
    )
    assert viewer_create.status_code == 403
    assert viewer_create.json()["error"]["code"] == "FORBIDDEN"

    editor_create = client.post(
        BASE,
        headers=auth_header(EDITOR_ID),
        json={"name": "Editor Medicine", "dosage": "5 mg"},
    )
    assert editor_create.status_code == 201
    medicine_id = editor_create.json()["id"]

    viewer_patch = client.patch(
        f"{BASE}/{medicine_id}",
        headers=auth_header(VIEWER_ID),
        json={"is_active": False},
    )
    assert viewer_patch.status_code == 403

    viewer_delete = client.delete(f"{BASE}/{medicine_id}", headers=auth_header(VIEWER_ID))
    assert viewer_delete.status_code == 403

    outsider_list = client.get(BASE, headers=auth_header(OUTSIDER_ID))
    assert outsider_list.status_code == 404
    outsider_create = client.post(
        BASE,
        headers=auth_header(OUTSIDER_ID),
        json={"name": "Outsider Medicine"},
    )
    assert outsider_create.status_code == 404

    missing_patch = client.patch(
        f"{BASE}/00000000-0000-4000-8000-000000000099",
        headers=auth_header(OWNER_ID),
        json={"is_active": False},
    )
    assert missing_patch.status_code == 404
    missing_delete = client.delete(
        f"{BASE}/00000000-0000-4000-8000-000000000099",
        headers=auth_header(OWNER_ID),
    )
    assert missing_delete.status_code == 404
