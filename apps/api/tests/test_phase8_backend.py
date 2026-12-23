"""Phase 8 tests: pilot onboarding, plans, payments, WhatsApp, reminders and feedback."""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
from datetime import UTC, datetime

import httpx
import pdfplumber
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.deps import get_admin_gateway, get_supabase
from app.main import create_app
from app.services.ocr import OCRResult
from app.services.reminder_delivery import ReminderDeliveryService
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


class StaticOCR:
    def __init__(self, *, text: str = "TSH 8.6 HIGH", confidence: float = 0.95):
        self.text = text
        self.confidence = confidence

    def extract(self, data: bytes, content_type: str, filename: str) -> OCRResult:
        return OCRResult(text=self.text, confidence=self.confidence, method="test_fake", pages=1)


class FakeWhatsAppClient:
    configured = True

    def __init__(self, media: bytes | None = None, mime: str = "image/jpeg") -> None:
        self.texts: list[tuple[str, str]] = []
        self.templates: list[dict] = []
        self.media = media
        self.mime = mime

    async def send_text(self, to: str, body: str) -> bool:
        self.texts.append((to, body))
        return True

    async def send_template(
        self,
        to: str,
        template_name: str,
        *,
        language: str = "en",
        body_parameters: list[str] | None = None,
    ) -> bool:
        self.templates.append(
            {
                "to": to,
                "name": template_name,
                "language": language,
                "params": body_parameters,
            }
        )
        return True

    async def download_media(self, media_id: str):
        if self.media is None:
            return None
        return self.media, self.mime


class FakeEmailSender:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    async def send(self, to: str, subject: str, body: str) -> bool:
        self.sent.append((to, subject, body))
        return True


def _image_bytes(fmt: str = "PNG", color: str = "white") -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (60, 40), color).save(buffer, format=fmt)
    return buffer.getvalue()


