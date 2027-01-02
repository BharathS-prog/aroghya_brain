"""Public sign-up verification: email OTP plus mobile OTP.

The client first asks for codes with an email and a mobile number. The API
stores one short-lived attempt row, sends a Brevo email code and starts a
Twilio Verify SMS check. After both codes pass, the API creates the confirmed
Supabase Auth user. The client then signs in with the chosen password.
"""

from __future__ import annotations

import hmac
import logging
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, status

from ..config import Settings
from ..deps import AuthAccountCreator, get_admin_gateway, get_auth_account_creator
from ..errors import DatabaseError, OtpNotConfiguredError, OtpProviderError, ValidationAppError
from ..rate_limit import limiter
from ..schemas import (
    SignupOtpRequest,
    SignupOtpRequestResponse,
    SignupOtpVerifyRequest,
    SignupOtpVerifyResponse,
)
from ..services.provisioning import provision_default_family
from ..services.signup_otp import BrevoEmailSender, TwilioVerifyClient
from ..services.whatsapp import generate_otp, hash_otp
from ..supabase import SupabaseGateway

router = APIRouter(prefix="/signup", tags=["signup"])
logger = logging.getLogger(__name__)

AdminGateway = Annotated[SupabaseGateway, Depends(get_admin_gateway)]
AccountCreator = Annotated[AuthAccountCreator, Depends(get_auth_account_creator)]


def _now() -> datetime:
    return datetime.now(UTC)


def _parse_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    else:
        text = str(value or "").strip()
        if not text:
            return None
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _email_sender(request: Request) -> Any:
    injected = getattr(request.app.state, "signup_email_sender", None)
    if injected is not None:
        return injected
    settings: Settings = request.app.state.settings
    return BrevoEmailSender(
        settings,
        transport=getattr(request.app.state, "brevo_transport", None),
    )


def _phone_verifier(request: Request) -> Any:
    injected = getattr(request.app.state, "signup_phone_verifier", None)
    if injected is not None:
        return injected
    settings: Settings = request.app.state.settings
    return TwilioVerifyClient(
        settings,
        transport=getattr(request.app.state, "twilio_verify_transport", None),
    )


