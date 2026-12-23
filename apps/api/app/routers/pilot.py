"""Phase 8 pilot routes: onboarding, plans, payments, WhatsApp and feedback."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response, status
from fastapi.responses import PlainTextResponse, RedirectResponse

from ..config import Settings
from ..deps import (
    AuthUser,
    get_admin_gateway,
    get_current_user,
    get_supabase,
    require_admin_user,
    require_family_role,
)
from ..errors import (
    DatabaseError,
    ForbiddenError,
    InvalidSignatureError,
    NotFoundError,
    PaymentNotConfiguredError,
    PlanLimitError,
    ValidationAppError,
)
from ..rate_limit import limiter
from ..schemas import (
    BillingDetailsUpdate,
    FeedbackRequest,
    FeedbackResponse,
    InviteRedeemRequest,
    InviteRedeemResponse,
    PilotProfileOut,
    PlanOut,
    ProfileUpdate,
    ReminderOptOutRequest,
    ReminderOut,
    ReminderSettingsUpdate,
    SubscriptionCreateRequest,
    SubscriptionOut,
    UsageOut,
    WhatsAppLinkOut,
    WhatsAppOtpRequest,
    WhatsAppOtpResponse,
    WhatsAppVerifyRequest,
)
from ..services.billing import RazorpayService, verify_razorpay_signature
from ..services.documents import (
    process_document_ocr,
    validate_and_clean_upload,
)
from ..services.plans import (
    effective_plan_code,
    enforce_upload_limit,
    get_plan,
    list_plans,
    member_count,
    month_upload_count,
)
from ..services.reminder_delivery import ReminderDeliveryService
from ..services.storage import StorageService
from ..services.whatsapp import (
    WhatsAppClient,
    generate_otp,
    hash_otp,
    normalize_phone,
    parse_incoming_media,
    verify_whatsapp_signature,
    whatsapp_digits,
)
from ..supabase import SupabaseGateway

router = APIRouter(tags=["pilot"])
public_router = APIRouter(prefix="/public", tags=["pilot"])

CurrentUser = Annotated[AuthUser, Depends(get_current_user)]
AdminUser = Annotated[AuthUser, Depends(require_admin_user)]
Gateway = Annotated[SupabaseGateway, Depends(get_supabase)]
AdminGateway = Annotated[SupabaseGateway, Depends(get_admin_gateway)]

_WHATSAPP_EXTENSIONS = {
    "application/pdf": "pdf",
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}
_SHORT_LINK_TTL_DAYS = 7


def _now() -> datetime:
    return datetime.now(UTC)


def _whatsapp_client(request: Request) -> Any:
    injected = getattr(request.app.state, "whatsapp_client", None)
    if injected is not None:
        return injected
    settings: Settings = request.app.state.settings
    return WhatsAppClient(
        settings, transport=getattr(request.app.state, "whatsapp_transport", None)
    )


def _razorpay_service(request: Request) -> RazorpayService:
    return RazorpayService(
        request.app.state.settings,
        transport=getattr(request.app.state, "razorpay_transport", None),
    )


def _default_profile(user: AuthUser) -> dict[str, Any]:
    return {
        "user_id": user.id,
        "email": user.email,
        "plan_code": "free_pilot",
        "plan_status": "free_pilot",
    }


async def _ensure_profile(
    gateway: SupabaseGateway, user: AuthUser, *, create: bool = True
) -> dict[str, Any]:
    rows = await gateway.select("pilot_profiles", columns="*", eq={"user_id": user.id}, limit=1)
    if rows:
        return rows[0]
    if not create:
        # Do not create a row on a plain read: an invite code must still be
        # redeemable after the user opens the onboarding page.
        return _default_profile(user)
    try:
        inserted = await gateway.insert(
            "pilot_profiles",
            {"user_id": user.id, "email": user.email},
        )
    except DatabaseError:
        rows = await gateway.select("pilot_profiles", columns="*", eq={"user_id": user.id}, limit=1)
        if rows:
            return rows[0]
        raise
    if inserted:
        return inserted[0]
    return _default_profile(user)


async def _profile_out(
    gateway: SupabaseGateway,
    user: AuthUser,
    profile: dict[str, Any],
    settings: Settings,
) -> PilotProfileOut:
    plan_code = str(profile.get("plan_code") or "free_pilot")
    plan = await get_plan(gateway, plan_code)
    limit_code = effective_plan_code(profile)
    limit_plan = plan if limit_code == plan_code else await get_plan(gateway, limit_code)
    owned = await gateway.select("families", columns="id", eq={"created_by": user.id})
    members = 0
    for family in owned:
        members += await member_count(gateway, str(family["id"]))
    uploads = await month_upload_count(gateway, user.id)
    usage = UsageOut(
        members=members,
        uploads_this_month=uploads,
        max_members=int(limit_plan.get("max_members") or 0) or None,
        max_uploads_per_month=int(limit_plan.get("max_uploads_per_month") or 0) or None,
    )
    return PilotProfileOut(
        user_id=user.id,
        email=profile.get("email") or user.email,
        plan_code=plan_code,
        plan_status=str(profile.get("plan_status") or "free_pilot"),
        onboarding_step=max(0, min(3, int(profile.get("onboarding_step") or 0))),
        onboarding_complete=bool(profile.get("onboarding_complete")),
        quiet_hours_start=str(profile.get("quiet_hours_start") or "21:00"),
        quiet_hours_end=str(profile.get("quiet_hours_end") or "08:00"),
        email_opt_in=bool(profile.get("email_opt_in", True)),
        whatsapp_opt_in=bool(profile.get("whatsapp_opt_in", False)),
        gstin=profile.get("gstin"),
        legal_name=profile.get("legal_name"),
        billing_address=profile.get("billing_address"),
        billing_state=profile.get("billing_state"),
        billing_postal_code=profile.get("billing_postal_code"),
        razorpay_subscription_id=profile.get("razorpay_subscription_id"),
        plan=PlanOut.model_validate(plan),
        usage=usage,
        support_email=settings.support_email,
    )


def _rpc_payload(result: Any) -> dict[str, Any]:
    if isinstance(result, list):
        result = result[0] if result else {}
    return result if isinstance(result, dict) else {}


# ---------------------------------------------------------------------------
# Plans, invite codes and profile/onboarding
# ---------------------------------------------------------------------------
@router.get("/plans", response_model=list[PlanOut])
async def get_plans(user: CurrentUser, gateway: Gateway) -> list[PlanOut]:
    rows = await list_plans(gateway)
    return [PlanOut.model_validate(row) for row in rows]


@router.post(
    "/pilot/invite-codes/redeem",
    response_model=InviteRedeemResponse,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit("20/hour")
async def redeem_invite_code(
    request: Request,
    payload: InviteRedeemRequest,
    user: CurrentUser,
    gateway: Gateway,
) -> InviteRedeemResponse:
    result = _rpc_payload(await gateway.rpc("redeem_invite_code", {"p_code": payload.code}))
    if not result.get("ok"):
        raise ValidationAppError(
            str(result.get("message") or "This invite code cannot be used."),
            details={"reason": str(result.get("error") or "invite_invalid")},
        )
    return InviteRedeemResponse(
        enrolled=True,
        plan_code=str(result.get("plan_code") or "free_pilot"),
        invite_code=payload.code,
    )


@router.get("/me/profile", response_model=PilotProfileOut)
async def get_my_profile(request: Request, user: CurrentUser, gateway: Gateway) -> PilotProfileOut:
    settings: Settings = request.app.state.settings
    profile = await _ensure_profile(gateway, user, create=False)
    return await _profile_out(gateway, user, profile, settings)


@router.patch("/me/profile", response_model=PilotProfileOut)
async def update_my_profile(
    payload: ProfileUpdate,
    request: Request,
    user: CurrentUser,
    gateway: Gateway,
) -> PilotProfileOut:
    settings: Settings = request.app.state.settings
    await _ensure_profile(gateway, user)
    patch = payload.model_dump(exclude_unset=True, mode="json")
    updated = await gateway.update("pilot_profiles", patch, eq={"user_id": user.id})
    profile = updated[0] if updated else await _ensure_profile(gateway, user)
    return await _profile_out(gateway, user, profile, settings)


@router.patch("/me/billing", response_model=PilotProfileOut)
async def update_my_billing(
    payload: BillingDetailsUpdate,
    request: Request,
    user: CurrentUser,
    gateway: Gateway,
) -> PilotProfileOut:
    """Store GST invoice fields only. Card data is not accepted or stored."""
    settings: Settings = request.app.state.settings
    await _ensure_profile(gateway, user)
    patch = payload.model_dump(exclude_unset=True, mode="json")
    updated = await gateway.update("pilot_profiles", patch, eq={"user_id": user.id})
    profile = updated[0] if updated else await _ensure_profile(gateway, user)
    return await _profile_out(gateway, user, profile, settings)


@router.patch("/me/reminder-settings", response_model=PilotProfileOut)
async def update_reminder_settings(
    payload: ReminderSettingsUpdate,
    request: Request,
    user: CurrentUser,
    gateway: Gateway,
) -> PilotProfileOut:
    settings: Settings = request.app.state.settings
    await _ensure_profile(gateway, user)
    patch = payload.model_dump(exclude_unset=True, mode="json")
    updated = await gateway.update("pilot_profiles", patch, eq={"user_id": user.id})
    profile = updated[0] if updated else await _ensure_profile(gateway, user)
    return await _profile_out(gateway, user, profile, settings)


# ---------------------------------------------------------------------------
# Razorpay test-mode subscriptions and webhook
# ---------------------------------------------------------------------------
@router.post("/me/subscription", response_model=SubscriptionOut)
async def create_my_subscription(
    payload: SubscriptionCreateRequest,
    request: Request,
    user: CurrentUser,
    gateway: Gateway,
    admin_gateway: AdminGateway,
) -> SubscriptionOut:
    profile = await _ensure_profile(gateway, user)
    plan = await get_plan(gateway, payload.plan_code)
    result = await _razorpay_service(request).create_subscription(
        plan_code=payload.plan_code,
        plan_row=plan,
        profile=profile,
    )
    subscription_id = str(result["subscription_id"])
    await admin_gateway.update(
        "pilot_profiles",
        {
            "plan_code": payload.plan_code,
            "plan_status": "pending_payment",
            "razorpay_subscription_id": subscription_id,
        },
        eq={"user_id": user.id},
    )
    return SubscriptionOut(
        subscription_id=subscription_id,
        plan_code=payload.plan_code,
        status=str(result.get("status") or "created"),
        key_id=result.get("key_id"),
        short_url=result.get("short_url"),
        test_mode=True,
        message="Complete the test-mode payment to activate this plan.",
    )


@router.post("/webhooks/razorpay")
async def razorpay_webhook(
    request: Request,
    admin_gateway: AdminGateway,
) -> dict[str, Any]:
    settings: Settings = request.app.state.settings
    if not settings.razorpay_webhook_configured:
        raise PaymentNotConfiguredError("The Razorpay webhook secret is not configured.")
    if not settings.razorpay_test_mode:
        raise PaymentNotConfiguredError("Razorpay webhooks are enabled for test mode only.")
    body = await request.body()
    signature = request.headers.get("X-Razorpay-Signature")
    if not verify_razorpay_signature(body, signature, settings.razorpay_webhook_secret):
        raise InvalidSignatureError()
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValidationAppError("The webhook body is not valid JSON.") from exc
    if not isinstance(payload, dict):
        raise ValidationAppError("The webhook body must be a JSON object.")
    event = str(payload.get("event") or "")
    raw_payload = payload.get("payload")
    raw_subscription = raw_payload.get("subscription") if isinstance(raw_payload, dict) else None
    entity = raw_subscription.get("entity") if isinstance(raw_subscription, dict) else None
    if not isinstance(entity, dict):
        entity = {}
    subscription_id = str(entity.get("id") or "").strip()
    processed = False
    if subscription_id:
        rows = await admin_gateway.select(
            "pilot_profiles",
            columns="user_id,plan_code",
            eq={"razorpay_subscription_id": subscription_id},
            limit=1,
        )
        if rows:
            status_by_event = {
                "subscription.activated": "active",
                "subscription.charged": "active",
                "subscription.authenticated": "active",
                "subscription.pending": "pending_payment",
                "subscription.halted": "paused",
                "subscription.paused": "paused",
                "subscription.cancelled": "cancelled",
                "subscription.completed": "cancelled",
            }
            patch: dict[str, Any] = {}
            if event in status_by_event:
                patch["plan_status"] = status_by_event[event]
            notes = entity.get("notes")
            plan_code = notes.get("plan_code") if isinstance(notes, dict) else None
            if plan_code in {"family_monthly", "family_yearly"}:
                patch["plan_code"] = plan_code
            if patch:
                await admin_gateway.update(
                    "pilot_profiles",
                    patch,
                    eq={"user_id": str(rows[0]["user_id"])},
                )
                processed = True
    return {"received": True, "event": event, "processed": processed}


# ---------------------------------------------------------------------------
# WhatsApp number linking with OTP and the incoming-media webhook
# ---------------------------------------------------------------------------
@router.post("/me/whatsapp/otp", response_model=WhatsAppOtpResponse)
@limiter.limit("10/hour")
async def request_whatsapp_otp(
    payload: WhatsAppOtpRequest,
    request: Request,
    user: CurrentUser,
    gateway: Gateway,
    admin_gateway: AdminGateway,
) -> WhatsAppOtpResponse:
    await require_family_role(gateway, user, payload.family_id, write=True)
    members = await gateway.select(
        "family_members",
        columns="id",
        eq={"id": payload.member_id, "family_id": payload.family_id},
        limit=1,
    )
    if not members:
        raise NotFoundError("Family member not found.")
    settings: Settings = request.app.state.settings
    otp = generate_otp()
    expires_at = _now() + timedelta(minutes=max(1, settings.whatsapp_otp_ttl_minutes))
    phone = normalize_phone(payload.phone)
    # Use the service gateway for link rows so a phone linked to another
    # account is detected instead of hitting the unique index.
    existing = await admin_gateway.select(
        "whatsapp_links", columns="*", eq={"phone": phone}, limit=1
    )
    row = {
        "user_id": user.id,
        "family_id": payload.family_id,
        "member_id": payload.member_id,
        "phone": phone,
        "otp_hash": hash_otp(otp),
        "otp_expires_at": expires_at.isoformat(),
        "otp_attempts": 0,
        "verified_at": None,
        "is_active": True,
    }
    if existing:
        if str(existing[0].get("user_id")) not in {user.id, ""}:
            raise ValidationAppError("This phone number is already linked to another account.")
        await admin_gateway.update("whatsapp_links", row, eq={"id": str(existing[0]["id"])})
    else:
        await admin_gateway.insert("whatsapp_links", row)
    client = _whatsapp_client(request)
    delivered = False
    if getattr(client, "configured", False):
        delivered = await client.send_text(
            phone,
            f"Your Arogya Brain code is {otp}. It expires in "
            f"{max(1, settings.whatsapp_otp_ttl_minutes)} minutes.",
        )
    return WhatsAppOtpResponse(
        sent=bool(delivered),
        delivery=(
            "whatsapp"
            if delivered
            else ("not_configured" if not getattr(client, "configured", False) else "failed")
        ),
        expires_at=expires_at,
    )


@router.post("/me/whatsapp/verify", response_model=WhatsAppLinkOut)
async def verify_whatsapp_otp(
    payload: WhatsAppVerifyRequest,
    user: CurrentUser,
    admin_gateway: AdminGateway,
) -> WhatsAppLinkOut:
    phone = normalize_phone(payload.phone)
    rows = await admin_gateway.select(
        "whatsapp_links",
        columns="*",
        eq={"phone": phone, "user_id": user.id},
        limit=1,
    )
    if not rows:
        raise ValidationAppError("No WhatsApp link request was found for this number.")
    link = rows[0]
    attempts = int(link.get("otp_attempts") or 0)
    if attempts >= 5:
        raise ValidationAppError("Too many wrong codes. Request a new code.")
    raw_expiry = str(link.get("otp_expires_at") or "")
    try:
        expiry = datetime.fromisoformat(raw_expiry.replace("Z", "+00:00"))
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=UTC)
    except ValueError:
        raise ValidationAppError("Request a new code.") from None
    if expiry < _now():
        raise ValidationAppError("This code has expired. Request a new code.")
    stored_hash = str(link.get("otp_hash") or "")
    if not stored_hash or not hmac.compare_digest(stored_hash, hash_otp(payload.otp)):
        await admin_gateway.update(
            "whatsapp_links",
            {"otp_attempts": attempts + 1},
            eq={"id": str(link["id"])},
        )
        raise ValidationAppError("The code is not correct.")
    now_iso = _now().isoformat()
    updated = await admin_gateway.update(
        "whatsapp_links",
        {"verified_at": now_iso, "otp_hash": None, "otp_expires_at": None, "otp_attempts": 0},
        eq={"id": str(link["id"])},
    )
    current = updated[0] if updated else {**link, "verified_at": now_iso}
    return WhatsAppLinkOut(
        id=str(current["id"]),
        phone=str(current.get("phone") or phone),
        family_id=str(current.get("family_id") or ""),
        member_id=str(current.get("member_id") or ""),
        verified=bool(current.get("verified_at")),
        created_at=current.get("created_at"),
    )


@router.get("/me/whatsapp", response_model=list[WhatsAppLinkOut])
async def list_whatsapp_links(user: CurrentUser, gateway: Gateway) -> list[WhatsAppLinkOut]:
    rows = await gateway.select(
        "whatsapp_links",
        columns="*",
        eq={"user_id": user.id, "is_active": True},
        order="created_at.desc",
    )
    return [
        WhatsAppLinkOut(
            id=str(row["id"]),
            phone=str(row.get("phone") or ""),
            family_id=str(row.get("family_id") or ""),
            member_id=str(row.get("member_id") or ""),
            verified=bool(row.get("verified_at")),
            created_at=row.get("created_at"),
        )
        for row in rows
    ]


@router.delete("/me/whatsapp/{link_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unlink_whatsapp(link_id: UUID, user: CurrentUser, gateway: Gateway) -> Response:
    deleted = await gateway.delete("whatsapp_links", eq={"id": str(link_id), "user_id": user.id})
    if not deleted:
        raise NotFoundError("WhatsApp link not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/webhooks/whatsapp")
async def whatsapp_webhook_verify(request: Request) -> PlainTextResponse:
    settings: Settings = request.app.state.settings
    if not settings.whatsapp_upload_enabled:
        raise NotFoundError("WhatsApp upload is not enabled.")
    mode = request.query_params.get("hub.mode")
    token = request.query_params.get("hub.verify_token")
    challenge = request.query_params.get("hub.challenge") or ""
    expected = settings.whatsapp_webhook_verify_token
    if mode == "subscribe" and expected and token and hmac.compare_digest(token, expected):
        return PlainTextResponse(challenge)
    raise ForbiddenError("WhatsApp webhook verification failed.")


async def _find_whatsapp_link(gateway: SupabaseGateway, sender: str) -> dict[str, Any] | None:
    digits = whatsapp_digits(sender)
    for phone in (sender, normalize_phone(sender), f"+{digits}", digits):
        rows = await gateway.select(
            "whatsapp_links",
            columns="*",
            eq={"phone": phone, "is_active": True},
            limit=1,
        )
        if rows and rows[0].get("verified_at"):
            return rows[0]
    return None


@router.post("/webhooks/whatsapp")
async def whatsapp_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    admin_gateway: AdminGateway,
) -> dict[str, Any]:
    settings: Settings = request.app.state.settings
    if not settings.whatsapp_upload_enabled:
        raise NotFoundError("WhatsApp upload is not enabled.")
    body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256")
    if not verify_whatsapp_signature(body, signature, settings.whatsapp_app_secret):
        raise InvalidSignatureError()
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValidationAppError("The webhook body is not valid JSON.") from exc
    client = _whatsapp_client(request)
    processed = 0
    for message in parse_incoming_media(payload):
        link = await _find_whatsapp_link(admin_gateway, message["from"])
        if link is None:
            continue
        media = await client.download_media(message["media_id"])
        if media is None:
            continue
        data, downloaded_mime = media
        mime_type = downloaded_mime or message["mime_type"]
        extension = _WHATSAPP_EXTENSIONS.get(mime_type)
        if extension is None:
            continue
        try:
            cleaned = validate_and_clean_upload(data, extension, settings)
        except Exception:  # noqa: BLE001 - bad media is ignored by the webhook
            continue
        family_id = str(link.get("family_id") or "")
        member_id = str(link.get("member_id") or "")
        user_id = str(link.get("user_id") or "")
        if not family_id or not member_id or not user_id:
            continue
        try:
            await enforce_upload_limit(admin_gateway, user_id)
        except PlanLimitError:
            await client.send_text(
                message["from"],
                "Your monthly upload limit has been reached. Open the app to upgrade.",
            )
            continue
        digest = hashlib.sha256(cleaned).hexdigest()
        duplicate = await admin_gateway.select(
            "documents",
            columns="id",
            eq={"member_id": member_id, "file_hash": digest},
            limit=1,
        )
        if duplicate:
            await client.send_text(
                message["from"],
                "This report is already on file. Open the app to review it.",
            )
            continue
        storage = StorageService(
            admin_gateway,
            settings.documents_bucket,
            settings.effective_signed_url_ttl,
        )
        stored = await storage.upload_document(
            family_id=family_id,
            member_id=member_id,
            extension=extension,
            data=cleaned,
            content_type=mime_type,
        )
        filename = message["filename"]
        if not filename.lower().endswith(f".{extension}"):
            filename = f"{filename}.{extension}"
        row = {
            "family_id": family_id,
            "member_id": member_id,
            "uploaded_by": user_id,
            "doc_type": "lab_report",
            "title": f"WhatsApp: {filename}"[:200],
            "language": "en",
            "status": "processing",
            "source_file_path": stored.full_path,
            "file_hash": digest,
            "file_name": filename[:200],
            "mime_type": mime_type,
            "file_size_bytes": len(cleaned),
        }
        try:
            inserted = await admin_gateway.insert("documents", row)
        except Exception:
            await storage.delete(stored.full_path)
            continue
        if not inserted:
            await storage.delete(stored.full_path)
            continue
        document = inserted[0]
        target_url = f"{settings.web_app_base_url.rstrip('/')}/documents/{document['id']}/review"
        code = secrets.token_urlsafe(6)
        await admin_gateway.insert(
            "short_links",
            {
                "code": code,
                "target_url": target_url,
                "expires_at": (_now() + timedelta(days=_SHORT_LINK_TTL_DAYS)).isoformat(),
            },
            returning=False,
        )
        short_url = f"{settings.public_base_url.rstrip('/')}/api/v1/public/s/{code}"
        await client.send_text(
            message["from"],
            f"Report received. Open it here: {short_url}",
        )
        background_tasks.add_task(
            process_document_ocr,
            gateway=admin_gateway,
            document_id=str(document["id"]),
            file_bytes=cleaned,
            content_type=mime_type,
            filename=filename,
            settings=settings,
            ocr_service=getattr(request.app.state, "ocr_service", None),
            family_id=family_id,
        )
        processed += 1
    return {"received": True, "processed": processed}


@public_router.get("/s/{code}")
async def open_short_link(code: str, admin_gateway: AdminGateway) -> RedirectResponse:
    rows = await admin_gateway.select("short_links", columns="*", eq={"code": code}, limit=1)
    if not rows:
        raise NotFoundError("This link is invalid or has expired.")
    link = rows[0]
    raw_expiry = link.get("expires_at")
    if raw_expiry:
        try:
            expiry = datetime.fromisoformat(str(raw_expiry).replace("Z", "+00:00"))
            if expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=UTC)
            if expiry < _now():
                raise NotFoundError("This link is invalid or has expired.")
        except ValueError:
            raise NotFoundError("This link is invalid or has expired.") from None
    target = str(link.get("target_url") or "")
    if not target.startswith(("https://", "http://")):
        raise NotFoundError("This link is invalid or has expired.")
    return RedirectResponse(
        target,
        status_code=302,
        headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow"},
    )


# ---------------------------------------------------------------------------
# Feedback, reminder opt-out, admin metrics and reminder delivery trigger
# ---------------------------------------------------------------------------
@router.post("/feedback/correctness", response_model=FeedbackResponse)
async def submit_correctness_feedback(
    payload: FeedbackRequest,
    user: CurrentUser,
    gateway: Gateway,
) -> FeedbackResponse:
    """Store only the correction verdict and text; no user or patient ids."""
    row = {
        "target_type": payload.target_type,
        "field": payload.field,
        "is_correct": payload.is_correct,
        "corrected_value": payload.corrected_value,
    }
    await gateway.insert("feedback_events", row, returning=False)
    return FeedbackResponse(recorded=True)


@router.patch(
    "/families/{family_id}/members/{member_id}/reminders/{reminder_id}",
    response_model=ReminderOut,
)
async def update_reminder_opt_out(
    family_id: UUID,
    member_id: UUID,
    reminder_id: UUID,
    payload: ReminderOptOutRequest,
    user: CurrentUser,
    gateway: Gateway,
) -> ReminderOut:
    await require_family_role(gateway, user, str(family_id), write=True)
    updated = await gateway.update(
        "reminders",
        {"opted_out": payload.opted_out},
        eq={
            "id": str(reminder_id),
            "family_id": str(family_id),
            "member_id": str(member_id),
        },
    )
    if not updated:
        raise NotFoundError("Reminder not found.")
    return ReminderOut.model_validate(updated[0])


@router.get("/admin/metrics")
async def admin_metrics(
    request: Request,
    user: AdminUser,
    admin_gateway: AdminGateway,
) -> dict[str, Any]:
    """Aggregate quality metrics. Never returns health content or user rows."""
    feedback = await admin_gateway.select(
        "feedback_events",
        columns="target_type,field,is_correct,created_at",
    )
    documents = await admin_gateway.select("documents", columns="status")
    value_feedback = [
        row for row in feedback if row.get("target_type") in {"lab_value", "medicine"}
    ]
    flag_feedback = [row for row in feedback if row.get("target_type") == "lab_flag"]
    value_incorrect = sum(1 for row in value_feedback if not row.get("is_correct"))
    flag_helpful = sum(1 for row in flag_feedback if row.get("is_correct"))
    needs_confirmation = sum(1 for row in documents if row.get("status") == "needs_confirmation")
    metrics = request.app.state.error_metrics
    errors = metrics.snapshot() if metrics is not None else []

    def _rate(numerator: int, denominator: int) -> float:
        return round(numerator / denominator, 4) if denominator else 0.0

    return {
        "extraction_correction_rate": _rate(value_incorrect, len(value_feedback)),
        "needs_confirmation_rate": _rate(needs_confirmation, len(documents)),
        "flag_helpfulness": _rate(flag_helpful, len(flag_feedback)),
        "counts": {
            "value_feedback": len(value_feedback),
            "flag_feedback": len(flag_feedback),
            "documents": len(documents),
            "errors": sum(item["count"] for item in errors),
        },
        "errors_per_endpoint": errors,
        "privacy_note": "Only aggregate counts are shown. No health content is included.",
    }


@router.post("/admin/reminders/run")
async def admin_run_reminders(
    request: Request,
    user: AdminUser,
    admin_gateway: AdminGateway,
) -> dict[str, Any]:
    settings: Settings = request.app.state.settings
    service = ReminderDeliveryService(
        admin_gateway,
        settings,
        email_sender=getattr(request.app.state, "email_sender", None),
        whatsapp_sender=getattr(request.app.state, "whatsapp_sender", None),
    )
    return await service.deliver_due()


@public_router.get("/support")
async def get_support_info(request: Request) -> dict[str, str]:
    settings: Settings = request.app.state.settings
    return {
        "support_email": settings.support_email,
        "disclaimer": (
            "Arogya Brain is guidance only, not a diagnosis or prescription. "
            "Please talk to your doctor."
        ),
        "critical_value_message": ("Please contact a doctor or emergency services."),
    }
