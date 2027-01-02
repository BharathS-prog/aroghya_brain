"""Emergency summary tests: QR link, expiry, revoke, public read-only view, log."""

from __future__ import annotations

import base64
from datetime import UTC, date, datetime, timedelta
from urllib.parse import urlparse

import pytest

from app.agents.guidance import member_age_on
from app.agents.state import EmergencySummary
from app.services.emergency_summary import (
    EmergencySummaryService,
    generate_qr_data_url,
    hash_token,
    render_emergency_summary_html,
)
from tests.conftest import (
    EDITOR_ID,
    FAMILY_ID,
    MEMBER_APPA,
    OUTSIDER_ID,
    OWNER_ID,
    VIEWER_ID,
    auth_header,
    make_settings,
)

pytestmark = pytest.mark.anyio

SUMMARY_KEYS = {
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


def _seed_emergency(gateway) -> None:
    for row in gateway.tables["family_members"]:
        if row["id"] == MEMBER_APPA:
            row["emergency_contact_name"] = "Lakshmi K (wife)"
            row["emergency_contact_phone"] = "+91-9000000002"
    gateway.add(
        "medications",
        id="med-metformin",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        name="Metformin",
        dosage="500 mg",
        frequency="Twice daily after food",
        is_active=True,
    )
    gateway.add(
        "medications",
        id="med-inactive",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        name="Old medicine",
        dosage="10 mg",
        is_active=False,
    )
    gateway.add(
        "medications",
        id="med-ended",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        name="Ended medicine",
        dosage="5 mg",
        is_active=True,
        end_date="2025-01-01",
    )


def _create_link(client, **kwargs):
    return client.post(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/emergency-summary",
        headers=auth_header(OWNER_ID),
        **kwargs,
    )


def _token_from_url(url: str) -> str:
    return urlparse(url).path.rstrip("/").split("/")[-1]


def test_create_returns_qr_expiring_link_and_summary(api_app, client, fake_gateway):
    _seed_emergency(fake_gateway)

    response = _create_link(client)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["family_id"] == FAMILY_ID
    assert body["member_id"] == MEMBER_APPA
    assert body["ttl_hours"] == 24
    assert body["link_id"]
    parsed = urlparse(body["url"])
    assert parsed.scheme == "http"
    assert parsed.path.startswith("/api/v1/public/emergency/")
    token = _token_from_url(body["url"])
    assert len(token) >= 16
    assert "not a diagnosis" in body["disclaimer"].lower()

    qr = body["qr_data_url"]
    assert qr.startswith("data:image/png;base64,")
    png = base64.b64decode(qr.split(",", 1)[1])
    assert png.startswith(b"\x89PNG\r\n\x1a\n")

    expires_at = datetime.fromisoformat(body["expires_at"].replace("Z", "+00:00"))
    delta = expires_at - datetime.now(UTC)
    assert timedelta(hours=23) < delta <= timedelta(hours=25)

    links = fake_gateway.tables["emergency_share_links"]
    assert len(links) == 1
    assert links[0]["token_hash"] == hash_token(token)
    assert token not in links[0]["token_hash"]
    assert links[0]["family_id"] == FAMILY_ID
    assert links[0]["member_id"] == MEMBER_APPA
    assert links[0]["created_by"] == OWNER_ID
    assert links[0].get("revoked_at") is None

    summary = body["summary"]
    assert summary["name"] == "Krishnamurthy R"
    assert summary["age"] == member_age_on("1968-03-12", date.today())
    assert summary["blood_group"] == "B+"
    assert summary["allergies"] == ["penicillin"]
    assert summary["conditions"] == ["type_2_diabetes", "hypertension"]
    assert summary["active_medicines"] == [
        {"name": "Metformin", "dosage": "500 mg", "frequency": "Twice daily after food"}
    ]
    assert summary["emergency_contact"] == {
        "name": "Lakshmi K (wife)",
        "phone": "+91-9000000002",
    }


def test_public_link_is_read_only_logs_every_access_and_serves_html(api_app, client, fake_gateway):
    _seed_emergency(fake_gateway)
    created = _create_link(client).json()
    token = _token_from_url(created["url"])
    path = urlparse(created["url"]).path

    json_response = client.get(path, headers={"User-Agent": "emergency-test/1.0"})
    assert json_response.status_code == 200, json_response.text
    summary = json_response.json()
    assert set(summary) == SUMMARY_KEYS
    assert summary["name"] == "Krishnamurthy R"
    assert summary["active_medicines"][0]["name"] == "Metformin"
    assert FAMILY_ID not in json_response.text
    assert created["link_id"] not in json_response.text
    assert token not in json_response.text

    logs = fake_gateway.tables["emergency_access_logs"]
    assert len(logs) == 1
    assert logs[0]["link_id"] == created["link_id"]
    assert logs[0]["family_id"] == FAMILY_ID
    assert logs[0]["user_agent"] == "emergency-test/1.0"
    assert logs[0]["ip_address"]

    html_response = client.get(
        path,
        headers={"Accept": "text/html", "User-Agent": "phone-browser/1.0"},
    )
    assert html_response.status_code == 200
    assert html_response.headers["content-type"].startswith("text/html")
    assert "Emergency Health Summary" in html_response.text
    assert "Krishnamurthy R" in html_response.text
    assert "Metformin" in html_response.text
    assert "Lakshmi K (wife)" in html_response.text
    assert "<script" not in html_response.text
    assert FAMILY_ID not in html_response.text
    assert created["link_id"] not in html_response.text

    logs = fake_gateway.tables["emergency_access_logs"]
    assert len(logs) == 2
    assert logs[1]["user_agent"] == "phone-browser/1.0"


def test_expired_link_returns_404_and_access_is_logged(api_app, client, fake_gateway):
    _seed_emergency(fake_gateway)
    token = "expired-token-for-test-1234567890"
    fake_gateway.add(
        "emergency_share_links",
        id="link-expired",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        token_hash=hash_token(token),
        expires_at=(datetime.now(UTC) - timedelta(hours=1)).isoformat(),
        revoked_at=None,
    )

    response = client.get(f"/api/v1/public/emergency/{token}")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
    logs = fake_gateway.tables["emergency_access_logs"]
    assert len(logs) == 1
    assert logs[0]["link_id"] == "link-expired"


def test_unknown_token_returns_404(client):
    response = client.get("/api/v1/public/emergency/unknown-token-1234567890")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_owner_can_revoke_and_revoked_link_stops_working(api_app, client, fake_gateway):
    _seed_emergency(fake_gateway)
    created = _create_link(client).json()
    token = _token_from_url(created["url"])
    path = urlparse(created["url"]).path

    revoked = client.delete(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/emergency-summary",
        headers=auth_header(OWNER_ID),
    )
    assert revoked.status_code == 200, revoked.text
    body = revoked.json()
    assert body["revoked"] is True
    assert body["revoked_count"] == 1
    assert body["link_id"] == created["link_id"]
    link_row = fake_gateway.tables["emergency_share_links"][0]
    assert link_row["revoked_at"] is not None

    public = client.get(path)
    assert public.status_code == 404
    assert public.json()["error"]["code"] == "NOT_FOUND"
    logs = fake_gateway.tables["emergency_access_logs"]
    assert len(logs) == 1
    assert logs[0]["link_id"] == created["link_id"]
    assert token not in str(logs[0])

    second = client.delete(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/emergency-summary",
        headers=auth_header(OWNER_ID),
    )
    assert second.status_code == 404
    assert second.json()["error"]["code"] == "NOT_FOUND"


def test_emergency_endpoint_access_rules(api_app, client, fake_gateway):
    _seed_emergency(fake_gateway)
    base = f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/emergency-summary"

    viewer = client.post(base, headers=auth_header(VIEWER_ID))
    assert viewer.status_code == 403
    assert viewer.json()["error"]["code"] == "FORBIDDEN"

    outsider_post = client.post(base, headers=auth_header(OUTSIDER_ID))
    assert outsider_post.status_code in {403, 404}
    assert outsider_post.status_code == 404
    assert outsider_post.json()["error"]["code"] == "NOT_FOUND"

    outsider_delete = client.delete(base, headers=auth_header(OUTSIDER_ID))
    assert outsider_delete.status_code in {403, 404}

    unauthenticated = client.post(base)
    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["error"]["code"] == "AUTH_ERROR"

    # Linking is owner-only now (RLS and route agree): editors get 403.
    editor_create = client.post(base, headers=auth_header(EDITOR_ID))
    assert editor_create.status_code == 403
    assert editor_create.json()["error"]["code"] == "FORBIDDEN"
    assert fake_gateway.tables.get("emergency_share_links", []) == []

    created = client.post(base, headers=auth_header(OWNER_ID))
    assert created.status_code == 201, created.text

    editor_revoke = client.delete(base, headers=auth_header(EDITOR_ID))
    assert editor_revoke.status_code == 403
    assert editor_revoke.json()["error"]["code"] == "FORBIDDEN"

    owner_revoke = client.delete(base, headers=auth_header(OWNER_ID))
    assert owner_revoke.status_code == 200


def test_custom_ttl_and_invalid_ttl(api_app, client, fake_gateway):
    _seed_emergency(fake_gateway)
    base = f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/emergency-summary"
    response = client.post(
        f"{base}?ttl_hours=2",
        headers=auth_header(OWNER_ID),
    )
    assert response.status_code == 201
    body = response.json()
    assert body["ttl_hours"] == 2
    expires_at = datetime.fromisoformat(body["expires_at"].replace("Z", "+00:00"))
    delta = expires_at - datetime.now(UTC)
    assert timedelta(hours=1) < delta <= timedelta(hours=3)

    invalid = client.post(f"{base}?ttl_hours=0", headers=auth_header(OWNER_ID))
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"


async def test_service_uses_default_ttl_and_clock(fake_gateway):
    _seed_emergency(fake_gateway)
    now = datetime(2026, 12, 21, 10, 0, tzinfo=UTC)
    settings = make_settings()
    service = EmergencySummaryService(fake_gateway, settings, clock=lambda: now)
    member = next(row for row in fake_gateway.tables["family_members"] if row["id"] == MEMBER_APPA)
    medications = [
        row for row in fake_gateway.tables["medications"] if row["member_id"] == MEMBER_APPA
    ]

    created = await service.create_link(
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        member=member,
        medications=medications,
        created_by=OWNER_ID,
    )

    assert created.expires_at == now + timedelta(hours=24)
    assert created.ttl_hours == 24
    assert created.url.startswith(settings.public_base_url)


def test_qr_and_html_render_helpers():
    data_url = generate_qr_data_url("https://example.test/emergency")
    assert data_url.startswith("data:image/png;base64,")
    assert base64.b64decode(data_url.split(",", 1)[1]).startswith(b"\x89PNG")

    summary = EmergencySummary(
        name="<script>alert(1)</script>",
        age=58,
        blood_group="B+",
        allergies=["penicillin"],
        conditions=["type_2_diabetes"],
        emergency_contact={"name": "Lakshmi", "phone": "+91-9000000002"},
    )
    html = render_emergency_summary_html(summary)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "Emergency Health Summary" in html
    assert "Lakshmi" in html


def test_emergency_summary_uses_updated_member_profile(client, fake_gateway):
    _seed_emergency(fake_gateway)
    updated = client.patch(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}",
        headers=auth_header(OWNER_ID),
        json={
            "blood_group": "O-",
            "conditions": ["asthma", "hypertension"],
            "allergies": ["sulfa_drugs"],
            "emergency_contact_name": "Ravi",
            "emergency_contact_phone": "9876543210",
        },
    )
    assert updated.status_code == 200, updated.text

    response = _create_link(client)
    assert response.status_code == 201, response.text
    summary = response.json()["summary"]
    assert summary["blood_group"] == "O-"
    assert summary["conditions"] == ["asthma", "hypertension"]
    assert summary["allergies"] == ["sulfa_drugs"]
    assert summary["emergency_contact"] == {"name": "Ravi", "phone": "9876543210"}
    assert [item["name"] for item in summary["active_medicines"]] == ["Metformin"]
