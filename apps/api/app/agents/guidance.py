"""Shared wording guard and small clinical helpers for Phase 5 agents.

All health text in the API is guidance only. It must never diagnose, prescribe
or predict a disease. These helpers keep that rule in one place.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

GUIDANCE_LINE_EN = "This is guidance, not a diagnosis. Please talk to your doctor."
GUIDANCE_LINE_TA = "இது வழிகாட்டி மட்டுமே; நோய் கண்டறிதல் அல்ல. உங்கள் மருத்துவரிடம் பேசுங்கள்."
GENERAL_INFORMATION_LABEL = "general information"

# Assertions, prescriptions and disease predictions that must never be written.
FORBIDDEN_MEDICAL_PHRASES: tuple[str, ...] = (
    "you have",
    "you likely have",
    "you probably have",
    "diagnosed with",
    "diagnose",
    "diagnosis of",
    "suffers from",
    "suffering from",
    "will develop",
    "likely to develop",
    "you will get",
    "predicts",
    "predicted",
    "prediction",
    "confirms that",
    "proves that",
    "prescribe",
    "prescription for",
    "you should take",
    "you must take",
    "stop taking",
    "increase the dose",
    "decrease the dose",
    "change the dose",
    "double the dose",
    "cure",
    "treats",
    "treatment for",
    "நோய் உள்ளது",
    "நோய் கண்டறியப்பட்டது",
)


def contains_forbidden_medical_wording(text: str) -> str | None:
    """Return the first forbidden phrase in ``text``, or None when safe."""
    lowered = " ".join((text or "").lower().split())
    for phrase in FORBIDDEN_MEDICAL_PHRASES:
        if phrase in lowered:
            return phrase
    return None


def is_safe_guidance_text(text: str) -> bool:
    """True when the text is non-empty and has no diagnostic wording."""
    cleaned = (text or "").strip()
    if not cleaned:
        return False
    return contains_forbidden_medical_wording(cleaned) is None


def to_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


def member_age_on(date_of_birth: Any, on_date: date | None = None) -> int | None:
    """Whole years between date of birth and a reference date."""
    born = to_date(date_of_birth)
    reference = on_date or date.today()
    if born is None:
        return None
    years = reference.year - born.year - ((reference.month, reference.day) < (born.month, born.day))
    if years < 0 or years > 130:
        return None
    return years


def string_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if item is not None and str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def normalize_text(value: Any) -> str:
    text = str(value or "").lower().replace("_", " ").replace("-", " ")
    return " ".join(text.split())


def condition_matches(conditions: list[str], expected: tuple[str, ...] | list[str]) -> bool:
    if not expected:
        return True
    normalized = [normalize_text(item) for item in conditions if normalize_text(item)]
    for item in expected:
        needle = normalize_text(item)
        if not needle:
            continue
        for actual in normalized:
            if needle in actual or (len(actual) >= 4 and actual in needle):
                return True
    return False


def parse_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"true", "1", "yes", "y"}:
        return True
    if text in {"false", "0", "no", "n", ""}:
        return False
    return default


def is_active_medicine(medicine: dict[str, Any], today: date | None = None) -> bool:
    reference = today or date.today()
    if not parse_bool(medicine.get("is_active"), True):
        return False
    end_date = to_date(medicine.get("end_date"))
    if end_date is not None and end_date < reference:
        return False
    return True


def member_display_name(member: dict[str, Any]) -> str:
    name = member.get("display_name") or member.get("nickname") or "Family member"
    return str(name).strip() or "Family member"


def medicine_name(medicine: dict[str, Any]) -> str:
    name = medicine.get("name") or "Medicine"
    return str(name).strip() or "Medicine"
