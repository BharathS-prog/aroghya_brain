"""Medicine reminder schedules and a background scheduler stub.

Reminders are built from the active medicines of one member with plain rules
(frequency words to times of day). The scheduler stub finds due reminders and
logs them; it sends no Telegram, email, SMS or WhatsApp messages yet.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from ..agents.guidance import is_active_medicine, medicine_name, to_date
from ..agents.state import ReminderScheduleItem

logger = logging.getLogger(__name__)

AS_NEEDED_MARKERS = (
    "as needed",
    "when needed",
    "only for",
    "only when",
    "sos",
    "prn",
)

_TWICE_TIMES = ("09:00", "21:00")
_THRICE_TIMES = ("08:00", "14:00", "20:00")


def _format_time_12h(value: str) -> str:
    hour, minute = value.split(":")
    number = int(hour)
    suffix = "AM" if number < 12 else "PM"
    display_hour = number % 12 or 12
    return f"{display_hour}:{minute} {suffix}"


def infer_reminder_times(frequency: str | None) -> tuple[list[str], bool]:
    """Map a free-text frequency to reminder times and an as-needed flag."""
    text = " ".join((frequency or "").lower().split())
    if any(marker in text for marker in AS_NEEDED_MARKERS):
        return [], True
    if "three" in text or "thrice" in text or "3 times" in text or "3 per day" in text:
        return list(_THRICE_TIMES), False
    if "twice" in text or "two times" in text or "2 times" in text:
        return list(_TWICE_TIMES), False
    if "empty stomach" in text:
        return ["07:00"], False
    if "lunch" in text:
        return ["13:30"], False
    if any(word in text for word in ("night", "bedtime", "dinner")):
        return ["21:00"], False
    if any(word in text for word in ("morning", "breakfast")):
        return ["08:00"], False
    return ["09:00"], False


def _schedule_cron(times: list[str]) -> str:
    if not times:
        return "0 9 * * *"
    hours = sorted({int(value.split(":")[0]) for value in times})
    return f"0 {','.join(str(hour) for hour in hours)} * * *"


def _tamil_time_label(value: str) -> str:
    hour = int(value.split(":")[0])
    if hour < 12:
        return f"காலை {_format_time_12h(value).lower()}"
    return f"மாலை {_format_time_12h(value).lower()}"


def describe_schedule(times: list[str], is_as_needed: bool, language: str) -> str:
    if is_as_needed:
        return (
            "Only when needed, as prescribed"
            if language == "en"
            else "தேவைப்படும்போது மட்டும், மருத்துவர் சொன்னபடி"
        )
    if not times:
        return "As prescribed" if language == "en" else "மருத்துவர் சொன்னபடி"
    if language == "ta":
        labels = " மற்றும் ".join(_tamil_time_label(value) for value in times)
        return f"தினமும் {labels} மணிக்கு"
    labels = " and ".join(_format_time_12h(value) for value in times)
    return f"Every day at {labels}"


def build_reminder_schedule(
    medicines: list[dict[str, Any]],
    *,
    language: str = "en",
    member_name: str = "",
    today: Any = None,
) -> list[ReminderScheduleItem]:
    """Build reminder schedule rows from active medicines (no database calls)."""
    reference = to_date(today) or datetime.now(UTC).date()
    items: list[ReminderScheduleItem] = []
    for medicine in medicines:
        if not is_active_medicine(medicine, reference):
            continue
        name = medicine_name(medicine)
        dosage = str(medicine.get("dosage") or "").strip() or None
        frequency = str(medicine.get("frequency") or "").strip() or None
        times, is_as_needed = infer_reminder_times(frequency)
        title = " ".join(part for part in (member_name, name, dosage or "") if part).strip()
        instructions = frequency or (
            "Take as prescribed" if language == "en" else "மருத்துவர் சொன்னபடி எடுத்துக்கொள்ளுங்கள்"
        )
        items.append(
            ReminderScheduleItem(
                title=title[:200] or name[:200],
                medicine_id=str(medicine["id"]) if medicine.get("id") else None,
                medicine_name=name,
                dosage=dosage,
                frequency=frequency,
                instructions=instructions,
                is_as_needed=is_as_needed,
                times=times,
                schedule_cron=_schedule_cron(times),
                schedule_description=describe_schedule(times, is_as_needed, language),
            )
        )
    return items


class ReminderService:
    """Create one reminder row per active medicine; reuse exact duplicates."""

    def __init__(self, gateway: Any, *, channel: str = "telegram") -> None:
        self._gateway = gateway
        self._channel = channel

    async def create_from_medicines(
        self,
        *,
        family_id: str,
        member_id: str,
        member_name: str,
        medicines: list[dict[str, Any]],
        language: str = "en",
        created_by: str | None = None,
        today: Any = None,
    ) -> list[ReminderScheduleItem]:
        items = build_reminder_schedule(
            medicines,
            language=language,
            member_name=member_name,
            today=today,
        )
        existing_rows = await self._gateway.select(
            "reminders",
            columns="id,title",
            eq={"family_id": family_id, "member_id": member_id},
        )
        existing: dict[str, str] = {
            str(row.get("title") or ""): str(row.get("id") or "") for row in existing_rows
        }
        for item in items:
            title = item.title[:200]
            if title in existing:
                item.reminder_id = existing[title] or None
                continue
            row: dict[str, Any] = {
                "family_id": family_id,
                "member_id": member_id,
                "title": title,
                "reminder_type": "medication",
                "schedule_cron": item.schedule_cron,
                "schedule_description": item.schedule_description[:200],
                "channel": self._channel,
                "is_active": True,
            }
            if created_by:
                row["created_by"] = created_by
            inserted = await self._gateway.insert("reminders", row)
            if inserted:
                reminder_id = str(inserted[0].get("id") or "") or None
                item.reminder_id = reminder_id
                existing[title] = reminder_id or ""
        return items


class ReminderSchedulerStub:
    """Background scheduler placeholder. It finds due rows and sends nothing."""

    def __init__(self, gateway: Any | None = None) -> None:
        self._gateway = gateway

    async def due_reminders(
        self, gateway: Any | None = None, *, now: datetime | None = None
    ) -> list[dict[str, Any]]:
        target = gateway or self._gateway
        if target is None:
            return []
        reference = now or datetime.now(UTC)
        rows = await target.select("reminders", columns="*", eq={"is_active": True})
        due: list[dict[str, Any]] = []
        for row in rows:
            raw = row.get("next_run_at")
            if not raw:
                continue
            try:
                next_run = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
            except ValueError:
                continue
            if next_run.tzinfo is None:
                next_run = next_run.replace(tzinfo=UTC)
            if next_run <= reference:
                due.append(row)
        return due

    async def run_once(
        self, gateway: Any | None = None, *, now: datetime | None = None
    ) -> dict[str, Any]:
        due = await self.due_reminders(gateway, now=now)
        logger.info(
            "Reminder scheduler stub found %d due reminder(s); external delivery is not enabled.",
            len(due),
        )
        return {
            "due": len(due),
            "sent": 0,
            "channels": ["telegram", "email"],
            "sms_or_whatsapp_enabled": False,
            "note": "Background scheduler stub. No SMS or WhatsApp messages are sent.",
        }
