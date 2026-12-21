"""Reminder schedule tests: times, as-needed, storage and scheduler stub."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.services.reminders import (
    ReminderSchedulerStub,
    ReminderService,
    build_reminder_schedule,
    infer_reminder_times,
)
from tests.conftest import FAMILY_ID, MEMBER_APPA

pytestmark = pytest.mark.anyio

TODAY = datetime(2026, 12, 20, tzinfo=UTC).date()


def _medicine(**overrides):
    data = {
        "id": "med-1",
        "family_id": FAMILY_ID,
        "member_id": MEMBER_APPA,
        "name": "Metformin",
        "dosage": "500 mg",
        "frequency": "Twice daily after food",
        "is_active": True,
    }
    data.update(overrides)
    return data


def test_frequency_words_map_to_times():
    assert infer_reminder_times("Twice daily after food") == (["09:00", "21:00"], False)
    assert infer_reminder_times("Three times a day after food") == (
        ["08:00", "14:00", "20:00"],
        False,
    )
    assert infer_reminder_times("Once daily on empty stomach") == (["07:00"], False)
    assert infer_reminder_times("Once daily in the morning after breakfast") == (
        ["08:00"],
        False,
    )
    assert infer_reminder_times("Once daily after lunch") == (["13:30"], False)
    assert infer_reminder_times("Once daily at night") == (["21:00"], False)
    assert infer_reminder_times("Only for severe knee pain, max 3 per day after food") == (
        [],
        True,
    )
    assert infer_reminder_times("As needed for pain") == ([], True)
    assert infer_reminder_times(None) == (["09:00"], False)


def test_schedule_skips_inactive_and_ended_medicines_and_speaks_tamil():
    medicines = [
        _medicine(),
        _medicine(id="med-2", name="Old", is_active=False),
        _medicine(id="med-3", name="Ended", end_date="2025-01-01"),
        _medicine(
            id="med-4",
            name="Paracetamol",
            dosage="650 mg",
            frequency="Only for severe knee pain, max 3 per day after food",
        ),
    ]

    english = build_reminder_schedule(medicines, language="en", member_name="Appa", today=TODAY)
    assert [item.medicine_name for item in english] == ["Metformin", "Paracetamol"]
    metformin = english[0]
    assert metformin.title == "Appa Metformin 500 mg"
    assert metformin.times == ["09:00", "21:00"]
    assert metformin.schedule_cron == "0 9,21 * * *"
    assert metformin.is_as_needed is False
    assert "9:00 AM and 9:00 PM" in metformin.schedule_description
    paracetamol = english[1]
    assert paracetamol.is_as_needed is True
    assert paracetamol.times == []
    assert "Only when needed" in paracetamol.schedule_description

    tamil = build_reminder_schedule(medicines[:1], language="ta", member_name="Appa", today=TODAY)
    assert "தினமும்" in tamil[0].schedule_description
    assert "மணிக்கு" in tamil[0].schedule_description


async def test_reminder_service_creates_rows_once(fake_gateway):
    service = ReminderService(fake_gateway)
    medicines = [
        _medicine(),
        _medicine(
            id="med-2",
            name="Amlodipine",
            dosage="5 mg",
            frequency="Once daily in the morning after breakfast",
        ),
    ]

    first = await service.create_from_medicines(
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        member_name="Appa",
        medicines=medicines,
        language="en",
        created_by="d0000000-0000-4000-8000-000000000001",
        today=TODAY,
    )
    second = await service.create_from_medicines(
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        member_name="Appa",
        medicines=medicines,
        language="en",
        created_by="d0000000-0000-4000-8000-000000000001",
        today=TODAY,
    )

    rows = fake_gateway.tables["reminders"]
    assert len(rows) == 2
    assert len(first) == len(second) == 2
    assert all(item.reminder_id for item in first)
    assert [item.reminder_id for item in first] == [item.reminder_id for item in second]
    assert {row["reminder_type"] for row in rows} == {"medication"}
    assert {row["title"] for row in rows} == {
        "Appa Metformin 500 mg",
        "Appa Amlodipine 5 mg",
    }
    assert all(row["channel"] == "telegram" for row in rows)
    assert all(row["created_by"] == "d0000000-0000-4000-8000-000000000001" for row in rows)


async def test_scheduler_stub_finds_due_reminders_and_sends_nothing(fake_gateway):
    now = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
    fake_gateway.add(
        "reminders",
        id="rem-due",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        title="Due reminder",
        is_active=True,
        next_run_at=(now - timedelta(minutes=5)).isoformat(),
    )
    fake_gateway.add(
        "reminders",
        id="rem-later",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        title="Later reminder",
        is_active=True,
        next_run_at=(now + timedelta(hours=2)).isoformat(),
    )
    fake_gateway.add(
        "reminders",
        id="rem-off",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        title="Inactive reminder",
        is_active=False,
        next_run_at=(now - timedelta(hours=1)).isoformat(),
    )
    stub = ReminderSchedulerStub(fake_gateway)

    due = await stub.due_reminders(now=now)
    assert [row["id"] for row in due] == ["rem-due"]

    result = await stub.run_once(now=now)
    assert result["due"] == 1
    assert result["sent"] == 0
    assert result["sms_or_whatsapp_enabled"] is False
    assert "stub" in result["note"].lower()
    assert fake_gateway.tables.get("notifications", []) == []