def _sign_razorpay(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _sign_whatsapp(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_invite_code_limits_and_expiry(client, fake_gateway):
    fake_gateway.add(
        "invite_codes",
        code="PILOT1",
        max_uses=1,
        uses=0,
        expires_at="2099-01-01T00:00:00+00:00",
        plan_code="free_pilot",
        is_active=True,
    )
    fake_gateway.add(
        "invite_codes",
        code="OLD1",
        max_uses=5,
        uses=0,
        expires_at="2020-01-01T00:00:00+00:00",
        plan_code="free_pilot",
        is_active=True,
    )

    fake_gateway.current_user_id = OWNER_ID
    first = client.post(
        "/api/v1/pilot/invite-codes/redeem",
        headers=auth_header(OWNER_ID),
        json={"code": "pilot1"},
    )
    assert first.status_code == 201, first.text
    assert first.json()["plan_code"] == "free_pilot"
    invite = next(row for row in fake_gateway.tables["invite_codes"] if row["code"] == "PILOT1")
    assert invite["uses"] == 1

    # Same account cannot redeem a second code.
    fake_gateway.add(
        "invite_codes",
        code="EXTRA1",
        max_uses=5,
        uses=0,
        expires_at="2099-01-01T00:00:00+00:00",
        plan_code="free_pilot",
        is_active=True,
    )
    again = client.post(
        "/api/v1/pilot/invite-codes/redeem",
        headers=auth_header(OWNER_ID),
        json={"code": "EXTRA1"},
    )
    assert again.status_code == 422
    assert again.json()["error"]["details"]["reason"] == "already_enrolled"

    # A different account cannot use a used-up code.
    fake_gateway.current_user_id = EDITOR_ID
    used_up = client.post(
        "/api/v1/pilot/invite-codes/redeem",
        headers=auth_header(EDITOR_ID),
        json={"code": "PILOT1"},
    )
    assert used_up.status_code == 422
    assert used_up.json()["error"]["details"]["reason"] == "invite_used"
    assert invite["uses"] == 1

    # Expired and unknown codes are rejected.
    fake_gateway.current_user_id = VIEWER_ID
    expired = client.post(
        "/api/v1/pilot/invite-codes/redeem",
        headers=auth_header(VIEWER_ID),
        json={"code": "OLD1"},
    )
    assert expired.status_code == 422
    assert expired.json()["error"]["details"]["reason"] == "invite_expired"
    unknown = client.post(
        "/api/v1/pilot/invite-codes/redeem",
        headers=auth_header(VIEWER_ID),
        json={"code": "NOPE"},
    )
    assert unknown.status_code == 422
    assert unknown.json()["error"]["details"]["reason"] == "invite_invalid"

    unauthenticated = client.post("/api/v1/pilot/invite-codes/redeem", json={"code": "OLD1"})
    assert unauthenticated.status_code == 401


def test_plan_limits_are_enforced_for_members_and_uploads(client, fake_gateway):
    fake_gateway.add(
        "pilot_profiles",
        user_id=OWNER_ID,
        email="owner@test.local",
        plan_code="free_pilot",
        plan_status="free_pilot",
        onboarding_step=0,
        onboarding_complete=False,
    )
    # The free pilot plan allows 5 members. The fixture family has 2.
    for index in range(3):
        fake_gateway.add(
            "family_members",
            id=f"a0000000-0000-4000-8000-00000000020{index}",
            family_id=FAMILY_ID,
            display_name=f"Extra {index}",
            relation="other",
        )
    blocked_member = client.post(
        f"/api/v1/families/{FAMILY_ID}/members",
        headers=auth_header(OWNER_ID),
        json={"display_name": "One more", "relation": "other"},
    )
    assert blocked_member.status_code == 403, blocked_member.text
    assert blocked_member.json()["error"]["code"] == "PLAN_LIMIT_REACHED"
    assert blocked_member.json()["error"]["details"]["limit"] == "members"

    # The free pilot plan allows 20 uploads per month for this user.
    for index in range(20):
        fake_gateway.add(
            "documents",
            id=f"d2000000-0000-4000-8000-0000000000{index:02d}",
            family_id=FAMILY_ID,
            member_id=MEMBER_APPA,
            uploaded_by=OWNER_ID,
            status="uploaded",
        )
    blocked_upload = client.post(
        "/api/v1/documents/upload",
        headers=auth_header(OWNER_ID),
        data={
            "family_id": FAMILY_ID,
            "member_id": MEMBER_APPA,
            "doc_type": "lab_report",
            "title": "Over limit",
        },
        files={"file": ("report.pdf", b"%PDF-1.4\n% plan limit\n", "application/pdf")},
    )
    assert blocked_upload.status_code == 403, blocked_upload.text
    assert blocked_upload.json()["error"]["code"] == "PLAN_LIMIT_REACHED"
    assert blocked_upload.json()["error"]["details"]["limit"] == "uploads_per_month"

    profile = client.get("/api/v1/me/profile", headers=auth_header(OWNER_ID))
    assert profile.status_code == 200, profile.text
    usage = profile.json()["usage"]
    assert usage["max_members"] == 5
    assert usage["max_uploads_per_month"] == 20
    assert usage["uploads_this_month"] == 20


def test_pending_payment_keeps_free_pilot_limits(client, fake_gateway):
    fake_gateway.add(
        "pilot_profiles",
        user_id=OWNER_ID,
        email="owner@test.local",
        plan_code="family_monthly",
        plan_status="pending_payment",
    )
    for index in range(3):
        fake_gateway.add(
            "family_members",
            id=f"a0000000-0000-4000-8000-00000000030{index}",
            family_id=FAMILY_ID,
            display_name=f"Pending extra {index}",
            relation="other",
        )
    blocked = client.post(
        f"/api/v1/families/{FAMILY_ID}/members",
        headers=auth_header(OWNER_ID),
        json={"display_name": "One more", "relation": "other"},
    )
    assert blocked.status_code == 403, blocked.text
    assert blocked.json()["error"]["code"] == "PLAN_LIMIT_REACHED"

    profile = client.get("/api/v1/me/profile", headers=auth_header(OWNER_ID))
    assert profile.status_code == 200
    assert profile.json()["plan_status"] == "pending_payment"
    assert profile.json()["usage"]["max_members"] == 5


def test_profile_read_does_not_create_row_before_invite(client, fake_gateway):
    profile = client.get("/api/v1/me/profile", headers=auth_header(EDITOR_ID))
    assert profile.status_code == 200, profile.text
    assert profile.json()["plan_code"] == "free_pilot"
    assert not any(row.get("user_id") == EDITOR_ID for row in fake_gateway.tables["pilot_profiles"])


def test_profile_onboarding_billing_and_plans(client):
    plans = client.get("/api/v1/plans", headers=auth_header(OWNER_ID))
    assert plans.status_code == 200
    assert {plan["code"] for plan in plans.json()} >= {
        "free_pilot",
        "family_monthly",
        "family_yearly",
    }

    updated = client.patch(
        "/api/v1/me/profile",
        headers=auth_header(OWNER_ID),
        json={
            "onboarding_step": 2,
            "email_opt_in": False,
            "quiet_hours_start": "22:00",
            "quiet_hours_end": "07:00",
        },
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["onboarding_step"] == 2
    assert body["email_opt_in"] is False
    assert body["quiet_hours_start"] == "22:00"
    assert body["plan"]["code"] == "free_pilot"
    assert body["usage"]["members"] == 2
    assert body["support_email"]

    bad_time = client.patch(
        "/api/v1/me/profile",
        headers=auth_header(OWNER_ID),
        json={"quiet_hours_start": "25:99"},
    )
    assert bad_time.status_code == 422

    billing = client.patch(
        "/api/v1/me/billing",
        headers=auth_header(OWNER_ID),
        json={
            "gstin": "33abcde1234f1z5",
            "legal_name": "Krishnamurthy Family",
            "billing_state": "Tamil Nadu",
            "billing_postal_code": "625001",
        },
    )
    assert billing.status_code == 200, billing.text
    assert billing.json()["gstin"] == "33ABCDE1234F1Z5"
    assert billing.json()["legal_name"] == "Krishnamurthy Family"

    bad_gstin = client.patch(
        "/api/v1/me/billing",
        headers=auth_header(OWNER_ID),
        json={"gstin": "NOT-A-GSTIN"},
    )
    assert bad_gstin.status_code == 422

    card_data = client.patch(
        "/api/v1/me/billing",
        headers=auth_header(OWNER_ID),
        json={"legal_name": "No card", "card_number": "4111111111111111"},
    )
    assert card_data.status_code == 422


def test_razorpay_subscription_test_mode_webhook_and_signature(fake_gateway):
    settings = make_settings(
        razorpay_key_id="rzp_test_key",
        razorpay_key_secret="rzp_test_secret",
        razorpay_webhook_secret="whsec_test",
        razorpay_test_mode=True,
        razorpay_monthly_plan_id="plan_test_monthly",
    )
    application = create_app(settings)
    application.dependency_overrides[get_supabase] = lambda: fake_gateway
    application.dependency_overrides[get_admin_gateway] = lambda: fake_gateway
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={"id": "sub_test_123", "status": "created", "short_url": "https://rzp.io/i/test"},
        )

    application.state.razorpay_transport = httpx.MockTransport(handler)

    with TestClient(application, raise_server_exceptions=False) as local:
        created = local.post(
            "/api/v1/me/subscription",
            headers=auth_header(OWNER_ID),
            json={"plan_code": "family_monthly"},
        )
        assert created.status_code == 200, created.text
        body = created.json()
        assert body["subscription_id"] == "sub_test_123"
        assert body["test_mode"] is True
        assert body["key_id"] == "rzp_test_key"
        assert body["short_url"] == "https://rzp.io/i/test"
        expected_auth = "Basic " + base64.b64encode(b"rzp_test_key:rzp_test_secret").decode()
        assert captured["auth"] == expected_auth
        assert captured["body"]["plan_id"] == "plan_test_monthly"
        assert captured["body"]["total_count"] == 12
        profile = next(
            row for row in fake_gateway.tables["pilot_profiles"] if row["user_id"] == OWNER_ID
        )
        assert profile["plan_code"] == "family_monthly"
        assert profile["plan_status"] == "pending_payment"
        assert profile["razorpay_subscription_id"] == "sub_test_123"

        webhook_payload = json.dumps(
            {
                "event": "subscription.activated",
                "payload": {
                    "subscription": {
                        "entity": {
                            "id": "sub_test_123",
                            "notes": {"plan_code": "family_monthly"},
                        }
                    }
                },
            }
        ).encode()
        bad = local.post(
            "/api/v1/webhooks/razorpay",
            content=webhook_payload,
            headers={"X-Razorpay-Signature": "bad-signature", "Content-Type": "application/json"},
        )
        assert bad.status_code == 401
        assert bad.json()["error"]["code"] == "INVALID_SIGNATURE"
        assert profile["plan_status"] == "pending_payment"

        good = local.post(
            "/api/v1/webhooks/razorpay",
            content=webhook_payload,
            headers={
                "X-Razorpay-Signature": _sign_razorpay(webhook_payload, "whsec_test"),
                "Content-Type": "application/json",
            },
        )
        assert good.status_code == 200, good.text
        assert good.json()["processed"] is True
        assert profile["plan_status"] == "active"


def test_razorpay_live_mode_is_blocked(fake_gateway):
    settings = make_settings(
        razorpay_key_id="rzp_live_key",
        razorpay_key_secret="rzp_live_secret",
        razorpay_webhook_secret="whsec_test",
        razorpay_test_mode=False,
        razorpay_monthly_plan_id="plan_live",
    )
    application = create_app(settings)
    application.dependency_overrides[get_supabase] = lambda: fake_gateway
    application.dependency_overrides[get_admin_gateway] = lambda: fake_gateway
    with TestClient(application, raise_server_exceptions=False) as local:
        response = local.post(
            "/api/v1/me/subscription",
            headers=auth_header(OWNER_ID),
            json={"plan_code": "family_monthly"},
        )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "PAYMENTS_NOT_CONFIGURED"


def test_whatsapp_otp_link_flow(fake_gateway, monkeypatch):
    monkeypatch.setattr("app.routers.pilot.generate_otp", lambda: "123456")
    settings = make_settings(
        whatsapp_upload_enabled=True,
        whatsapp_app_secret="app-secret",
        whatsapp_access_token="wa-token",
        whatsapp_phone_number_id="123456",
    )
    application = create_app(settings)
    application.dependency_overrides[get_supabase] = lambda: fake_gateway
    application.dependency_overrides[get_admin_gateway] = lambda: fake_gateway
    fake_client = FakeWhatsAppClient()
    application.state.whatsapp_client = fake_client
    with TestClient(application, raise_server_exceptions=False) as local:
        otp_response = local.post(
            "/api/v1/me/whatsapp/otp",
            headers=auth_header(OWNER_ID),
            json={
                "phone": "+91 90000 00002",
                "family_id": FAMILY_ID,
                "member_id": MEMBER_APPA,
            },
        )
        assert otp_response.status_code == 200, otp_response.text
        assert otp_response.json()["sent"] is True
        assert "123456" in fake_client.texts[-1][1]
        link = fake_gateway.tables["whatsapp_links"][0]
        assert link["phone"] == "+919000000002"
        assert link["verified_at"] is None

        wrong = local.post(
            "/api/v1/me/whatsapp/verify",
            headers=auth_header(OWNER_ID),
            json={"phone": "+919000000002", "otp": "000000"},
        )
        assert wrong.status_code == 422
        assert fake_gateway.tables["whatsapp_links"][0]["otp_attempts"] == 1

        verified = local.post(
            "/api/v1/me/whatsapp/verify",
            headers=auth_header(OWNER_ID),
            json={"phone": "+919000000002", "otp": "123456"},
        )
        assert verified.status_code == 200, verified.text
        assert verified.json()["verified"] is True
        assert fake_gateway.tables["whatsapp_links"][0]["verified_at"]

        listed = local.get("/api/v1/me/whatsapp", headers=auth_header(OWNER_ID))
        assert listed.status_code == 200
        assert len(listed.json()) == 1
        assert "otp_hash" not in listed.text

        link_id = verified.json()["id"]
        removed = local.delete(f"/api/v1/me/whatsapp/{link_id}", headers=auth_header(OWNER_ID))
        assert removed.status_code == 204


def test_whatsapp_webhook_signature_upload_and_short_link(fake_gateway):
    settings = make_settings(
        whatsapp_upload_enabled=True,
        whatsapp_app_secret="app-secret",
        whatsapp_access_token="wa-token",
        whatsapp_phone_number_id="123456",
        public_base_url="http://testserver",
        web_app_base_url="https://app.example",
    )
    application = create_app(settings)
    application.dependency_overrides[get_supabase] = lambda: fake_gateway
    application.dependency_overrides[get_admin_gateway] = lambda: fake_gateway
    fake_client = FakeWhatsAppClient(media=_image_bytes("JPEG", "white"), mime="image/jpeg")
    application.state.whatsapp_client = fake_client
    application.state.ocr_service = StaticOCR()
    fake_gateway.add(
        "whatsapp_links",
        user_id=OWNER_ID,
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        phone="+919000000001",
        verified_at="2026-12-22T09:00:00+00:00",
        is_active=True,
    )
    payload = json.dumps(
        {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {
                                        "from": "919000000001",
                                        "type": "image",
                                        "image": {"id": "media-1", "mime_type": "image/jpeg"},
                                    }
                                ]
                            }
                        }
                    ]
                }
            ]
        }
    ).encode()

    with TestClient(application, raise_server_exceptions=False) as local:
        bad = local.post(
            "/api/v1/webhooks/whatsapp",
            content=payload,
            headers={"X-Hub-Signature-256": "sha256=bad", "Content-Type": "application/json"},
        )
        assert bad.status_code == 401
        assert bad.json()["error"]["code"] == "INVALID_SIGNATURE"

        accepted = local.post(
            "/api/v1/webhooks/whatsapp",
            content=payload,
            headers={
                "X-Hub-Signature-256": _sign_whatsapp(payload, "app-secret"),
                "Content-Type": "application/json",
            },
        )
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["processed"] == 1
        document = fake_gateway.tables["documents"][0]
        assert document["member_id"] == MEMBER_APPA
        assert document["family_id"] == FAMILY_ID
        assert document["mime_type"] == "image/jpeg"
        assert document["source_file_path"].startswith("documents/")
        assert document["status"] == "uploaded"
        assert document["ocr_text"] == "TSH 8.6 HIGH"
        assert fake_client.texts
        assert "/api/v1/public/s/" in fake_client.texts[-1][1]

        short_link = fake_gateway.tables["short_links"][0]
        redirect = local.get(f"/api/v1/public/s/{short_link['code']}", follow_redirects=False)
        assert redirect.status_code == 302
        assert redirect.headers["location"] == (
            f"https://app.example/documents/{document['id']}/review"
        )
        assert "noindex" in redirect.headers["X-Robots-Tag"]


