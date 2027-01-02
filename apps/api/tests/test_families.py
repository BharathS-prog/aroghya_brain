"""Family and family-member CRUD tests, including viewer read-only access."""

from __future__ import annotations

from tests.conftest import (
    EDITOR_ID,
    FAMILY_ID,
    MEMBER_AMMA,
    MEMBER_APPA,
    OTHER_FAMILY_ID,
    OTHER_MEMBER,
    OUTSIDER_ID,
    OWNER_ID,
    VIEWER_ID,
    auth_header,
)


# ---------------------------------------------------------------------------
# Families
# ---------------------------------------------------------------------------
def test_existing_family_user_gets_no_extra_default_family(client, fake_gateway):
    before = len(fake_gateway.tables["families"])
    response = client.get("/api/v1/families", headers=auth_header(OWNER_ID))
    assert response.status_code == 200
    assert len(response.json()) == 1
    assert len(fake_gateway.tables["families"]) == before


def test_list_families_returns_only_own_families(client):
    owner = client.get("/api/v1/families", headers=auth_header(OWNER_ID))
    assert owner.status_code == 200
    owner_body = owner.json()
    assert len(owner_body) == 1
    assert owner_body[0]["id"] == FAMILY_ID
    assert owner_body[0]["role"] == "owner"

    viewer = client.get("/api/v1/families", headers=auth_header(VIEWER_ID))
    assert viewer.status_code == 200
    assert viewer.json()[0]["role"] == "viewer"

    # A new account with no family gets a default family and self member.
    outsider = client.get(
        "/api/v1/families",
        headers=auth_header(OUTSIDER_ID, email="priya.sharma@example.com"),
    )
    assert outsider.status_code == 200
    body = outsider.json()
    assert len(body) == 1
    assert body[0]["name"] == "My Health"
    assert body[0]["role"] == "owner"
    assert body[0]["created_by"] == OUTSIDER_ID


def test_first_families_load_provisions_default_family_and_member(client, fake_gateway):
    headers = auth_header(OUTSIDER_ID, email="priya.sharma@example.com")
    first = client.get("/api/v1/families", headers=headers)
    assert first.status_code == 200, first.text
    family = first.json()[0]

    memberships = [
        row for row in fake_gateway.tables["family_users"] if row["user_id"] == OUTSIDER_ID
    ]
    assert len(memberships) == 1
    assert memberships[0]["family_id"] == family["id"]
    assert memberships[0]["role"] == "owner"

    members = [
        row for row in fake_gateway.tables["family_members"] if row["family_id"] == family["id"]
    ]
    assert len(members) == 1
    assert members[0]["user_id"] == OUTSIDER_ID
    assert members[0]["display_name"] == "priya.sharma"
    assert members[0]["relation"] == "self"

    # The second load does not create another family.
    second = client.get("/api/v1/families", headers=headers)
    assert second.status_code == 200
    assert [item["id"] for item in second.json()] == [family["id"]]
    assert len(fake_gateway.tables["families"]) == 3


