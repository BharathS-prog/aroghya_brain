"""Care Action agent: bilingual care plan with cited guidance and reminders.

Every medical statement carries a knowledge-base citation chunk ID, or it is
labelled "general information". Follow-up tests come from
``data/follow_ups.json`` rules. The output is guidance for the doctor visit,
never a diagnosis, prescription or disease prediction.
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from ..services.rag import NO_RELIABLE_REFERENCE, RAGService
from ..services.reminders import build_reminder_schedule
from .guidance import (
    GENERAL_INFORMATION_LABEL,
    GUIDANCE_LINE_EN,
    GUIDANCE_LINE_TA,
    condition_matches,
    is_active_medicine,
    medicine_name,
    member_age_on,
    member_display_name,
    normalize_text,
    string_list,
    to_date,
)
from .lab_expert import LabRangeTable, classify_with_rule, get_range_table, select_range
from .state import (
    AgentResult,
    CarePlanOutput,
    CareStatement,
    Citation,
    Classification,
    SuggestedTest,
    TrendItem,
)
from .trend_risk import compute_trends_for_member, risk_label_for

logger = logging.getLogger(__name__)

FOLLOW_UPS_PATH = Path(__file__).resolve().parents[2] / "data" / "follow_ups.json"

FLAG_PHRASES: dict[str, dict[str, str]] = {
    "en": {
        "low": "below the usual range",
        "normal": "within the usual range",
        "borderline": "near the edge of the usual range",
        "high": "above the usual range",
        "critical": "at a critical level, so show this to a doctor soon",
        "unknown": "not compared with a reference range",
    },
    "ta": {
        "low": "சாதாரண வரம்பை விடக் குறைவு",
        "normal": "சாதாரண வரம்பில்",
        "borderline": "சாதாரண வரம்பின் எல்லைக்கு அருகில்",
        "high": "சாதாரண வரம்பை விட அதிகம்",
        "critical": "மிக ஆபத்தான அளவு, விரைவில் மருத்துவரிடம் காட்டுங்கள்",
        "unknown": "வரம்புடன் ஒப்பிட முடியவில்லை",
    },
}

DIRECTION_WORDS: dict[str, dict[str, str]] = {
    "en": {
        "rising": "rising",
        "falling": "falling",
        "stable": "stable",
        "not_enough_history": "not enough history",
    },
    "ta": {
        "rising": "அதிகரித்து வருகிறது",
        "falling": "குறைந்து வருகிறது",
        "stable": "அதே அளவில் உள்ளது",
        "not_enough_history": "போதுமான பழைய முடிவுகள் இல்லை",
    },
}

CONDITION_TAMIL: dict[str, str] = {
    "type 2 diabetes": "நீரிழிவு (டைப் 2)",
    "diabetes": "நீரிழிவு",
    "hypertension": "உயர் இரத்த அழுத்தம்",
    "hypothyroidism": "தைராய்டு குறைபாடு",
    "mild anemia": "லேசான இரத்த சோகை",
    "osteoarthritis": "மூட்டு தேய்மானம்",
    "ckd stage 3": "சிறுநீரக செயல்பாடு குறைவு (நிலை 3)",
    "dyslipidemia": "கொழுப்பு அதிகரிப்பு",
    "allergic rhinitis": "ஒவ்வாமை மூக்கு அடைப்பு",
}

_FLAG_RANK: dict[str, int] = {
    "critical": 5,
    "high": 4,
    "low": 3,
    "borderline": 2,
    "normal": 1,
    "unknown": 0,
}


@dataclass(frozen=True)
class FollowUpRule:
    id: str
    conditions: tuple[str, ...]
    tests: tuple[str, ...]
    flags: tuple[str, ...]
    medicines_any: tuple[str, ...]
    name_en: str
    name_ta: str
    timing_en: str
    timing_ta: str
    reason_en: str
    reason_ta: str
    rag_query: str
    reviewed_by: str = ""
    reviewed_at: str = ""


def _str_tuple(value: Any) -> tuple[str, ...]:
    if isinstance(value, list):
        return tuple(str(item).strip() for item in value if str(item).strip())
    return ()


def load_follow_up_rules(path: Path | None = None) -> tuple[FollowUpRule, ...]:
    source = path or FOLLOW_UPS_PATH
    raw = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("follow_ups.json must be a JSON object.")
    rules: list[FollowUpRule] = []
    for item in raw.get("rules") or []:
        if not isinstance(item, dict):
            continue
        name_en = str(item.get("name_en") or "").strip()
        name_ta = str(item.get("name_ta") or name_en).strip()
        if not name_en:
            raise ValueError(f"Follow-up rule {item.get('id')!r} needs name_en.")
        rules.append(
            FollowUpRule(
                id=str(item.get("id") or name_en).strip(),
                conditions=_str_tuple(item.get("conditions")),
                tests=_str_tuple(item.get("tests")),
                flags=_str_tuple(item.get("flags")),
                medicines_any=_str_tuple(item.get("medicines_any")),
                name_en=name_en[:200],
                name_ta=name_ta[:200],
                timing_en=str(item.get("timing_en") or "").strip(),
                timing_ta=str(item.get("timing_ta") or item.get("timing_en") or "").strip(),
                reason_en=str(item.get("reason_en") or "").strip(),
                reason_ta=str(item.get("reason_ta") or item.get("reason_en") or "").strip(),
                rag_query=str(item.get("rag_query") or name_en).strip(),
                reviewed_by=str(item.get("reviewed_by") or "").strip(),
                reviewed_at=str(item.get("reviewed_at") or "").strip(),
            )
        )
    return tuple(rules)


@lru_cache(maxsize=1)
def get_follow_up_rules() -> tuple[FollowUpRule, ...]:
    return load_follow_up_rules()


@dataclass(frozen=True)
class LabSnapshot:
    test_name: str
    test_key: str
    value: float
    unit: str | None
    flag: str
    measured_at: str | None


def _numeric(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    else:
        text = str(value).strip().replace(",", "")
        if not text:
            return None
        try:
            number = float(text)
        except ValueError:
            return None
    if not math.isfinite(number):
        return None
    return number


def _format_number(value: float | None) -> str:
    if value is None:
        return "-"
    if float(value).is_integer():
        return str(int(value))
    return f"{value:g}"


def _condition_label(value: str, language: str) -> str:
    key = normalize_text(value)
    if language == "ta":
        for name, label in CONDITION_TAMIL.items():
            if key == name:
                return label
        for name, label in CONDITION_TAMIL.items():
            if name in key and len(name) >= 4:
                return label
        return str(value).replace("_", " ").strip() or "நிலை"
    return str(value).replace("_", " ").strip() or "condition"


def _collect_latest_labs(
    lab_results: list[dict[str, Any]],
    *,
    age: int | None,
    gender: str | None,
    ranges: LabRangeTable,
) -> list[LabSnapshot]:
    latest: dict[str, LabSnapshot] = {}
    for row in lab_results:
        number = _numeric(row.get("value_numeric"))
        if number is None:
            number = _numeric(row.get("value_text"))
        if number is None:
            continue
        raw_name = str(row.get("test_name") or "").strip() or "Unknown test"
        test = ranges.match(raw_name)
        if test is None and row.get("test_code"):
            test = ranges.match(str(row.get("test_code")))
        key = test.key if test is not None else normalize_text(raw_name)
        name = test.name if test is not None else raw_name
        rule = select_range(test, age=age, gender=gender) if test is not None else None
        if rule is not None:
            flag: Classification = classify_with_rule(number, rule)
        else:
            stored = str(row.get("flag") or "unknown").lower()
            flag = stored if stored in _FLAG_RANK else "unknown"  # type: ignore[assignment]
        unit = row.get("unit") or (test.unit if test is not None else None)
        measured = to_date(row.get("measured_at")) or to_date(row.get("created_at"))
        snapshot = LabSnapshot(
            test_name=name,
            test_key=key,
            value=number,
            unit=str(unit).strip() if unit else None,
            flag=flag,
            measured_at=measured.isoformat() if measured else None,
        )
        existing = latest.get(key)
        if existing is None or (snapshot.measured_at or "") >= (existing.measured_at or ""):
            latest[key] = snapshot
    snapshots = list(latest.values())
    snapshots.sort(key=lambda item: (-_FLAG_RANK.get(item.flag, 0), item.test_name.lower()))
    return snapshots


def _rule_matches(
    rule: FollowUpRule,
    *,
    conditions: list[str],
    labs: list[LabSnapshot],
    medicine_names: list[str],
) -> bool:
    has_criteria = False
    if rule.conditions:
        has_criteria = True
        if not condition_matches(conditions, rule.conditions):
            return False
    if rule.tests:
        has_criteria = True
        matched = False
        for snapshot in labs:
            haystack = f"{normalize_text(snapshot.test_name)} {normalize_text(snapshot.test_key)}"
            if not any(normalize_text(term) in haystack for term in rule.tests):
                continue
            if rule.flags and snapshot.flag not in rule.flags:
                continue
            matched = True
            break
        if not matched:
            return False
    if rule.medicines_any:
        has_criteria = True
        names = [normalize_text(name) for name in medicine_names]
        matched = False
        for name in names:
            if any(normalize_text(term) in name for term in rule.medicines_any):
                matched = True
                break
        if not matched:
            return False
    return has_criteria


class CareActionAgent:
    """Deterministic bilingual care plan with cited knowledge statements."""

    def __init__(
        self,
        *,
        rag: RAGService | None = None,
        rules: tuple[FollowUpRule, ...] | None = None,
        table: LabRangeTable | None = None,
    ) -> None:
        self._rag = rag
        self._rules = rules if rules is not None else get_follow_up_rules()
        self._table = table or get_range_table()

    async def analyze(
        self,
        *,
        member: dict[str, Any],
        lab_results: list[dict[str, Any]],
        medications: list[dict[str, Any]],
        family_id: str | None = None,
        language: str | None = None,
        trends: list[TrendItem] | None = None,
        today: date | None = None,
    ) -> AgentResult[CarePlanOutput]:
        reference_today = today or date.today()
        member_id = str(member.get("id") or "")
        name = member_display_name(member)
        requested = str(language or member.get("preferred_language") or "en").strip().lower()
        lang: Literal["en", "ta"] = "ta" if requested == "ta" else "en"
        age = member_age_on(member.get("date_of_birth"), reference_today)
        gender = str(member.get("gender") or "") or None
        conditions = string_list(member.get("conditions"))
        allergies = string_list(member.get("allergies"))
        active_medicines = [
            medicine for medicine in medications if is_active_medicine(medicine, reference_today)
        ]
        med_names = [medicine_name(medicine) for medicine in active_medicines]
        labs = _collect_latest_labs(lab_results, age=age, gender=gender, ranges=self._table)
        if trends is None:
            trends = compute_trends_for_member(
                member=member,
                lab_results=lab_results,
                table=self._table,
                today=reference_today,
            )

        rag_errors: list[str] = []
        no_reliable_reference = False
        citation_cache: dict[str, list[Citation]] = {}

        async def citations_for(query: str | None) -> list[Citation]:
            nonlocal no_reliable_reference
            key = " ".join((query or "").split())
            if not key or self._rag is None:
                if key:
                    no_reliable_reference = True
                return []
            if key in citation_cache:
                cached = citation_cache[key]
                if not cached:
                    no_reliable_reference = True
                return list(cached)
            try:
                result = await self._rag.search(key)
            except Exception as exc:  # noqa: BLE001 - keep the plan usable without RAG
                logger.warning("Care plan knowledge lookup failed for %r: %s", key, exc)
                message = f"rag:{type(exc).__name__}: {exc}"[:300]
                if message not in rag_errors:
                    rag_errors.append(message)
                citation_cache[key] = []
                no_reliable_reference = True
                return []
            citations = list(result.citations)
            if not citations or result.message == NO_RELIABLE_REFERENCE:
                citations = []
                no_reliable_reference = True
            citation_cache[key] = citations
            return list(citations)

        async def make_statement(text: str, rag_query: str | None = None) -> CareStatement:
            citations = await citations_for(rag_query)
            return CareStatement(
                text=text[:800],
                label="citation" if citations else GENERAL_INFORMATION_LABEL,  # type: ignore[arg-type]
                citation_chunk_ids=[citation.chunk_id for citation in citations],
                citations=citations,
            )

        explanation: list[CareStatement] = []
        if lang == "ta":
            age_part = f", வயது {age}." if age is not None else "."
            intro = (
                f"{name}{age_part} இந்த திட்டத்தில் உங்கள் சமீபத்திய பரிசோதனை முடிவுகள், "
                "மருத்துவரிடம் கேட்க வேண்டிய கேள்விகள் மற்றும் மருந்து நினைவூட்டல்கள் உள்ளன. "
                "இதை மருத்துவரிடம் பேசுவதற்கு பயன்படுத்துங்கள்."
            )
        else:
            age_part = f", age {age}." if age is not None else "."
            intro = (
                f"{name}{age_part} This plan lists your recent results, questions for your doctor "
                "and medicine reminders. Use it for your doctor visit."
            )
        explanation.append(await make_statement(intro))

        if labs:
            for snapshot in labs:
                unit = f" {snapshot.unit}" if snapshot.unit else ""
                value_text = _format_number(snapshot.value)
                flag_phrase = FLAG_PHRASES[lang].get(snapshot.flag, FLAG_PHRASES[lang]["unknown"])
                if lang == "ta":
                    text = (
                        f"{snapshot.test_name}: {value_text}{unit} — {flag_phrase}. "
                        "இது உங்கள் மருத்துவரிடம் பேசுவதற்கு முக்கியம்."
                    )
                else:
                    text = (
                        f"{snapshot.test_name}: {value_text}{unit} — {flag_phrase}. "
                        "This is worth discussing with your doctor."
                    )
                explanation.append(
                    await make_statement(
                        text, f"{snapshot.test_name} {snapshot.flag} lab test result meaning"
                    )
                )
        else:
            explanation.append(
                await make_statement(
                    "There are no recent lab results to explain yet. Upload a report to see "
                    "values and trends."
                    if lang == "en"
                    else "இன்னும் சமீபத்திய பரிசோதனை முடிவுகள் இல்லை. மதிப்புகளையும் "
                    "மாற்றத்தையும் பார்க்க ஒரு அறிக்கையை பதிவேற்றுங்கள்."
                )
            )

        for trend in trends:
            if trend.direction == "not_enough_history":
                continue
            first = _format_number(trend.first_value)
            latest = _format_number(trend.latest_value)
            unit = f" {trend.unit}" if trend.unit else ""
            direction_word = DIRECTION_WORDS[lang].get(trend.direction, trend.direction)
            risk_text = risk_label_for(trend.risk_flag, lang)
            if lang == "ta":
                text = (
                    f"{trend.test_name} முடிவுகள் காலப்போக்கில் {direction_word} "
                    f"({first} → {latest}{unit}). {risk_text}. "
                    "இது உங்கள் மருத்துவரிடம் பேசுவதற்கு முக்கியம்."
                )
            else:
                text = (
                    f"{trend.test_name} results are {direction_word} over time "
                    f"(from {first} to {latest}{unit}). {risk_text}. "
                    "This is worth discussing with your doctor."
                )
            explanation.append(
                await make_statement(
                    text,
                    f"{trend.test_name} blood test trend {trend.direction} meaning",
                )
            )

        if conditions:
            labels = [_condition_label(item, lang) for item in conditions]
            if lang == "ta":
                text = "பதிவு செய்யப்பட்ட நிலைகள்: " + ", ".join(labels) + "."
                if allergies:
                    text += " ஒவ்வாமைகள்: " + ", ".join(allergies) + "."
            else:
                text = "Recorded conditions: " + ", ".join(labels) + "."
                if allergies:
                    text += " Recorded allergies: " + ", ".join(allergies) + "."
            explanation.append(await make_statement(text))
        elif allergies:
            explanation.append(
                await make_statement(
                    "Recorded allergies: " + ", ".join(allergies) + "."
                    if lang == "en"
                    else "ஒவ்வாமைகள்: " + ", ".join(allergies) + "."
                )
            )

        suggested_with_query: list[tuple[SuggestedTest, str]] = []
        seen_names: set[str] = set()
        for rule in self._rules:
            if not _rule_matches(rule, conditions=conditions, labs=labs, medicine_names=med_names):
                continue
            test_name = rule.name_ta if lang == "ta" else rule.name_en
            if test_name in seen_names:
                continue
            seen_names.add(test_name)
            citations = await citations_for(rule.rag_query)
            suggested = SuggestedTest(
                rule_id=rule.id,
                name=test_name,
                timing=rule.timing_ta if lang == "ta" else rule.timing_en,
                reason=rule.reason_ta if lang == "ta" else rule.reason_en,
                label="citation" if citations else GENERAL_INFORMATION_LABEL,  # type: ignore[arg-type]
                citation_chunk_ids=[citation.chunk_id for citation in citations],
                citations=citations,
            )
            suggested_with_query.append((suggested, rule.rag_query))

        candidate_questions: list[tuple[str, str | None]] = []
        abnormal = [
            snapshot
            for snapshot in labs
            if snapshot.flag in {"critical", "high", "low", "borderline"}
        ]
        for snapshot in abnormal[:2]:
            unit = f" {snapshot.unit}" if snapshot.unit else ""
            value_text = _format_number(snapshot.value)
            query = f"{snapshot.test_name} {snapshot.flag} lab test result meaning"
            if lang == "ta":
                text = (
                    f"என் {snapshot.test_name} மதிப்பு {value_text}{unit}. "
                    "இதன் அர்த்தம் என்ன, அடுத்ததாக என்ன செய்ய வேண்டும்?"
                )
            else:
                text = (
                    f"My {snapshot.test_name} result is {value_text}{unit}. "
                    "What does it mean, and what should I do next?"
                )
            candidate_questions.append((text, query))

        trend_questions = [
            trend
            for trend in trends
            if trend.direction in {"rising", "falling", "stable"}
            and (trend.risk_flag != "none" or trend.direction != "stable")
        ][:2]
        for trend in trend_questions:
            query = f"{trend.test_name} blood test trend {trend.direction} meaning"
            if lang == "ta":
                text = (
                    f"என் {trend.test_name} முடிவுகள் காலப்போக்கில் "
                    f"{DIRECTION_WORDS['ta'].get(trend.direction, trend.direction)}. "
                    "இதற்கு மறுபரிசோதனை அல்லது மாற்றம் தேவையா?"
                )
            else:
                text = (
                    f"My {trend.test_name} results are {trend.direction} over time. "
                    "Should we repeat the test or change anything?"
                )
            candidate_questions.append((text, query))

        if conditions:
            label = _condition_label(conditions[0], lang)
            query = f"{conditions[0]} daily care doctor advice"
            if lang == "ta":
                text = f"எனக்கு {label} உள்ளது. அடுத்த வருகைக்கு இடையில் எதைக் கவனிக்க வேண்டும்?"
            else:
                text = (
                    f"I have a recorded condition: {label}. "
                    "What should I watch for between visits?"
                )
            candidate_questions.append((text, query))

        if med_names:
            listed = ", ".join(med_names[:4])
            query = "doctor review current medicines older adults"
            if lang == "ta":
                text = (
                    f"என் தற்போதைய மருந்துகளை ({listed}) சற்று பார்க்க முடியுமா? "
                    "ஏதேனும் மாற்றம் தேவையா?"
                )
            else:
                text = (
                    f"Please review my current medicines ({listed}). "
                    "Do any of them need a change?"
                )
            candidate_questions.append((text, query))

        for item, query in suggested_with_query[:2]:
            if lang == "ta":
                text = f"{item.name} பரிசோதனையைச் செய்ய வேண்டுமா, எப்போது?"
            else:
                text = f"Should I do the {item.name} test, and when?"
            candidate_questions.append((text, query))

        candidate_questions.append(
            (
                (
                    "என் உணவு மற்றும் தினசரி நடைப்பயிற்சியில் என்ன மாற்றம் உதவும்?"
                    if lang == "ta"
                    else "What food and daily activity changes would help my results?"
                ),
                "Indian food nutrition millet diet blood sugar",
            )
        )
        candidate_questions.append(
            (
                (
                    "அடுத்த பரிசோதனைக்கு எப்போது வர வேண்டும்? எந்த அறிகுறிகள் வந்தால் உடனே வர வேண்டும்?"
                    if lang == "ta"
                    else (
                        "When should I come for my next check-up, and what warning signs "
                        "need urgent care?"
                    )
                ),
                "when to see doctor warning signs follow up",
            )
        )

        fallback_questions: list[tuple[str, str | None]] = [
            (
                (
                    "என் அறிக்கையில் உள்ள எந்த மதிப்புகளை முதலில் கவனிக்க வேண்டும்?"
                    if lang == "ta"
                    else "Which of my report values should we look at first?"
                ),
                "lab test result meaning doctor discussion",
            ),
            (
                (
                    "என் மருந்துகளை உணவுடன் அல்லது வெறும் வயிற்றில் எப்படி எடுத்துக்கொள்ள வேண்டும்?"
                    if lang == "ta"
                    else "How should I take my medicines with food or on an empty stomach?"
                ),
                "medicine with food empty stomach doctor advice",
            ),
            (
                (
                    "அடுத்த முறை இரத்த பரிசோதனை செய்யும் முன் என்ன தயாரிப்பு தேவை?"
                    if lang == "ta"
                    else "What preparation do I need before the next blood test?"
                ),
                "blood test preparation fasting doctor advice",
            ),
        ]
        questions: list[CareStatement] = []
        seen_texts: set[str] = set()
        for text, query in [*candidate_questions, *fallback_questions]:
            if len(questions) >= 7:
                break
            key = normalize_text(text)
            if not key or key in seen_texts:
                continue
            seen_texts.add(key)
            questions.append(await make_statement(text, query))
        questions = questions[:7]

        reminders = build_reminder_schedule(
            active_medicines,
            language=lang,
            member_name=name,
            today=reference_today,
        )
        disclaimer = GUIDANCE_LINE_TA if lang == "ta" else GUIDANCE_LINE_EN
        degraded_agents = ["rag"] if rag_errors else []
        return AgentResult(
            agent="care_action",
            status="degraded" if rag_errors else "ok",
            output=CarePlanOutput(
                family_id=family_id,
                member_id=member_id,
                member_name=name,
                language=lang,
                simple_explanation=explanation,
                suggested_tests=[item for item, _ in suggested_with_query],
                doctor_questions=questions,
                medicine_reminders=reminders,
                disclaimer=disclaimer,
                no_reliable_reference_found=no_reliable_reference,
            ),
            mode="rule_fallback" if rag_errors else "deterministic",
            degraded_agents=degraded_agents,
            errors=rag_errors,
        )
