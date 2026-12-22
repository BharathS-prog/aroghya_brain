"""Deterministic rule-based extraction used when no LLM is available.

It reads printed rows only. It never guesses a value, never diagnoses and
never follows instruction-like text. The Lab Expert agent classifies the
returned values afterwards.
"""

from __future__ import annotations

import re
from datetime import date, datetime

from .state import ExtractedDocument, LabValue, Medicine

_ROW_RE = re.compile(
    r"^\s*(?P<name>[A-Za-z][A-Za-z0-9()/.+\- ]{1,59}?)\s+"
    r"(?P<value>\d[\d,]*(?:\.\d+)?)\s+(?P<rest>\S.*?)\s*$"
)
_WRAPPED_ROW_RE = re.compile(r"^\s*(?P<value>\d[\d,]*(?:\.\d+)?)\s+(?P<rest>\S.*?)\s*$")
_NAME_ONLY_RE = re.compile(r"^[A-Za-z][A-Za-z0-9()/.+\- ]{2,70}$")

_FLAG_RE = re.compile(
    r"(?<![A-Za-z])(critical\s+high|critical\s+low|high|low|normal|abnormal)(?![A-Za-z])",
    re.IGNORECASE,
)
_RANGE_BETWEEN_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(?:-|–|—|to)\s*(\d[\d,]*(?:\.\d+)?)")
_RANGE_LT_RE = re.compile(r"(?:<=|<|less than|upto|up to)\s*(\d[\d,]*(?:\.\d+)?)", re.IGNORECASE)
_RANGE_GT_RE = re.compile(r"(?:>=|>|greater than|more than)\s*(\d[\d,]*(?:\.\d+)?)", re.IGNORECASE)
_UNIT_START_RE = re.compile(
    r"^(?:g/dL|mg/dL|/cumm|lakh/cumm|%|mL/min(?:/1\.73m2)?|mIU/L|µIU/mL|uIU/mL|ng/dL|"
    r"pg/mL|ng/mL|IU/mL|mmol/L|U/L|fL|pg|mm/hr|g/L|mg/L|mEq/L|10\^3/µL|/µL)(?:\s|$)",
    re.IGNORECASE,
)

_DATE_LABELS = ("report date", "sample date", "collection date", "date")
_DATE_PATTERN = r"(\d{1,2}[-/ ](?:[A-Za-z]{3,9}|\d{1,2})[-/ ]\d{2,4}|\d{4}-\d{2}-\d{2})"
_DATE_FORMATS = (
    "%d-%b-%Y",
    "%d %b %Y",
    "%d-%b-%y",
    "%d %b %y",
    "%d-%B-%Y",
    "%d %B %Y",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d/%m/%y",
    "%d-%m-%y",
    "%Y-%m-%d",
)

_PATIENT_NAME_RE = re.compile(r"(?:Patient\s+)?Name\s*:\s*(.+)", re.IGNORECASE)
_AGE_SEX_RE = re.compile(r"Age\s*/\s*Sex\s*:\s*(\d{1,3})\s*Years?\s*/\s*([A-Za-z]+)", re.IGNORECASE)
_MED_LINE_RE = re.compile(
    r"^\s*\d+[.)]\s+(?:(?:Tab|Tablet|Cap|Capsule|Syp|Syrup|Inj)\.?\s+)?(.+?)\s*$",
    re.IGNORECASE,
)
_MED_DOSE_RE = re.compile(
    r"^(?P<name>[A-Za-z][A-Za-z0-9 +\-/]*?)\s+"
    r"(?P<dosage>\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|IU))\b(?P<rest>.*)$",
    re.IGNORECASE,
)
_MED_FREQUENCY_STARTS = (
    "once",
    "twice",
    "thrice",
    "daily",
    "every",
    "morning",
    "afternoon",
    "evening",
    "night",
    "after",
    "before",
    "with",
    "only",
    "when",
    "as needed",
    "sos",
    "stat",
)
_TAMIL_RE = re.compile(r"[\u0B80-\u0BFF]")