def test_create_family_adds_owner_membership(client, fake_gateway):
    response = client.post(
        "/api/v1/families",
        headers=auth_header(OUTSIDER_ID),
        json={"name": "  New Family  ", "primary_language": "en"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["name"] == "New Family"
    assert body["created_by"] == OUTSIDER_ID
    assert body["role"] == "owner"

    rows = fake_gateway.tables["family_users"]
    membership = next(
        row for row in rows if row["family_id"] == body["id"] and row["user_id"] == OUTSIDER_ID
    )
    assert membership["role"] == "owner"


def test_viewer_can_read_family_and_outsider_gets_404(client):
    viewer = client.get(f"/api/v1/families/{FAMILY_ID}", headers=auth_header(VIEWER_ID))
    assert viewer.status_code == 200
    assert viewer.json()["role"] == "viewer"

    outsider = client.get(f"/api/v1/families/{FAMILY_ID}", headers=auth_header(OUTSIDER_ID))
    assert outsider.status_code == 404
    assert outsider.json()["error"]["code"] == "NOT_FOUND"


def test_family_update_and_delete_require_owner(client, fake_gateway):
    viewer_patch = client.patch(
        f"/api/v1/families/{FAMILY_ID}",
        headers=auth_header(VIEWER_ID),
        json={"name": "Viewer edit"},
    )
    assert viewer_patch.status_code == 403
    assert viewer_patch.json()["error"]["code"] == "FORBIDDEN"

    editor_patch = client.patch(
        f"/api/v1/families/{FAMILY_ID}",
        headers=auth_header(EDITOR_ID),
        json={"name": "Editor edit"},
    )
    assert editor_patch.status_code == 403

    owner_patch = client.patch(
        f"/api/v1/families/{FAMILY_ID}",
        headers=auth_header(OWNER_ID),
        json={"name": "Renamed Family"},
    )
    assert owner_patch.status_code == 200
    assert owner_patch.json()["name"] == "Renamed Family"
    assert owner_patch.json()["role"] == "owner"

    viewer_delete = client.delete(f"/api/v1/families/{FAMILY_ID}", headers=auth_header(VIEWER_ID))
    assert viewer_delete.status_code == 403

    owner_delete = client.delete(f"/api/v1/families/{FAMILY_ID}", headers=auth_header(OWNER_ID))
    assert owner_delete.status_code == 204
    assert not any(row["id"] == FAMILY_ID for row in fake_gateway.tables.get("families", []))
    after = client.get(f"/api/v1/families/{FAMILY_ID}", headers=auth_header(OWNER_ID))
    assert after.status_code == 404


def test_family_validation_errors(client):
    blank = client.post(
        "/api/v1/families",
        headers=auth_header(OWNER_ID),
        json={"name": "   "},
    )
    assert blank.status_code == 422
    assert blank.json()["error"]["code"] == "VALIDATION_ERROR"

    empty_patch = client.patch(
        f"/api/v1/families/{OTHER_FAMILY_ID}",
        headers=auth_header(OUTSIDER_ID),
        json={},
    )
    assert empty_patch.status_code == 422
    assert empty_patch.json()["error"]["code"] == "VALIDATION_ERROR"

    null_patch = client.patch(
        f"/api/v1/families/{FAMILY_ID}",
        headers=auth_header(OWNER_ID),
        json={"name": None},
    )
    assert null_patch.status_code == 422


# ---------------------------------------------------------------------------
# Members
# ---------------------------------------------------------------------------
def test_viewer_can_list_and_read_members(client):
    listing = client.get(f"/api/v1/families/{FAMILY_ID}/members", headers=auth_header(VIEWER_ID))
    assert listing.status_code == 200
    assert len(listing.json()) == 2

    detail = client.get(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}",
        headers=auth_header(VIEWER_ID),
    )
    assert detail.status_code == 200
    assert detail.json()["display_name"] == "Krishnamurthy R"
    assert detail.json()["conditions"] == ["type_2_diabetes", "hypertension"]


def test_viewer_cannot_write_members(client):
    create = client.post(
        f"/api/v1/families/{FAMILY_ID}/members",
        headers=auth_header(VIEWER_ID),
        json={"display_name": "Blocked Person", "relation": "other"},
    )
    assert create.status_code == 403
    assert create.json()["error"]["code"] == "FORBIDDEN"

    patch = client.patch(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_AMMA}",
        headers=auth_header(VIEWER_ID),
        json={"nickname": "Blocked"},
    )
    assert patch.status_code == 403

    delete = client.delete(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_AMMA}",
        headers=auth_header(VIEWER_ID),
    )
    assert delete.status_code == 403