def test_whatsapp_webhook_is_off_by_default(client):
    response = client.post("/api/v1/webhooks/whatsapp", json={"entry": []})
    assert response.status_code == 404


def test_feedback_stores_only_correction_without_personal_data(client, fake_gateway):
    response = client.post(
        "/api/v1/feedback/correctness",
        headers=auth_header(OWNER_ID),
        json={
            "target_type": "lab_value",
            "field": "value",
            "is_correct": False,
            "corrected_value": "HbA1c 6.9 percent",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"recorded": True}
    row = fake_gateway.tables["feedback_events"][0]
    assert row["target_type"] == "lab_value"
    assert row["field"] == "value"
    assert row["is_correct"] is False
    assert row["corrected_value"] == "HbA1c 6.9 percent"
    for forbidden_key in (
        "user_id",
        "family_id",
        "member_id",
        "document_id",
        "target_id",
        "email",
        "phone",
        "patient_name",
    ):
        assert forbidden_key not in row
    assert OWNER_ID not in json.dumps(row)
    assert FAMILY_ID not in json.dumps(row)

    missing_correction = client.post(
        "/api/v1/feedback/correctness",
        headers=auth_header(OWNER_ID),
        json={"target_type": "lab_flag", "field": "flag", "is_correct": False},
    )
    assert missing_correction.status_code == 422
    unauth = client.post(
        "/api/v1/feedback/correctness",
        json={"target_type": "lab_flag", "field": "flag", "is_correct": True},
    )
    assert unauth.status_code == 401


def test_admin_metrics_is_admin_only_and_exposes_no_health_content(fake_gateway):
    settings = make_settings(admin_emails="admin@test.local")
    application = create_app(settings)
    application.dependency_overrides[get_supabase] = lambda: fake_gateway
    application.dependency_overrides[get_admin_gateway] = lambda: fake_gateway
    fake_gateway.add(
        "documents",
        id="doc-metric-1",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        title="SENSITIVE Krishnamurthy report",
        status="needs_confirmation",
        ocr_text="SENSITIVE HbA1c 7.8",
    )
    fake_gateway.add(
        "documents",
        id="doc-metric-2",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        title="Second report",
        status="uploaded",
    )
    fake_gateway.add(
        "feedback_events",
        target_type="lab_value",
        field="value",
        is_correct=False,
        corrected_value="SENSITIVE correction",
    )
    fake_gateway.add("feedback_events", target_type="lab_value", field="value", is_correct=True)
    fake_gateway.add("feedback_events", target_type="lab_flag", field="flag", is_correct=True)

    with TestClient(application, raise_server_exceptions=False) as local:
        non_admin = local.get("/api/v1/admin/metrics", headers=auth_header(OWNER_ID))
        assert non_admin.status_code == 403
        assert non_admin.json()["error"]["code"] == "FORBIDDEN"

        # Trigger one error so errors per endpoint is non-empty.
        missing = local.get(f"/api/v1/families/{FAMILY_ID}", headers=auth_header(OUTSIDER_ID))
        assert missing.status_code == 404

        admin = local.get(
            "/api/v1/admin/metrics",
            headers=auth_header(OWNER_ID, email="admin@test.local"),
        )
    assert admin.status_code == 200, admin.text
    body = admin.json()
    assert body["extraction_correction_rate"] == 0.5
    assert body["flag_helpfulness"] == 1.0
    assert body["needs_confirmation_rate"] == 0.5
    assert body["errors_per_endpoint"]
    assert any(
        item["endpoint"].startswith("/api/v1/families") and item["status_code"] == 404
        for item in body["errors_per_endpoint"]
    )
    raw = admin.text
    for secret in (
        "SENSITIVE",
        "Krishnamurthy",
        "HbA1c",
        FAMILY_ID,
        "corrected_value",
        "owner@",
    ):
        assert secret not in raw


@pytest.mark.anyio
async def test_reminder_delivery_respects_opt_out_and_quiet_hours(fake_gateway):
    fake_gateway.add(
        "pilot_profiles",
        user_id=OWNER_ID,
        email="owner@test.local",
        plan_code="free_pilot",
        plan_status="free_pilot",
        email_opt_in=True,
        whatsapp_opt_in=True,
        quiet_hours_start="21:00",
        quiet_hours_end="08:00",
    )
    fake_gateway.add(
        "whatsapp_links",
        user_id=OWNER_ID,
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        phone="+919000000003",
        verified_at="2026-12-22T09:00:00+00:00",
        is_active=True,
    )
    fake_gateway.add(
        "reminders",
        id="rem-opt-out",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        title="Opted out reminder",
        is_active=True,
        opted_out=True,
        schedule_description="Every day at 9:00 AM",
    )
    fake_gateway.add(
        "reminders",
        id="rem-normal",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        title="Metformin 500 mg",
        is_active=True,
        opted_out=False,
        schedule_description="Every day at 9:00 AM",
    )
    settings = make_settings(whatsapp_reminders_enabled=True)
    email = FakeEmailSender()
    whatsapp = FakeWhatsAppClient()
    service = ReminderDeliveryService(
        fake_gateway,
        settings,
        email_sender=email,
        whatsapp_sender=whatsapp,
    )

    noon = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    summary = await service.deliver_due(now=noon)
    assert summary["due"] == 2
    assert summary["skipped_opted_out"] == 1
    assert summary["channels"] == {"email": 1, "whatsapp": 1}
    assert len(email.sent) == 1
    assert email.sent[0][0] == "owner@test.local"
    assert len(whatsapp.templates) == 1
    assert whatsapp.templates[0]["to"] == "+919000000003"
    assert whatsapp.templates[0]["name"] == "medicine_reminder"
    assert fake_gateway.tables["reminder_deliveries"][0]["status"] == "sent"
    opted_out = next(row for row in fake_gateway.tables["reminders"] if row["id"] == "rem-opt-out")
    assert not opted_out.get("last_delivered_at")

    # A new reminder due during quiet hours is not delivered.
    fake_gateway.add(
        "reminders",
        id="rem-night",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        title="Night medicine",
        is_active=True,
        opted_out=False,
        schedule_description="Every day at 9:00 PM",
    )
    night = datetime(2026, 12, 22, 23, 0, tzinfo=UTC)
    night_summary = await service.deliver_due(now=night)
    assert night_summary["skipped_quiet_hours"] == 1
    assert len(email.sent) == 1
    assert len(whatsapp.templates) == 1


def test_reminder_opt_out_endpoint_and_reminder_settings(client, fake_gateway):
    reminder_id = "b0000000-0000-4000-8000-000000000001"
    fake_gateway.add(
        "reminders",
        id=reminder_id,
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        title="Patch reminder",
        schedule_cron="0 9 * * *",
        is_active=True,
        opted_out=False,
    )
    path = f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/reminders/{reminder_id}"
    viewer = client.patch(path, headers=auth_header(VIEWER_ID), json={"opted_out": True})
    assert viewer.status_code == 403
    updated = client.patch(path, headers=auth_header(EDITOR_ID), json={"opted_out": True})
    assert updated.status_code == 200, updated.text
    assert updated.json()["opted_out"] is True

    settings = client.patch(
        "/api/v1/me/reminder-settings",
        headers=auth_header(OWNER_ID),
        json={"quiet_hours_start": "20:00", "whatsapp_opt_in": True},
    )
    assert settings.status_code == 200, settings.text
    assert settings.json()["quiet_hours_start"] == "20:00"
    assert settings.json()["whatsapp_opt_in"] is True


def test_multipage_upload_combines_images_into_one_pdf(api_app, client, fake_gateway):
    api_app.state.ocr_service = StaticOCR(text="Combined report", confidence=0.95)
    files = [
        ("files", ("page1.png", _image_bytes("PNG", "white"), "image/png")),
        ("files", ("page2.png", _image_bytes("PNG", "red"), "image/png")),
    ]
    response = client.post(
        "/api/v1/documents/upload-multipage",
        headers=auth_header(OWNER_ID),
        data={
            "family_id": FAMILY_ID,
            "member_id": MEMBER_APPA,
            "doc_type": "lab_report",
            "title": "Two page report",
        },
        files=files,
    )
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["mime_type"] == "application/pdf"
    assert body["file_name"] == "page1.pdf"
    assert body["title"] == "Two page report"
    relative = body["source_file_path"].removeprefix("documents/")
    stored, content_type = fake_gateway.storage[("documents", relative)]
    assert content_type == "application/pdf"
    assert stored.startswith(b"%PDF-")
    with pdfplumber.open(io.BytesIO(stored)) as pdf:
        assert len(pdf.pages) == 2
    row = next(row for row in fake_gateway.tables["documents"] if row["id"] == body["id"])
    assert row["status"] == "uploaded"
    assert row["ocr_text"] == "Combined report"


def test_multipage_upload_rejects_pdf_and_requires_member(client):
    response = client.post(
        "/api/v1/documents/upload-multipage",
        headers=auth_header(OWNER_ID),
        data={"family_id": FAMILY_ID, "member_id": MEMBER_AMMA, "doc_type": "lab_report"},
        files=[
            ("files", ("report.pdf", b"%PDF-1.4\n% pdf", "application/pdf")),
        ],
    )
    assert response.status_code == 415
    no_member = client.post(
        "/api/v1/documents/upload-multipage",
        headers=auth_header(OWNER_ID),
        data={
            "family_id": FAMILY_ID,
            "member_id": "a0000000-0000-4000-8000-000000000099",
            "doc_type": "lab_report",
        },
        files=[("files", ("page.png", _image_bytes(), "image/png"))],
    )
    assert no_member.status_code == 404


def test_support_public_info(client):
    response = client.get("/api/v1/public/support")
    assert response.status_code == 200
    body = response.json()
    assert body["critical_value_message"] == "Please contact a doctor or emergency services."
    assert body["support_email"]
    assert "not a diagnosis" in body["disclaimer"]