@router.post(
    "/otp/request",
    response_model=SignupOtpRequestResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit("20/hour")
async def request_signup_otp(
    request: Request,
    payload: SignupOtpRequest,
    admin_gateway: AdminGateway,
) -> SignupOtpRequestResponse:
    settings: Settings = request.app.state.settings
    sms_required = settings.sms_otp_required
    email_sender = _email_sender(request)
    phone_verifier = _phone_verifier(request)
    email_ready = getattr(email_sender, "configured", False)
    phone_ready = not sms_required or getattr(phone_verifier, "configured", False)
    if not (email_ready and phone_ready):
        raise OtpNotConfiguredError(
            "Sign-up verification is not configured on the server. "
            + (
                "Set Brevo and Twilio Verify keys on the API server."
                if sms_required
                else "Set Brevo keys on the API server."
            )
        )

    now = _now()
    cooldown = max(1, settings.signup_otp_resend_seconds)
    for column, value in (("email", payload.email), ("phone", payload.phone)):
        rows = await admin_gateway.select(
            "signup_verifications",
            columns="id,created_at,consumed_at",
            eq={column: value},
            order="created_at.desc",
            limit=1,
        )
        if rows and not rows[0].get("consumed_at"):
            created = _parse_datetime(rows[0].get("created_at"))
            if created is not None:
                elapsed = (now - created).total_seconds()
                if elapsed < cooldown:
                    wait = max(1, int(cooldown - elapsed))
                    raise ValidationAppError(
                        f"Please wait {wait} seconds before you request a new code.",
                        details={"reason": "cooldown", "retry_after_seconds": wait},
                    )

    # Old unverified attempts for the same email or mobile stop working.
    await admin_gateway.update(
        "signup_verifications",
        {"consumed_at": now.isoformat()},
        eq={"email": payload.email, "consumed_at": None},
    )
    await admin_gateway.update(
        "signup_verifications",
        {"consumed_at": now.isoformat()},
        eq={"phone": payload.phone, "consumed_at": None},
    )

    code = generate_otp()
    expires_at = now + timedelta(minutes=max(1, settings.signup_otp_ttl_minutes))
    inserted = await admin_gateway.insert(
        "signup_verifications",
        {
            "email": payload.email,
            "phone": payload.phone,
            "email_otp_hash": hash_otp(code),
            "email_otp_expires_at": expires_at.isoformat(),
            "email_otp_attempts": 0,
            "phone_otp_attempts": 0,
        },
    )
    if not inserted:
        raise DatabaseError("Could not start sign-up verification. Try again.")
    signup_id = str(inserted[0]["id"])

    if not await email_sender.send_code(payload.email, code, settings.signup_otp_ttl_minutes):
        await admin_gateway.delete("signup_verifications", eq={"id": signup_id})
        raise OtpProviderError("Could not send the email code. Try again.")
    if sms_required and not await phone_verifier.start(payload.phone):
        await admin_gateway.delete("signup_verifications", eq={"id": signup_id})
        raise OtpProviderError("Could not send the mobile code. Try again.")

    return SignupOtpRequestResponse(
        signup_id=signup_id,
        sent=True,
        expires_at=expires_at,
        email=payload.email,
        phone=payload.phone,
        sms_required=sms_required,
        resend_after_seconds=cooldown,
    )


@router.post(
    "/otp/verify",
    response_model=SignupOtpVerifyResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit("30/hour")
async def verify_signup_otp(
    request: Request,
    payload: SignupOtpVerifyRequest,
    admin_gateway: AdminGateway,
    account_creator: AccountCreator,
) -> SignupOtpVerifyResponse:
    settings: Settings = request.app.state.settings
    rows = await admin_gateway.select(
        "signup_verifications",
        columns="*",
        eq={"id": payload.signup_id},
        limit=1,
    )
    if not rows:
        raise ValidationAppError(
            "Request a new code.",
            details={"reason": "signup_not_found"},
        )
    row = rows[0]
    if row.get("consumed_at"):
        raise ValidationAppError(
            "This sign-up request is already used. Request a new code.",
            details={"reason": "signup_consumed"},
        )
    max_attempts = max(1, settings.signup_otp_max_attempts)
    email_attempts = int(row.get("email_otp_attempts") or 0)
    phone_attempts = int(row.get("phone_otp_attempts") or 0)
    if email_attempts >= max_attempts or phone_attempts >= max_attempts:
        raise ValidationAppError(
            "Too many wrong codes. Request a new code.",
            details={"reason": "too_many_attempts"},
        )
    expiry = _parse_datetime(row.get("email_otp_expires_at"))
    now = _now()
    if expiry is None or expiry < now:
        raise ValidationAppError(
            "This code has expired. Request a new code.",
            details={"reason": "code_expired"},
        )
    stored_hash = str(row.get("email_otp_hash") or "")
    if not stored_hash or not hmac.compare_digest(
        stored_hash, hash_otp(payload.email_code.strip())
    ):
        await admin_gateway.update(
            "signup_verifications",
            {"email_otp_attempts": email_attempts + 1},
            eq={"id": payload.signup_id},
        )
        raise ValidationAppError(
            "The email code is not correct.",
            details={"reason": "email_code_invalid"},
        )

    sms_required = settings.sms_otp_required
    phone = str(row.get("phone") or "")
    if sms_required:
        phone_verifier = _phone_verifier(request)
        if not getattr(phone_verifier, "configured", False):
            raise OtpNotConfiguredError(
                "Sign-up verification is not configured on the server. "
                "Set Brevo and Twilio Verify keys on the API server."
            )
        if not await phone_verifier.check(phone, payload.phone_code.strip()):
            await admin_gateway.update(
                "signup_verifications",
                {"phone_otp_attempts": phone_attempts + 1},
                eq={"id": payload.signup_id},
            )
            raise ValidationAppError(
                "The mobile code is not correct.",
                details={"reason": "phone_code_invalid"},
            )

    # All required codes passed. Consume the attempt before creating the account
    # so a double click cannot create two users or reuse the same codes.
    now_iso = now.isoformat()
    consumed_fields: dict[str, Any] = {
        "consumed_at": now_iso,
        "email_otp_hash": None,
    }
    if sms_required:
        consumed_fields["phone_verified_at"] = now_iso
    await admin_gateway.update(
        "signup_verifications",
        consumed_fields,
        eq={"id": payload.signup_id},
    )
    email = str(row.get("email") or "")
    created = await account_creator(email=email, password=payload.password, phone=phone)
    user_id = str((created or {}).get("id") or "")
    if user_id:
        try:
            await provision_default_family(admin_gateway, user_id, email)
        except Exception:  # noqa: BLE001 - the first /families load retries this
            logger.exception("Default family provisioning failed for %s", user_id)
    return SignupOtpVerifyResponse(
        created=True,
        email=email,
        phone=phone,
        needs_sign_in=True,
    )
