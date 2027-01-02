"""Sign-up OTP tests: email + mobile verification, limits and providers."""

from __future__ import annotations

import base64
import json
from urllib.parse import parse_qs

import httpx
import pytest

from app.errors import ValidationAppError
from app.services.provisioning import display_name_from_email
from app.services.signup_otp import BrevoEmailSender, TwilioVerifyClient
from app.supabase import create_auth_user
from tests.conftest import make_settings


class FakeSignupEmailSender:
    def __init__(self, *, configured: bool = True, ok: bool = True) -> None:
        self.configured = configured
        self.ok = ok
        self.sent: list[tuple[str, str, int]] = []

    async def send_code(self, to: str, code: str, ttl_minutes: int) -> bool:
        self.sent.append((to, code, ttl_minutes))
        return self.ok


class FakeSignupPhoneVerifier:
    def __init__(self, *, configured: bool = True, valid_code: str = "654321") -> None:
        self.configured = configured
        self.valid_code = valid_code
        self.started: list[str] = []
        self.checked: list[tuple[str, str]] = []

    async def start(self, phone: str) -> bool:
        self.started.append(phone)
        return True

    async def check(self, phone: str, code: str) -> bool:
        self.checked.append((phone, code))
        return code == self.valid_code


def _wire_signup(
    api_app,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[FakeSignupEmailSender, FakeSignupPhoneVerifier]:
    monkeypatch.setattr("app.routers.signup.generate_otp", lambda: "123456")
    email = FakeSignupEmailSender()
    phone = FakeSignupPhoneVerifier()
    api_app.state.signup_email_sender = email
    api_app.state.signup_phone_verifier = phone
    return email, phone


def test_signup_otp_full_flow(client, api_app, fake_gateway, monkeypatch):
    api_app.state.settings.sms_otp_required = True
    email, phone = _wire_signup(api_app, monkeypatch)
    started = client.post(
        "/api/v1/signup/otp/request",
        json={"email": "New.User@Example.com", "phone": "98765 43210"},
    )
    assert started.status_code == 201, started.text
    body = started.json()
    assert body["sent"] is True
    assert body["sms_required"] is True
    assert body["signup_id"]
    assert body["email"] == "new.user@example.com"
    assert body["phone"] == "+919876543210"
    assert body["resend_after_seconds"] == 60
    assert email.sent == [("new.user@example.com", "123456", 10)]
    assert phone.started == ["+919876543210"]
    row = fake_gateway.tables["signup_verifications"][0]
    assert row["email"] == "new.user@example.com"
    assert row["phone"] == "+919876543210"
    assert row["email_otp_hash"] != "123456"

    # Email code is hashed and wrong values increase attempts.
    wrong_email = client.post(
        "/api/v1/signup/otp/verify",
        json={
            "signup_id": body["signup_id"],
            "email_code": "000000",
            "phone_code": "654321",
            "password": "StrongPass#2026",
        },
    )
    assert wrong_email.status_code == 422
    assert wrong_email.json()["error"]["details"]["reason"] == "email_code_invalid"
    assert fake_gateway.tables["signup_verifications"][0]["email_otp_attempts"] == 1
    assert fake_gateway.created_auth_users == []

    # Correct email code but wrong mobile code still blocks account creation.
    wrong_phone = client.post(
        "/api/v1/signup/otp/verify",
        json={
            "signup_id": body["signup_id"],
            "email_code": "123456",
            "phone_code": "000000",
            "password": "StrongPass#2026",
        },
    )
    assert wrong_phone.status_code == 422
    assert wrong_phone.json()["error"]["details"]["reason"] == "phone_code_invalid"
    assert fake_gateway.tables["signup_verifications"][0]["phone_otp_attempts"] == 1
    assert fake_gateway.created_auth_users == []

    verified = client.post(
        "/api/v1/signup/otp/verify",
        json={
            "signup_id": body["signup_id"],
            "email_code": "123456",
            "phone_code": "654321",
            "password": "StrongPass#2026",
        },
    )
    assert verified.status_code == 201, verified.text
    assert verified.json() == {
        "created": True,
        "email": "new.user@example.com",
        "phone": "+919876543210",
        "needs_sign_in": True,
    }
    assert fake_gateway.created_auth_users == [
        {
            "id": fake_gateway.created_auth_users[0]["id"],
            "email": "new.user@example.com",
            "phone": "+919876543210",
        }
    ]
    assert fake_gateway.tables["signup_verifications"][0]["consumed_at"]
    assert fake_gateway.tables["signup_verifications"][0]["email_otp_hash"] is None

    # A new account gets a default family and a self member right away.
    user_id = fake_gateway.created_auth_users[0]["id"]
    new_families = [
        row for row in fake_gateway.tables["families"] if row.get("created_by") == user_id
    ]
    assert len(new_families) == 1
    assert new_families[0]["name"] == "My Health"
    memberships = [row for row in fake_gateway.tables["family_users"] if row["user_id"] == user_id]
    assert len(memberships) == 1
    assert memberships[0]["family_id"] == new_families[0]["id"]
    assert memberships[0]["role"] == "owner"
    members = [
        row for row in fake_gateway.tables["family_members"] if row.get("user_id") == user_id
    ]
    assert len(members) == 1
    assert members[0]["family_id"] == new_families[0]["id"]
    assert members[0]["display_name"] == "new.user"
    assert members[0]["relation"] == "self"

    # The same sign-up attempt cannot be used again.
    reused = client.post(
        "/api/v1/signup/otp/verify",
        json={
            "signup_id": body["signup_id"],
            "email_code": "123456",
            "phone_code": "654321",
            "password": "StrongPass#2026",
        },
    )
    assert reused.status_code == 422
    assert reused.json()["error"]["details"]["reason"] == "signup_consumed"


def test_signup_without_sms_uses_email_code_only(client, api_app, fake_gateway, monkeypatch):
    email, phone = _wire_signup(api_app, monkeypatch)
    phone.configured = False
    assert api_app.state.settings.sms_otp_required is False
    started = client.post(
        "/api/v1/signup/otp/request",
        json={"email": "user@example.com", "phone": "+919876543210"},
    )
    assert started.status_code == 201, started.text
    body = started.json()
    assert body["sms_required"] is False
    assert phone.started == []
    assert email.sent == [("user@example.com", "123456", 10)]

    verified = client.post(
        "/api/v1/signup/otp/verify",
        json={
            "signup_id": body["signup_id"],
            "email_code": "123456",
            "password": "StrongPass#2026",
        },
    )
    assert verified.status_code == 201, verified.text
    assert verified.json()["created"] is True
    assert phone.checked == []
    row = fake_gateway.tables["signup_verifications"][0]
    assert row["consumed_at"]
    assert row.get("phone_verified_at") is None
    assert fake_gateway.created_auth_users[0]["phone"] == "+919876543210"
    user_id = fake_gateway.created_auth_users[0]["id"]
    assert any(
        item.get("created_by") == user_id and item.get("name") == "My Health"
        for item in fake_gateway.tables["families"]
    )
    assert any(
        item.get("user_id") == user_id and item.get("display_name") == "user"
        for item in fake_gateway.tables["family_members"]
    )


def test_sms_otp_required_flag_controls_configuration():
    base = {
        "brevo_api_key": "brevo-key",
        "brevo_sender_email": "no-reply@example.com",
        "supabase_service_role_key": "service-role-key",
    }
    assert make_settings(**base).sms_otp_required is False
    assert make_settings(**base).signup_otp_configured is True
    assert make_settings(**base, sms_otp_required=True).signup_otp_configured is False
    assert make_settings(**base, sms_otp_required=False).signup_otp_configured is True
    assert (
        make_settings(
            **base,
            sms_otp_required=True,
            twilio_account_sid="ACtest",
            twilio_auth_token="token",
            twilio_verify_service_sid="VAtest",
        ).signup_otp_configured
        is True
    )


def test_display_name_from_email_falls_back_to_me():
    assert display_name_from_email("priya.sharma@example.com") == "priya.sharma"
    assert display_name_from_email("@example.com") == "Me"
    assert display_name_from_email(None) == "Me"


def test_health_reports_sms_otp_off_by_default(client):
    body = client.get("/api/health").json()
    assert body["sms_otp_required"] is False


def test_signup_otp_is_not_configured_without_providers(client, api_app):
    api_app.state.signup_email_sender = FakeSignupEmailSender(configured=False)
    api_app.state.signup_phone_verifier = FakeSignupPhoneVerifier()
    response = client.post(
        "/api/v1/signup/otp/request",
        json={"email": "user@example.com", "phone": "+919876543210"},
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "OTP_NOT_CONFIGURED"


def test_signup_otp_cooldown_and_resend_invalidates_old_row(
    client, api_app, fake_gateway, monkeypatch
):
    _wire_signup(api_app, monkeypatch)
    payload = {"email": "user@example.com", "phone": "+919876543210"}
    first = client.post("/api/v1/signup/otp/request", json=payload)
    assert first.status_code == 201, first.text
    too_soon = client.post("/api/v1/signup/otp/request", json=payload)
    assert too_soon.status_code == 422
    assert too_soon.json()["error"]["details"]["reason"] == "cooldown"

    fake_gateway.tables["signup_verifications"][0]["created_at"] = "2020-01-01T00:00:00+00:00"
    again = client.post("/api/v1/signup/otp/request", json=payload)
    assert again.status_code == 201, again.text
    assert again.json()["signup_id"] != first.json()["signup_id"]
    assert fake_gateway.tables["signup_verifications"][0]["consumed_at"]
    assert fake_gateway.tables["signup_verifications"][1].get("consumed_at") is None


def test_signup_otp_expiry_and_password_validation(client, api_app, fake_gateway, monkeypatch):
    _wire_signup(api_app, monkeypatch)
    started = client.post(
        "/api/v1/signup/otp/request",
        json={"email": "user@example.com", "phone": "+919876543210"},
    )
    assert started.status_code == 201, started.text
    fake_gateway.tables["signup_verifications"][0][
        "email_otp_expires_at"
    ] = "2020-01-01T00:00:00+00:00"
    expired = client.post(
        "/api/v1/signup/otp/verify",
        json={
            "signup_id": started.json()["signup_id"],
            "email_code": "123456",
            "phone_code": "654321",
            "password": "StrongPass#2026",
        },
    )
    assert expired.status_code == 422
    assert expired.json()["error"]["details"]["reason"] == "code_expired"

    weak = client.post(
        "/api/v1/signup/otp/request",
        json={"email": "short@example.com", "phone": "+919876543211"},
    )
    assert weak.status_code == 201, weak.text
    fake_gateway.tables["signup_verifications"][1][
        "email_otp_expires_at"
    ] = "2099-01-01T00:00:00+00:00"
    short_password = client.post(
        "/api/v1/signup/otp/verify",
        json={
            "signup_id": weak.json()["signup_id"],
            "email_code": "123456",
            "phone_code": "654321",
            "password": "short",
        },
    )
    assert short_password.status_code == 422


def test_signup_otp_provider_failure_removes_pending_row(
    client, api_app, fake_gateway, monkeypatch
):
    email, phone = _wire_signup(api_app, monkeypatch)
    email.ok = False
    failed = client.post(
        "/api/v1/signup/otp/request",
        json={"email": "user@example.com", "phone": "+919876543210"},
    )
    assert failed.status_code == 502
    assert failed.json()["error"]["code"] == "OTP_PROVIDER_ERROR"
    assert fake_gateway.tables["signup_verifications"] == []
    assert phone.started == []


@pytest.mark.anyio
async def test_brevo_sender_uses_transactional_endpoint():
    settings = make_settings(
        brevo_api_key="brevo-test-key",
        brevo_sender_email="no-reply@example.com",
        brevo_sender_name="Arogya Brain",
    )
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["api_key"] = request.headers.get("api-key")
        captured["payload"] = json.loads(request.content)
        return httpx.Response(201, json={"messageId": "m1"})

    sender = BrevoEmailSender(settings, transport=httpx.MockTransport(handler))
    assert sender.configured is True
    assert await sender.send_code("user@example.com", "123456", 10) is True
    assert captured["url"] == "https://api.brevo.com/v3/smtp/email"
    assert captured["api_key"] == "brevo-test-key"
    assert captured["payload"]["to"] == [{"email": "user@example.com"}]
    assert captured["payload"]["sender"]["email"] == "no-reply@example.com"
    assert "123456" in captured["payload"]["textContent"]


@pytest.mark.anyio
async def test_twilio_verify_start_and_check():
    settings = make_settings(
        twilio_account_sid="ACtest",
        twilio_auth_token="twilio-test-token",
        twilio_verify_service_sid="VAtest",
    )
    calls: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = parse_qs(request.content.decode())
        calls.append(
            {
                "url": str(request.url),
                "auth": request.headers.get("authorization"),
                "body": body,
            }
        )
        if request.url.path.endswith("/VerificationCheck"):
            code = body.get("Code", [""])[0]
            return httpx.Response(
                200,
                json={"status": "approved" if code == "654321" else "pending"},
            )
        return httpx.Response(201, json={"status": "pending"})

    verifier = TwilioVerifyClient(settings, transport=httpx.MockTransport(handler))
    assert verifier.configured is True
    assert await verifier.start("+919876543210") is True
    assert await verifier.check("+919876543210", "654321") is True
    assert await verifier.check("+919876543210", "000000") is False
    assert calls[0]["url"].endswith("/Services/VAtest/Verifications")
    assert calls[0]["body"] == {"To": ["+919876543210"], "Channel": ["sms"]}
    expected_auth = "Basic " + base64.b64encode(b"ACtest:twilio-test-token").decode()
    assert calls[0]["auth"] == expected_auth
    assert calls[1]["url"].endswith("/Services/VAtest/VerificationCheck")
    assert calls[1]["body"]["Code"] == ["654321"]


@pytest.mark.anyio
async def test_create_auth_user_marks_confirmed_and_maps_duplicate():
    settings = make_settings(supabase_service_role_key="service-role-test")
    captured: dict = {}

    def ok_handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["payload"] = json.loads(request.content)
        return httpx.Response(201, json={"id": "new-user-id", "email": "u@example.com"})

    created = await create_auth_user(
        settings,
        email="u@example.com",
        password="StrongPass#2026",
        phone="+919876543210",
        transport=httpx.MockTransport(ok_handler),
    )
    assert created["id"] == "new-user-id"
    assert captured["url"].endswith("/auth/v1/admin/users")
    assert captured["payload"]["email_confirm"] is True
    assert captured["payload"]["phone_confirm"] is True
    assert captured["payload"]["phone"] == "+919876543210"

    def duplicate_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(422, json={"msg": "User already registered"})

    with pytest.raises(ValidationAppError) as exc_info:
        await create_auth_user(
            settings,
            email="u@example.com",
            password="StrongPass#2026",
            phone="+919876543210",
            transport=httpx.MockTransport(duplicate_handler),
        )
    assert exc_info.value.details == {"reason": "account_exists"}
