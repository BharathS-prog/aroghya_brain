"""Deterministic lab-report parser (Phase 2).

Reads plain text (from a text file or OCR) and extracts the test name, value,
unit, reference range and flag for a fixed list of common Indian lab tests.

Safety rules:

* the parser only reads what is printed; it never diagnoses;
* the flag is taken from the report when the report prints one (HIGH / LOW /
  NORMAL); otherwise it is a simple comparison with the printed reference
  range, and "unknown" when there is no range;
* no result is ever invented: a test appears only when the text contains it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime


@dataclass(frozen=True)
class KnownTest:
    name: str
    code: str
    aliases: tuple[str, ...]
    default_unit: str | None = None


# Aliases are lowercase and matched at the start of a line (longest alias wins).
KNOWN_TESTS: tuple[KnownTest, ...] = (
    KnownTest("Hemoglobin", "HGB", ("hemoglobin", "haemoglobin"), "g/dL"),
    KnownTest("Total WBC Count", "WBC", ("total wbc count", "wbc count", "total leucocyte count", "total leukocyte count", "wbc", "tlc"), "/cumm"),
    KnownTest("Platelet Count", "PLT", ("platelet count", "platelets"), "lakh/cumm"),
    KnownTest("Fasting Blood Sugar", "FBS", ("fasting blood sugar", "fasting blood glucose", "fasting plasma glucose", "fasting sugar", "fbs", "fpg"), "mg/dL"),
    KnownTest("HbA1c", "HBA1C", ("glycated hemoglobin", "glycated haemoglobin", "hba1c", "hb a1c"), "%"),
    KnownTest("Estimated Average Glucose", "EAG", ("estimated average glucose", "eag"), "mg/dL"),
    KnownTest("Total Cholesterol", "TC", ("total cholesterol", "cholesterol total", "tc"), "mg/dL"),
    KnownTest("LDL Cholesterol", "LDL", ("ldl cholesterol", "ldl-c", "ldl c", "ldl"), "mg/dL"),
    KnownTest("HDL Cholesterol", "HDL", ("hdl cholesterol", "hdl-c", "hdl c", "hdl"), "mg/dL"),
    KnownTest("Triglycerides", "TG", ("triglycerides", "triglyceride", "tg"), "mg/dL"),
    KnownTest("Serum Creatinine", "CREAT", ("serum creatinine", "creatinine"), "mg/dL"),
    KnownTest("eGFR (CKD-EPI)", "EGFR", ("egfr (ckd-epi)", "estimated gfr", "egfr", "gfr"), "mL/min/1.73m2"),
    KnownTest("Thyroid Stimulating Hormone (TSH)", "TSH", ("thyroid stimulating hormone (tsh)", "thyroid stimulating hormone", "tsh"), "mIU/L"),
    KnownTest("Free T4 (FT4)", "FT4", ("free t4 (ft4)", "free t4", "free thyroxine", "ft4"), "ng/dL"),
    KnownTest("Free T3 (FT3)", "FT3", ("free t3 (ft3)", "free t3", "free triiodothyronine", "ft3"), "pg/mL"),
    KnownTest("Anti-TPO Antibodies", "ANTITPO", ("anti-tpo antibodies", "anti-tpo antibody", "anti-tpo", "anti tpo", "tpo antibodies"), "IU/mL"),
    KnownTest("Total Bilirubin", "TBIL", ("total bilirubin", "bilirubin total"), "mg/dL"),
    KnownTest("SGOT (AST)", "AST", ("sgot (ast)", "aspartate aminotransferase", "sgot", "ast"), "U/L"),
    KnownTest("SGPT (ALT)", "ALT", ("sgpt (alt)", "alanine aminotransferase", "sgpt", "alt"), "U/L"),
    KnownTest("Alkaline Phosphatase", "ALP", ("alkaline phosphatase", "alp"), "U/L"),
    KnownTest("Serum Uric Acid", "UA", ("serum uric acid", "uric acid"), "mg/dL"),
    KnownTest("Vitamin D (25-OH)", "VITD", ("vitamin d (25-oh)", "25-oh vitamin d", "25 hydroxy vitamin d", "vitamin d"), "ng/mL"),
    KnownTest("Vitamin B12", "VITB12", ("vitamin b12", "vitamin b-12", "b12"), "pg/mL"),
    KnownTest("Serum Sodium", "NA", ("serum sodium", "sodium"), "mmol/L"),
    KnownTest("Serum Potassium", "K", ("serum potassium", "potassium"), "mmol/L"),
    KnownTest("Serum Calcium", "CA", ("serum calcium", "calcium"), "mg/dL"),
    KnownTest("ESR", "ESR", ("erythrocyte sedimentation rate", "esr"), "mm/hr"),
    KnownTest("PCV (Hematocrit)", "HCT", ("hematocrit", "haematocrit", "pcv", "hct"), "%"),
    KnownTest("MCV", "MCV", ("mean corpuscular volume", "mcv"), "fL"),
    KnownTest("MCH", "MCH", ("mean corpuscular hemoglobin", "mean corpuscular haemoglobin", "mch"), "pg"),
    KnownTest("MCHC", "MCHC", ("mean corpuscular hemoglobin concentration", "mchc"), "g/dL"),
    KnownTest("Total Protein", "TP", ("serum total protein", "total protein"), "g/dL"),
    KnownTest("Albumin", "ALB", ("serum albumin", "albumin"), "g/dL"),
    KnownTest("Neutrophils", "NEUT", ("neutrophils", "neutrophil"), "%"),
    KnownTest("Lymphocytes", "LYMPH", ("lymphocytes", "lymphocyte"), "%"),
)

_ALIAS_INDEX: list[tuple[str, KnownTest]] = sorted(
    ((alias, test) for test in KNOWN_TESTS for alias in test.aliases),
    key=lambda item: len(item[0]),
    reverse=True,
)

_TRAILING_ALIAS_RE = re.compile(r"^\s*\([A-Za-z0-9 /\-]{1,16}\)\s*")
_VALUE_RE = re.compile(r"^\s*(\d[\d,]*(?:\.\d+)?)\b\s*(.*)$")
_FLAG_RE = re.compile(
    r"(?<![A-Za-z])(critical\s+high|critical\s+low|high|low|normal|abnormal)(?![A-Za-z])",
    re.IGNORECASE,
)
_RANGE_BETWEEN_RE = re.compile(
    r"(\d[\d,]*(?:\.\d+)?)\s*(?:-|–|—|to)\s*(\d[\d,]*(?:\.\d+)?)"
)
_RANGE_LT_RE = re.compile(r"(?:<=|<|less than|upto|up to)\s*(\d[\d,]*(?:\.\d+)?)", re.IGNORECASE)
_RANGE_GT_RE = re.compile(r"(?:>=|>|greater than|more than)\s*(\d[\d,]*(?:\.\d+)?)", re.IGNORECASE)

_FLAG_MAP = {
    "critical high": "critical_high",
    "critical low": "critical_low",
    "high": "high",
    "low": "low",
    "normal": "normal",
    "abnormal": "unknown",
}

_DATE_VALUE = (
    r"(\d{1,2}[-/ ](?:[A-Za-z]{3,9}|\d{1,2})[-/ ]\d{2,4}"
    r"|\d{4}-\d{2}-\d{2})"
)
_DATE_LABELS = ("sample date", "collection date", "report date", "date")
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


@dataclass
class ParsedLabResult:
    test_name: str
    test_code: str
    value_numeric: float
    unit: str | None
    reference_low: float | None
    reference_high: float | None
    reference_text: str | None
    flag: str


def _to_number(raw: str) -> float | None:
    try:
        return float(raw.replace(",", ""))
    except (TypeError, ValueError):
        return None


def _match_test(line: str) -> tuple[KnownTest, str] | None:
    lowered = line.lower()
    for alias, test in _ALIAS_INDEX:
        if lowered.startswith(alias):
            rest = line[len(alias):]
            if not rest or not rest[0].isalnum():
                return test, rest
    return None


def _clean_unit(unit_part: str) -> str | None:
    first = re.split(r"\s{2,}", unit_part.strip())[0].strip()
    first = first.strip(":-").strip()
    if first in ("", "-", "–", "—"):
        return None
    if len(first) > 24:
        return None
    return first


def _derive_flag(
    value: float,
    low: float | None,
    high: float | None,
    explicit: str | None,
) -> str:
    if explicit:
        return explicit
    if low is not None and high is not None:
        if value < low:
            return "low"
        if value > high:
            return "high"
        return "normal"
    if high is not None:
        return "high" if value > high else "normal"
    if low is not None:
        return "low" if value < low else "normal"
    return "unknown"


def _parse_value(test: KnownTest, rest: str) -> ParsedLabResult | None:
    # Some reports put the short form in brackets between name and value,
    # for example "Fasting Blood Sugar (FBS)    142  mg/dL ...".
    rest = _TRAILING_ALIAS_RE.sub(" ", rest, count=1)
    value_match = _VALUE_RE.match(rest)
    if not value_match:
        return None

    value = _to_number(value_match.group(1))
    if value is None:
        return None
    after_value = value_match.group(2)

    explicit_flag: str | None = None
    flag_match = _FLAG_RE.search(after_value)
    if flag_match:
        explicit_flag = _FLAG_MAP.get(re.sub(r"\s+", " ", flag_match.group(1).lower()))
        after_value = (
            after_value[: flag_match.start()] + "   " + after_value[flag_match.end():]
        )

    candidates: list[tuple[str, re.Match[str]]] = []
    for kind, pattern in (
        ("between", _RANGE_BETWEEN_RE),
        ("lt", _RANGE_LT_RE),
        ("gt", _RANGE_GT_RE),
    ):
        found = pattern.search(after_value)
        if found:
            candidates.append((kind, found))

    reference_low: float | None = None
    reference_high: float | None = None
    reference_text: str | None = None

    if candidates:
        kind, match = min(candidates, key=lambda item: item[1].start())
        unit_part = after_value[: match.start()]
        if kind == "between":
            reference_low = _to_number(match.group(1))
            reference_high = _to_number(match.group(2))
            reference_text = f"{match.group(1).replace(',', '')} - {match.group(2).replace(',', '')}"
        elif kind == "lt":
            reference_high = _to_number(match.group(1))
            reference_text = f"< {match.group(1).replace(',', '')}"
        else:
            reference_low = _to_number(match.group(1))
            reference_text = f"> {match.group(1).replace(',', '')}"
    else:
        unit_part = after_value

    unit = _clean_unit(unit_part) or test.default_unit
    flag = _derive_flag(value, reference_low, reference_high, explicit_flag)

    return ParsedLabResult(
        test_name=test.name,
        test_code=test.code,
        value_numeric=value,
        unit=unit,
        reference_low=reference_low,
        reference_high=reference_high,
        reference_text=reference_text,
        flag=flag,
    )


def parse_lab_results(text: str) -> list[ParsedLabResult]:
    """Extract known lab tests from report text.

    Handles single-line rows ("HbA1c 7.8 % 4.0 - 5.6 HIGH") and wrapped rows
    where the test name is on one line and the values on the next line (a
    common OCR layout).
    """
    results: list[ParsedLabResult] = []
    pending: KnownTest | None = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            pending = None
            continue
        if len(line) > 200:
            pending = None
            continue

        matched = _match_test(line)
        if matched:
            test, rest = matched
            if rest.strip():
                parsed = _parse_value(test, rest)
                if parsed is not None:
                    results.append(parsed)
                    pending = None
                    continue
            pending = test
            continue

        if pending is not None:
            parsed = _parse_value(pending, " " + line)
            pending = None
            if parsed is not None:
                results.append(parsed)

    return results


def find_report_date(text: str) -> date | None:
    """Find the report or sample date printed on a document, if any."""
    for label in _DATE_LABELS:
        pattern = re.compile(rf"\b{label}\s*[:\-]\s*{_DATE_VALUE}", re.IGNORECASE)
        for match in pattern.finditer(text):
            raw = match.group(1).strip()
            normalized = raw.replace("/", "-") if re.match(r"^\d{1,2}/\d{1,2}/\d{2,4}$", raw) else raw
            for fmt in _DATE_FORMATS:
                try:
                    return datetime.strptime(normalized, fmt).date()
                except ValueError:
                    continue
    return None