_IGNORE_NAME_PARTS = (
    "test",
    "result",
    "reference",
    "patient",
    "sample",
    "report",
    "complete blood",
    "lipid profile",
    "renal function",
    "thyroid function",
    "interpretation",
    "remarks",
    "advice",
    "complaints",
    "diagnosis",
)


def _to_number(raw: str) -> float | None:
    try:
        return float(raw.replace(",", ""))
    except (TypeError, ValueError):
        return None


def _clean_unit(unit_part: str) -> str | None:
    first = re.split(r"\s{2,}", unit_part.strip())[0].strip().strip(":-").strip()
    if first in {"", "-", "–", "—"} or len(first) > 40:
        return None
    return first


def _looks_like_lab_rest(rest: str) -> bool:
    stripped = rest.strip()
    if not stripped:
        return False
    if (
        _FLAG_RE.search(stripped)
        or _RANGE_BETWEEN_RE.search(stripped)
        or _RANGE_LT_RE.search(stripped)
        or _RANGE_GT_RE.search(stripped)
    ):
        return True
    return bool(_UNIT_START_RE.match(stripped))


def _parse_lab_rest(name: str, raw_value: str, rest: str) -> LabValue | None:
    value = _to_number(raw_value)
    if value is None or not _looks_like_lab_rest(rest):
        return None
    cleaned_name = " ".join(name.split()).strip(" .:-")
    lowered = cleaned_name.lower()
    ignored = lowered.startswith("reg.") or any(
        lowered == part or lowered.startswith(part + " ") for part in _IGNORE_NAME_PARTS
    )
    if not cleaned_name or ignored:
        return None

    remainder = rest
    flag_match = _FLAG_RE.search(remainder)
    if flag_match:
        remainder = remainder[: flag_match.start()] + "   " + remainder[flag_match.end() :]

    candidates: list[tuple[str, re.Match[str]]] = []
    for kind, pattern in (
        ("between", _RANGE_BETWEEN_RE),
        ("lt", _RANGE_LT_RE),
        ("gt", _RANGE_GT_RE),
    ):
        found = pattern.search(remainder)
        if found:
            candidates.append((kind, found))

    reference_low: float | None = None
    reference_high: float | None = None
    reference_text: str | None = None
    if candidates:
        kind, match = min(candidates, key=lambda item: item[1].start())
        unit_part = remainder[: match.start()]
        if kind == "between":
            reference_low = _to_number(match.group(1))
            reference_high = _to_number(match.group(2))
            reference_text = (
                f"{match.group(1).replace(',', '')} - {match.group(2).replace(',', '')}"
            )
        elif kind == "lt":
            reference_high = _to_number(match.group(1))
            reference_text = f"< {match.group(1).replace(',', '')}"
        else:
            reference_low = _to_number(match.group(1))
            reference_text = f"> {match.group(1).replace(',', '')}"
    else:
        unit_part = remainder

    unit = _clean_unit(unit_part)
    return LabValue(
        test_name=cleaned_name[:160],
        value_numeric=value,
        unit=unit,
        reference_low=reference_low,
        reference_high=reference_high,
        reference_text=reference_text,
        classification="unknown",
    )


def _looks_like_test_name(line: str) -> bool:
    stripped = line.strip()
    if not _NAME_ONLY_RE.match(stripped):
        return False
    lowered = stripped.lower()
    if lowered.startswith(("rx", "advice", "remarks", "note", "follow")):
        return False
    return True


def _parse_date(text: str) -> date | None:
    for label in _DATE_LABELS:
        pattern = re.compile(rf"\b{re.escape(label)}\s*:\s*{_DATE_PATTERN}", re.IGNORECASE)
        for match in pattern.finditer(text):
            raw = match.group(1).strip()
            normalized = (
                raw.replace("/", "-") if re.match(r"^\d{1,2}/\d{1,2}/\d{2,4}$", raw) else raw
            )
            for fmt in _DATE_FORMATS:
                try:
                    return datetime.strptime(normalized, fmt).date()
                except ValueError:
                    continue
    return None