def test_editor_member_crud_round_trip(client):
    create = client.post(
        f"/api/v1/families/{FAMILY_ID}/members",
        headers=auth_header(EDITOR_ID),
        json={
            "display_name": "Arjun Krishnamurthy",
            "nickname": "Arjun",
            "relation": "son",
            "date_of_birth": "2006-11-02",
            "gender": "male",
            "blood_group": "B+",
            "height_cm": 174.0,
            "weight_kg": 64.0,
            "conditions": ["allergic_rhinitis"],
            "allergies": [],
            "family_history": [],
            "preferred_language": "en",
        },
    )
    assert create.status_code == 201, create.text
    created = create.json()
    assert created["display_name"] == "Arjun Krishnamurthy"
    assert created["family_id"] == FAMILY_ID

    detail = client.get(
        f"/api/v1/families/{FAMILY_ID}/members/{created['id']}",
        headers=auth_header(OWNER_ID),
    )
    assert detail.status_code == 200
    assert detail.json()["nickname"] == "Arjun"

    updated = client.patch(
        f"/api/v1/families/{FAMILY_ID}/members/{created['id']}",
        headers=auth_header(OWNER_ID),
        json={"nickname": "Junior", "conditions": []},
    )
    assert updated.status_code == 200
    assert updated.json()["nickname"] == "Junior"
    assert updated.json()["conditions"] == []

    deleted = client.delete(
        f"/api/v1/families/{FAMILY_ID}/members/{created['id']}",
        headers=auth_header(OWNER_ID),
    )
    assert deleted.status_code == 204

    missing = client.get(
        f"/api/v1/families/{FAMILY_ID}/members/{created['id']}",
        headers=auth_header(OWNER_ID),
    )
    assert missing.status_code == 404


def test_member_from_other_family_is_not_found(client):
    response = client.get(
        f"/api/v1/families/{FAMILY_ID}/members/{OTHER_MEMBER}",
        headers=auth_header(OWNER_ID),
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_member_validation_error(client):
    response = client.post(
        f"/api/v1/families/{FAMILY_ID}/members",
        headers=auth_header(OWNER_ID),
        json={"display_name": "Bad Relation", "relation": "cousin"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_patch_member_full_profile_updates_all_fields(client):
    response = client.patch(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}",
        headers=auth_header(OWNER_ID),
        json={
            "display_name": "  Krishnamurthy Rao  ",
            "relation": "father",
            "date_of_birth": "1965-05-20",
            "gender": "male",
            "blood_group": "O-",
            "preferred_language": "en",
            "conditions": ["type_2_diabetes", "Hypertension", "", "asthma", "ASTHMA"],
            "allergies": ["penicillin", " sulfa drugs "],
            "emergency_contact_name": "  Lakshmi K  ",
            "emergency_contact_phone": "+91 90000 00002",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["display_name"] == "Krishnamurthy Rao"
    assert body["relation"] == "father"
    assert body["date_of_birth"] == "1965-05-20"
    assert body["gender"] == "male"
    assert body["blood_group"] == "O-"
    assert body["preferred_language"] == "en"
    assert body["conditions"] == ["type_2_diabetes", "Hypertension", "asthma"]
    assert body["allergies"] == ["penicillin", "sulfa drugs"]
    assert body["emergency_contact_name"] == "Lakshmi K"
    assert body["emergency_contact_phone"] == "+91 90000 00002"


def test_patch_member_accepts_age_and_alias_fields(client):
    from datetime import date

    response = client.patch(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_AMMA}",
        headers=auth_header(OWNER_ID),
        json={
            "age": 40,
            "chronic_conditions": ["asthma"],
            "emergency_contact": {"name": "Ravi", "phone": "9876543210"},
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["date_of_birth"] == f"{date.today().year - 40}-01-01"
    assert body["conditions"] == ["asthma"]
    assert body["emergency_contact_name"] == "Ravi"
    assert body["emergency_contact_phone"] == "9876543210"


def test_patch_member_validation_errors(client):
    bad_blood = client.patch(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}",
        headers=auth_header(OWNER_ID),
        json={"blood_group": "C+"},
    )
    assert bad_blood.status_code == 422
    assert bad_blood.json()["error"]["code"] == "VALIDATION_ERROR"

    bad_phone = client.patch(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}",
        headers=auth_header(OWNER_ID),
        json={"emergency_contact_phone": "abc"},
    )
    assert bad_phone.status_code == 422

    bad_age = client.patch(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}",
        headers=auth_header(OWNER_ID),
        json={"age": 200},
    )
    assert bad_age.status_code == 422

    blank_name = client.patch(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}",
        headers=auth_header(OWNER_ID),
        json={"display_name": "   "},
    )
    assert blank_name.status_code == 422

    empty = client.patch(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}",
        headers=auth_header(OWNER_ID),
        json={},
    )
    assert empty.status_code == 422
