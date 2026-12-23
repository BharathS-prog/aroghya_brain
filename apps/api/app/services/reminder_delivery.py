"""Reminder delivery by email and WhatsApp template messages.

Email uses SMTP when configured. WhatsApp templates need the feature flag and
a verified linked number. Each reminder can be opted out, and quiet hours from
the user's profile are respected.
"""

from __future__ import annotations

import logging
import smtplib
from datetime import UTC, datetime, time, timedelta, timezone
from email.message import EmailMessage
from typing import Any, Protocol
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from starlette.concurrency import run_in_threadpool

from ..config import Settings

logger = logging.getLogger(__name__)


class EmailSender(Protocol):
    async def send(self, to: str, subject: str, body: str) -> bool: ...


class TemplateSender(Protocol):
    async def send_template(
        self,
        to: str,
        template_name: str,
        *,
        language: str = "en",
        body_parameters: list[str] | None = None,
    ) -> bool: ...


class SMTPSender:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _send_sync(self, to: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = self._settings.smtp_from
        message["To"] = to
        message.set_content(body)
        with smtplib.SMTP(self._settings.smtp_host, self._settings.smtp_port, timeout=20) as smtp:
            smtp.starttls()
            if self._settings.smtp_user:
                smtp.login(self._settings.smtp_user, self._settings.smtp_pass)
            smtp.send_message(message)

    async def send(self, to: str, subject: str, body: str) -> bool:
        if not self._settings.smtp_configured or not to:
            return False
        try:
            await run_in_threadpool(self._send_sync, to, subject, body)
            return True
        except Exception as exc:  # noqa: BLE001 - keep the scheduler alive
            logger.warning("Reminder email failed: %s", type(exc).__name__)
            return False


def _parse_hhmm(value: Any, default: time) -> time:
    text = str(value or "").strip()
    try:
        hour, minute = text.split(":")
        return time(max(0, min(23, int(hour))), max(0, min(59, int(minute))))
    except (ValueError, AttributeError):
        return default


def local_time(reference: datetime, tz_name: str) -> datetime:
    """Convert to the reminder timezone, falling back to IST when unavailable."""
    try:
        zone: Any = ZoneInfo(tz_name or "Asia/Kolkata")
    except (ZoneInfoNotFoundError, ValueError):
        zone = timezone(timedelta(hours=5, minutes=30))
    return reference.astimezone(zone)


def in_quiet_hours(now: datetime, start_value: Any, end_value: Any) -> bool:
    """Return True when local time is inside quiet hours (overnight allowed)."""
    start = _parse_hhmm(start_value, time(21, 0))
    end = _parse_hhmm(end_value, time(8, 0))
    current = now.timetz().replace(tzinfo=None)
    if start == end:
        return False
    if start < end:
        return start <= current < end
    return current >= start or current < end


class ReminderDeliveryService:
    def __init__(
        self,
        gateway: Any,
        settings: Settings,
        *,
        email_sender: EmailSender | None = None,
        whatsapp_sender: TemplateSender | None = None,
    ) -> None:
        self._gateway = gateway
        self._settings = settings
        self._email_sender = email_sender or (
            SMTPSender(settings) if settings.smtp_configured else None
        )
        self._whatsapp_sender = whatsapp_sender

    async def _profile_for_family(self, family_id: str) -> dict[str, Any]:
        families = await self._gateway.select(
            "families", columns="created_by", eq={"id": family_id}, limit=1
        )
        owner_id = families[0].get("created_by") if families else None
        if not owner_id:
            return {}
        profiles = await self._gateway.select(
            "pilot_profiles", columns="*", eq={"user_id": str(owner_id)}, limit=1
        )
        return profiles[0] if profiles else {}

    async def _verified_whatsapp(self, family_id: str, member_id: str) -> dict[str, Any] | None:
        rows = await self._gateway.select(
            "whatsapp_links",
            columns="*",
            eq={"family_id": family_id, "member_id": member_id, "is_active": True},
        )
        for row in rows:
            if row.get("verified_at"):
                return row
        return None

    async def _record_delivery(
        self,
        reminder: dict[str, Any],
        channel: str,
        status: str,
        now: datetime,
    ) -> None:
        try:
            await self._gateway.insert(
                "reminder_deliveries",
                {
                    "reminder_id": reminder.get("id"),
                    "family_id": reminder.get("family_id"),
                    "member_id": reminder.get("member_id"),
                    "channel": channel,
                    "status": status,
                    "sent_at": now.astimezone(UTC).isoformat(),
                },
            )
        except Exception as exc:  # noqa: BLE001 - logging must not stop delivery
            logger.warning("Could not save reminder delivery log: %s", type(exc).__name__)

    async def deliver_due(self, *, now: datetime | None = None) -> dict[str, Any]:
        reference = now or datetime.now(UTC)
        local_reference = local_time(reference, self._settings.reminder_timezone)
        today = reference.date().isoformat()
        rows = await self._gateway.select("reminders", columns="*", eq={"is_active": True})
        summary = {
            "due": 0,
            "sent": 0,
            "skipped_opted_out": 0,
            "skipped_quiet_hours": 0,
            "channels": {"email": 0, "whatsapp": 0},
        }
        for reminder in rows:
            raw_next = reminder.get("next_run_at")
            if raw_next:
                try:
                    next_run = datetime.fromisoformat(str(raw_next).replace("Z", "+00:00"))
                    if next_run.tzinfo is None:
                        next_run = next_run.replace(tzinfo=UTC)
                    if next_run > reference:
                        continue
                except ValueError:
                    pass
            last_sent = str(reminder.get("last_delivered_at") or "")
            if last_sent[:10] == today:
                continue
            summary["due"] += 1
            if bool(reminder.get("opted_out")):
                summary["skipped_opted_out"] += 1
                continue
            profile = await self._profile_for_family(str(reminder.get("family_id") or ""))
            if in_quiet_hours(
                local_reference,
                profile.get("quiet_hours_start"),
                profile.get("quiet_hours_end"),
            ):
                summary["skipped_quiet_hours"] += 1
                continue

            sent_any = False
            title = str(reminder.get("title") or "Medicine reminder")
            schedule = str(
                reminder.get("schedule_description") or reminder.get("schedule_cron") or ""
            )
            email = str(profile.get("email") or "").strip()
            if self._email_sender is not None and email and bool(profile.get("email_opt_in", True)):
                ok = await self._email_sender.send(
                    email,
                    f"Arogya Brain reminder: {title}"[:180],
                    f"{title}\n{schedule}\n\nThis is a reminder, not medical advice. "
                    "Talk to your doctor before changing any medicine.",
                )
                await self._record_delivery(
                    reminder, "email", "sent" if ok else "failed", reference
                )
                if ok:
                    summary["channels"]["email"] += 1
                    summary["sent"] += 1
                    sent_any = True

            if (
                self._settings.whatsapp_reminders_enabled
                and self._whatsapp_sender is not None
                and bool(profile.get("whatsapp_opt_in"))
            ):
                link = await self._verified_whatsapp(
                    str(reminder.get("family_id") or ""),
                    str(reminder.get("member_id") or ""),
                )
                if link:
                    ok = await self._whatsapp_sender.send_template(
                        str(link.get("phone") or ""),
                        "medicine_reminder",
                        language="en",
                        body_parameters=[title[:200], schedule[:200]],
                    )
                    await self._record_delivery(
                        reminder, "whatsapp", "sent" if ok else "failed", reference
                    )
                    if ok:
                        summary["channels"]["whatsapp"] += 1
                        summary["sent"] += 1
                        sent_any = True

            if sent_any:
                await self._gateway.update(
                    "reminders",
                    {"last_delivered_at": reference.astimezone(UTC).isoformat()},
                    eq={"id": str(reminder.get("id"))},
                )
        return summary