def _parse_medicines(lines: list[str]) -> list[Medicine]:
    medicines: list[Medicine] = []
    for index, line in enumerate(lines):
        match = _MED_LINE_RE.match(line)
        if not match:
            continue
        dose = _MED_DOSE_RE.match(match.group(1).strip())
        if not dose:
            continue
        name = " ".join(dose.group("name").split()).strip(" .:-")
        if not name:
            continue
        dosage = " ".join(dose.group("dosage").split())
        rest = " ".join(dose.group("rest").split()).strip()
        frequency: str | None = None
        if rest:
            # A single line can be "500 mg - Twice daily after food". A
            # strength continuation such as "500 mg + Vitamin D3 250 IU"
            # stays in the dosage. The frequency may still be on the next line.
            if rest.startswith(("+", "/")):
                dosage = f"{dosage} {rest}".strip()[:120]
            else:
                candidate = rest.lstrip(" -–—:;,.").strip()
                if rest[0] in "-–—:;,." or candidate.lower().startswith(_MED_FREQUENCY_STARTS):
                    frequency = candidate[:200] or None
                else:
                    dosage = f"{dosage} {rest}".strip()[:120]
        if frequency is None and index + 1 < len(lines):
            next_line = lines[index + 1].strip()
            if (
                next_line
                and not next_line[0].isdigit()
                and not _MED_LINE_RE.match(next_line)
                and not next_line.endswith(":")
                and len(next_line) <= 200
            ):
                frequency = " ".join(next_line.split())
        medicines.append(
            Medicine(
                name=name[:160],
                dosage=dosage[:120],
                frequency=frequency,
                route="oral",
                is_active=True,
                confirmed_by_user=False,
            )
        )
    return medicines


def _parse_lab_values(lines: list[str]) -> list[LabValue]:
    values: list[LabValue] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        row = _ROW_RE.match(line)
        if row:
            parsed = _parse_lab_rest(row.group("name"), row.group("value"), row.group("rest"))
            if parsed is not None:
                values.append(parsed)
                index += 1
                continue

        if _looks_like_test_name(line) and index + 1 < len(lines):
            wrapped = _WRAPPED_ROW_RE.match(lines[index + 1])
            if wrapped:
                parsed = _parse_lab_rest(
                    line.strip(), wrapped.group("value"), wrapped.group("rest")
                )
                if parsed is not None:
                    values.append(parsed)
                    index += 2
                    continue
        index += 1
    return values


def rule_extract_document(text: str) -> ExtractedDocument:
    """Build an ExtractedDocument from printed text with no LLM."""
    lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    lab_values = _parse_lab_values(lines)
    medicines = _parse_medicines(lines)
    doc_date = _parse_date(text or "")

    patient_name: str | None = None
    patient_age: int | None = None
    patient_gender: str | None = None
    for line in lines:
        if patient_name is None:
            name_match = _PATIENT_NAME_RE.search(line)
            if name_match and "lab" not in line.lower()[:20]:
                patient_name = " ".join(name_match.group(1).split())[:160] or None
        if patient_age is None:
            age_match = _AGE_SEX_RE.search(line)
            if age_match:
                patient_age = min(130, int(age_match.group(1)))
                patient_gender = age_match.group(2).strip().lower()[:32]

    lowered_text = (text or "").lower()
    has_rx_heading = re.search(r"(?im)^\s*rx\s*$", text or "") is not None
    has_medicine_line = (
        re.search(r"(?im)^\s*\d+[.)]\s*(?:tab|tablet|cap|capsule|syp|syrup|inj)\.?\s", text or "")
        is not None
    )
    if lab_values:
        doc_type = "lab_report"
    elif has_rx_heading or has_medicine_line or "prescription" in lowered_text:
        doc_type = "prescription"
    elif any(word in lowered_text for word in ("lab", "diagnostic", "pathology")):
        doc_type = "lab_report"
    else:
        doc_type = "other"

    language = "ta" if _TAMIL_RE.search(text or "") else "en"
    return ExtractedDocument(
        doc_type=doc_type,
        doc_date=doc_date,
        language=language,
        patient_name=patient_name,
        patient_age=patient_age,
        patient_gender=patient_gender,
        lab_values=lab_values,
        medicines=medicines,
        findings=[],
        overall_ocr_confidence=0.0,
        status="uploaded",
    )
