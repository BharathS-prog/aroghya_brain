"""Emergency summary service: one-page summary, expiring QR link and access log.

The owner creates a signed link with a default 24 hour expiry. The link holds
a random token; only its SHA-256 hash is stored. The public link reads the
read-only summary through the ``get_emergency_summary`` SQL function, which
also writes one row to ``emergency_access_logs`` on every access.
"""

from __future__ import annotations

import base64
import hashlib
import html
import io
import secrets
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import qrcode

from ..agents.guidance import (
    is_active_medicine,
    medicine_name,
    member_age_on,
    member_display_name,
    string_list,
)
from ..agents.state import (
    EmergencyContact,
    EmergencyMedicine,
    EmergencyRevokeResponse,
    EmergencySummary,
    EmergencySummaryCreateResponse,
)
from ..config import Settings
from ..errors import DatabaseError

ACCESS_LOG_RPC = "get_emergency_summary"
DEFAULT_TTL_HOURS = 24
MAX_TTL_HOURS = 24 * 30
MIN_TOKEN_LENGTH = 16
MAX_TOKEN_LENGTH = 256


def hash_token(token: str) -> str:
    return hashlib.sha256((token or "").strip().encode("utf-8")).hexdigest()


def generate_qr_data_url(data: str) -> str:
    """Return a PNG QR code for ``data`` as a data URL."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(data)
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white")
    if hasattr(image, "get_image"):
        image = image.get_image()
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def render_emergency_summary_html(summary: EmergencySummary) -> str:
    """One-page mobile-friendly HTML view with no scripts or external assets."""

    def esc(value: Any) -> str:
        text = str(value).strip() if value is not None else ""
        return html.escape(text or "Not recorded")

    medicines = (
        "".join(
            "<li><strong>"
            + esc(item.name)
            + "</strong>"
            + (f" — {esc(item.dosage)}" if item.dosage else "")
            + (f", {esc(item.frequency)}" if item.frequency else "")
            + "</li>"
            for item in summary.active_medicines
        )
        or "<li>None recorded</li>"
    )
    allergies = ", ".join(summary.allergies) if summary.allergies else "None recorded"
    conditions = ", ".join(summary.conditions) if summary.conditions else "None recorded"
    contact = " ".join(
        part for part in (summary.emergency_contact.name, summary.emergency_contact.phone) if part
    )
    age = str(summary.age) if summary.age is not None else "Not recorded"
    generated = summary.generated_at.isoformat() if summary.generated_at else ""
    return (
        "<!doctype html>\n"
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '<meta name="robots" content="noindex">\n'
        "<title>Emergency Health Summary</title>\n"
        "<style>"
        "body{margin:0;padding:16px;font-family:system-ui,-apple-system,Segoe UI,Roboto,"
        "sans-serif;line-height:1.5;color:#111;background:#fff;}"
        "main{max-width:720px;margin:0 auto;}"
        "h1{font-size:1.4rem;margin:0 0 12px;}"
        "h2{font-size:1rem;margin:18px 0 4px;color:#333;}"
        "p,ul{margin:4px 0 8px;}"
        "ul{padding-left:20px;}"
        "footer{margin-top:20px;font-size:.85rem;color:#555;border-top:1px solid #ddd;"
        "padding-top:8px;}"
        "table{width:100%;border-collapse:collapse;}"
        "th,td{text-align:left;padding:4px 6px;border-bottom:1px solid #eee;vertical-align:top;}"
        "</style>\n</head>\n<body>\n<main>\n"
        "<h1>Emergency Health Summary</h1>\n"
        "<table>\n"
        f"<tr><th>Name</th><td>{esc(summary.name)}</td></tr>\n"
        f"<tr><th>Age</th><td>{esc(age)}</td></tr>\n"
        f"<tr><th>Blood group</th><td>{esc(summary.blood_group)}</td></tr>\n"
        f"<tr><th>Allergies</th><td>{esc(allergies)}</td></tr>\n"
        f"<tr><th>Conditions</th><td>{esc(conditions)}</td></tr>\n"
        f"<tr><th>Emergency contact</th><td>{esc(contact)}</td></tr>\n"
        "</table>\n"
        "<h2>Active medicines</h2>\n"
        f"<ul>{medicines}</ul>\n"
        "<footer>\n"
        "This summary is guidance for emergency care. It is not a diagnosis or prescription."
        + (f" Generated at {esc(generated)}." if generated else "")
        + "\n</footer>\n</main>\n</body>\n</html>\n"
    )


def _parse_timestamp(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


class EmergencySummaryService:
    """Create, revoke and read emergency summary share links."""

    def __init__(
        self,
        gateway: Any,
        settings: Settings,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._gateway = gateway
        self._settings = settings
        self._clock = clock or (lambda: datetime.now(UTC))

    def _now(self) -> datetime:
        value = self._clock()
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value

    def build_summary(
        self,
        *,
        member: dict[str, Any],
        medications: list[dict[str, Any]],
        now: datetime | None = None,
    ) -> EmergencySummary:
        reference = now or self._now()
        today = reference.date()
        active = [item for item in medications if is_active_medicine(item, today)]
        active.sort(key=lambda item: medicine_name(item).lower())
        contact = EmergencyContact(
            name=(
                str(member.get("emergency_contact_name")).strip() or None
                if member.get("emergency_contact_name")
                else None
            ),
            phone=(
                str(member.get("emergency_contact_phone")).strip() or None
                if member.get("emergency_contact_phone")
                else None
            ),
        )
        return EmergencySummary(
            name=member_display_name(member),
            age=member_age_on(member.get("date_of_birth"), today),
            blood_group=(
                str(member.get("blood_group")).strip() or None
                if member.get("blood_group")
                else None
            ),
            allergies=string_list(member.get("allergies")),
            conditions=string_list(member.get("conditions")),
            active_medicines=[
                EmergencyMedicine(
                    name=medicine_name(item),
                    dosage=(
                        (str(item.get("dosage")).strip() or None) if item.get("dosage") else None
                    ),
                    frequency=(
                        (str(item.get("frequency")).strip() or None)
                        if item.get("frequency")
                        else None
                    ),
                )
                for item in active
            ],
            emergency_contact=contact,
            preferred_language=str(member.get("preferred_language") or "en"),
            generated_at=reference,
        )

    def public_url(self, token: str) -> str:
        base = self._settings.public_base_url.rstrip("/")
        prefix = self._settings.api_prefix.rstrip("/")
        return f"{base}{prefix}/public/emergency/{token}"

    async def create_link(
        self,
        *,
        family_id: str,
        member_id: str,
        member: dict[str, Any],
        medications: list[dict[str, Any]],
        created_by: str | None = None,
        ttl_hours: int | None = None,
        now: datetime | None = None,
    ) -> EmergencySummaryCreateResponse:
        reference = now or self._now()
        ttl = int(ttl_hours if ttl_hours is not None else self._settings.emergency_link_ttl_hours)
        if ttl < 1 or ttl > MAX_TTL_HOURS:
            ttl = DEFAULT_TTL_HOURS
        expires_at = reference + timedelta(hours=ttl)
        token = secrets.token_urlsafe(32)
        row = {
            "family_id": family_id,
            "member_id": member_id,
            "created_by": created_by,
            "token_hash": hash_token(token),
            "expires_at": expires_at.isoformat(),
        }
        inserted = await self._gateway.insert("emergency_share_links", row)
        if not inserted:
            raise DatabaseError("Supabase did not return the created emergency link row.")
        link_id = str(inserted[0].get("id") or "")
        url = self.public_url(token)
        summary = self.build_summary(member=member, medications=medications, now=reference)
        return EmergencySummaryCreateResponse(
            link_id=link_id,
            family_id=family_id,
            member_id=member_id,
            url=url,
            expires_at=expires_at,
            ttl_hours=ttl,
            qr_data_url=generate_qr_data_url(url),
            summary=summary,
        )

    async def revoke_links(
        self,
        *,
        family_id: str,
        member_id: str,
        now: datetime | None = None,
    ) -> EmergencyRevokeResponse | None:
        reference = now or self._now()
        rows = await self._gateway.select(
            "emergency_share_links",
            columns="*",
            eq={"family_id": family_id, "member_id": member_id},
        )
        active: list[dict[str, Any]] = []
        for row in rows:
            if row.get("revoked_at"):
                continue
            expires = _parse_timestamp(row.get("expires_at"))
            if expires is None or expires <= reference:
                continue
            active.append(row)
        if not active:
            return None
        last_id: str | None = None
        for row in active:
            link_id = str(row.get("id") or "")
            if not link_id:
                continue
            await self._gateway.update(
                "emergency_share_links",
                {"revoked_at": reference.isoformat()},
                eq={"id": link_id, "family_id": family_id, "member_id": member_id},
            )
            last_id = link_id
        return EmergencyRevokeResponse(
            revoked=True,
            revoked_count=len(active),
            link_id=last_id,
            revoked_at=reference,
        )

    async def fetch_public_summary(
        self,
        public_gateway: Any,
        token: str,
        *,
        ip: str | None = None,
        user_agent: str | None = None,
    ) -> EmergencySummary | None:
        cleaned = (token or "").strip()
        if len(cleaned) < MIN_TOKEN_LENGTH or len(cleaned) > MAX_TOKEN_LENGTH:
            return None
        result = await public_gateway.rpc(
            ACCESS_LOG_RPC,
            {
                "p_token_hash": hash_token(cleaned),
                "p_ip": (ip or "")[:100] or None,
                "p_user_agent": (user_agent or "")[:400] or None,
            },
        )
        if isinstance(result, list):
            result = result[0] if result else None
        if not isinstance(result, dict):
            return None
        try:
            return EmergencySummary.model_validate(result)
        except Exception:  # noqa: BLE001 - never leak a malformed row
            return None
