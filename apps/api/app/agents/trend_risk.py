"""Trend and Risk agent: deterministic lab trends with LLM-written explanations.

Direction, rate of change and risk flags are computed in plain Python against
``data/lab_ranges.json`` (age and gender aware). The LLM only writes the
explanation text. At least three numeric points are needed before a trend is
reported; otherwise the result says "not enough history".
"""

from __future__ import annotations

import json
import logging
import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from ..llm.base import schema_json
from ..llm.router import LLMRouter
from .guidance import (
    is_safe_guidance_text,
    member_age_on,
    member_display_name,
    normalize_text,
    parse_bool,
    to_date,
)
from .lab_expert import (
    LabRangeTable,
    RangeRule,
    classify_with_rule,
    get_range_table,
    select_range,
)
from .prompts import render_prompt
from .state import (
    AgentResult,
    Classification,
    ExplanationItem,
    TrendDirection,
    TrendExplanations,
    TrendItem,
    TrendPoint,
    TrendRiskFlag,
    TrendRiskOutput,
)

logger = logging.getLogger(__name__)

TREND_MIN_POINTS = 3
LOOKAHEAD_MONTHS = 3.0
DAYS_PER_MONTH = 30.4375

_KNOWN_FLAGS: set[str] = {
    "low",
    "normal",
    "borderline",
    "high",
    "critical",
    "critical_low",
    "critical_high",
    "unknown",
}

RISK_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "none": "No clear risk flag",
        "moving_toward_borderline_high": "Moving toward borderline/high",
        "moving_toward_high": "Moving toward high",
        "already_high_and_rising": "Above the usual range and rising",
        "moving_toward_borderline_low": "Moving toward borderline/low",
        "moving_toward_low": "Moving toward low",
        "already_low_and_falling": "Below the usual range and falling",
    },
    "ta": {
        "none": "தெளிவான ஆபத்து அறிகுறி இல்லை",
        "moving_toward_borderline_high": "எல்லைக்கோடு/அதிக நிலையை நோக்கி செல்கிறது",
        "moving_toward_high": "அதிக அளவை நோக்கி செல்கிறது",
        "already_high_and_rising": "சாதாரண வரம்பை விட அதிகம்; தொடர்ந்து உயர்கிறது",
        "moving_toward_borderline_low": "எல்லைக்கோடு/குறைவான நிலையை நோக்கி செல்கிறது",
        "moving_toward_low": "குறைவான அளவை நோக்கி செல்கிறது",
        "already_low_and_falling": "சாதாரண வரம்பை விடக் குறைவு; தொடர்ந்து குறைகிறது",
    },
}


def risk_label_for(risk_flag: str, language: str = "en") -> str:
    labels = RISK_LABELS.get(language, RISK_LABELS["en"])
    return labels.get(risk_flag, labels["none"])


@dataclass(frozen=True)
class SeriesStats:
    """Direction and simple linear rate for one sorted numeric series."""

    direction: TrendDirection
    total_change: float | None
    rate_per_month: float | None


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


def compute_direction(
    values: Sequence[float],
    dates: Sequence[date | None] | None = None,
    *,
    stable_epsilon: float = 0.02,
) -> SeriesStats:
    """Return direction, total change and monthly rate for a numeric series.

    Fewer than three points returns ``not_enough_history``. Otherwise a least
    squares slope over time decides between rising, falling and stable. When
    the slope per month is within ``stable_epsilon`` the series is stable.
    """
    count = len(values)
    if count < TREND_MIN_POINTS:
        return SeriesStats("not_enough_history", None, None)
    numbers = [float(value) for value in values]
    if dates is not None and len(dates) == count and all(item is not None for item in dates):
        start = dates[0]
        assert start is not None
        xs = [float((item - start).days) for item in dates if item is not None]
    else:
        xs = [float(index) * DAYS_PER_MONTH for index in range(count)]
    mean_x = sum(xs) / count
    mean_y = sum(numbers) / count
    variance = sum((item - mean_x) ** 2 for item in xs)
    if variance <= 0:
        slope_per_day = 0.0
    else:
        slope_per_day = (
            sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, numbers, strict=True)) / variance
        )
    rate_per_month = slope_per_day * DAYS_PER_MONTH
    total_change = numbers[-1] - numbers[0]
    if abs(rate_per_month) <= stable_epsilon:
        direction: TrendDirection = "stable"
    elif rate_per_month > 0:
        direction = "rising"
    else:
        direction = "falling"
    return SeriesStats(direction, round(total_change, 4), round(rate_per_month, 4))


def assess_risk_flag(
    *,
    direction: TrendDirection,
    latest_value: float | None,
    latest_classification: Classification,
    rule: RangeRule | None,
    rate_per_month: float | None,
) -> TrendRiskFlag:
    """Flag a series that is moving toward a borderline or high/low level.

    This uses the age and gender range rule plus a 3-month linear look-ahead.
    It is a discussion flag, not a disease prediction.
    """
    if direction in {"not_enough_history", "stable"} or latest_value is None or rule is None:
        return "none"
    projected = latest_value + (rate_per_month or 0.0) * LOOKAHEAD_MONTHS
    if direction == "rising":
        if latest_classification in {"high", "critical"}:
            return "already_high_and_rising"
        if rule.normal_high is not None:
            if latest_value > rule.normal_high:
                return "moving_toward_borderline_high"
            if projected > rule.normal_high:
                if rule.borderline_high is not None and projected > rule.borderline_high:
                    return "moving_toward_high"
                return "moving_toward_borderline_high"
        return "none"
    if direction == "falling":
        if latest_classification in {"low", "critical"}:
            return "already_low_and_falling"
        if rule.normal_low is not None:
            if latest_value < rule.normal_low:
                return "moving_toward_borderline_low"
            if projected < rule.normal_low:
                if rule.borderline_low is not None and projected < rule.borderline_low:
                    return "moving_toward_low"
                return "moving_toward_borderline_low"
        return "none"
    return "none"


def _format_number(value: float | None) -> str:
    if value is None:
        return "-"
    if float(value).is_integer():
        return str(int(value))
    return f"{value:g}"


def deterministic_trend_explanation(item: TrendItem) -> str:
    """Rule-based explanation used when the LLM is down or unsafe."""
    unit = f" {item.unit}" if item.unit else ""
    if item.direction == "not_enough_history":
        return (
            f"{item.test_name}: not enough history. There are {item.point_count} numeric "
            f"result(s), and at least {TREND_MIN_POINTS} are needed to show a trend. "
            "This is worth discussing with your doctor."
        )
    first_date = item.points[0].measured_at if item.points else None
    last_date = item.points[-1].measured_at if item.points else None
    rate = f"{item.rate_per_month:+.2f}{unit} per month" if item.rate_per_month is not None else "-"
    range_part = ""
    if item.normal_low is not None and item.normal_high is not None:
        range_part = (
            f" The usual range used is {_format_number(item.normal_low)} to "
            f"{_format_number(item.normal_high)}{unit}."
        )
    elif item.normal_high is not None:
        range_part = (
            f" The upper edge of the usual range used is {_format_number(item.normal_high)}{unit}."
        )
    elif item.normal_low is not None:
        range_part = (
            f" The lower edge of the usual range used is {_format_number(item.normal_low)}{unit}."
        )
    risk_part = f" Flag: {item.risk_label}." if item.risk_flag != "none" else ""
    if item.latest_flag == "unknown" and item.normal_low is None and item.normal_high is None:
        risk_part += " No matching reference range was found for this test."
    return (
        f"{item.test_name} has {item.point_count} results from {first_date} to {last_date}. "
        f"The value is {item.direction}, from {_format_number(item.first_value)}{unit} to "
        f"{_format_number(item.latest_value)}{unit} (about {rate})."
        f"{range_part}{risk_part} This is worth discussing with your doctor."
    )


def _resolve_test(table: LabRangeTable, row: dict[str, Any]) -> Any:
    name = str(row.get("test_name") or "").strip()
    if name:
        matched = table.match(name)
        if matched is not None:
            return matched
    code = str(row.get("test_code") or "").strip()
    if code:
        return table.match(code)
    return None


def build_trend_items(
    *,
    member: dict[str, Any],
    lab_results: list[dict[str, Any]],
    table: LabRangeTable | None = None,
    today: date | None = None,
) -> list[TrendItem]:
    """Group numeric lab results per test and compute deterministic trends."""
    ranges = table or get_range_table()
    reference_today = today or date.today()
    age = member_age_on(member.get("date_of_birth"), reference_today)
    gender = str(member.get("gender") or "") or None
    member_id = str(member.get("id") or "")

    groups: dict[str, list[tuple[date, float, dict[str, Any], Classification]]] = defaultdict(list)
    meta: dict[str, dict[str, Any]] = {}
    for row in lab_results:
        raw_name = str(row.get("test_name") or "").strip() or "Unknown test"
        number = _numeric(row.get("value_numeric"))
        if number is None:
            number = _numeric(row.get("value_text"))
        if number is None:
            continue
        measured = to_date(row.get("measured_at")) or to_date(row.get("created_at"))
        if measured is None:
            continue
        test = _resolve_test(ranges, row)
        key = test.key if test is not None else normalize_text(raw_name)
        rule = select_range(test, age=age, gender=gender) if test is not None else None
        if rule is not None:
            classification = classify_with_rule(number, rule)
        else:
            stored = str(row.get("flag") or "unknown").lower()
            classification = stored if stored in _KNOWN_FLAGS else "unknown"
        groups[key].append((measured, number, row, classification))  # type: ignore[arg-type]
        if key not in meta:
            meta[key] = {
                "test": test,
                "name": test.name if test is not None else raw_name,
            }

    items: list[TrendItem] = []
    for key, entries in groups.items():
        entries.sort(key=lambda entry: entry[0])
        test = meta[key]["test"]
        rule = select_range(test, age=age, gender=gender) if test is not None else None
        unit: str | None = None
        for _, _, row, _ in reversed(entries):
            if row.get("unit"):
                unit = str(row["unit"]).strip() or None
                break
        if unit is None and test is not None:
            unit = test.unit
        points: list[TrendPoint] = []
        for measured, number, row, classification in entries:
            points.append(
                TrendPoint(
                    lab_result_id=str(row["id"]) if row.get("id") else None,
                    document_id=str(row["document_id"]) if row.get("document_id") else None,
                    measured_at=measured,
                    value=number,
                    unit=str(row["unit"]) if row.get("unit") else unit,
                    flag=classification,
                    confirmed_by_user=parse_bool(row.get("confirmed_by_user"), False),
                )
            )
        values = [point.value for point in points]
        dates = [point.measured_at for point in points]
        span: float | None = None
        if (
            rule is not None
            and rule.normal_high is not None
            and rule.normal_low is not None
            and rule.normal_high > rule.normal_low
        ):
            span = rule.normal_high - rule.normal_low
        epsilon = 0.02 * span if span is not None else 0.05
        stats = compute_direction(values, dates, stable_epsilon=epsilon)
        latest = points[-1]
        risk_flag = assess_risk_flag(
            direction=stats.direction,
            latest_value=latest.value,
            latest_classification=latest.flag,
            rule=rule,
            rate_per_month=stats.rate_per_month,
        )
        latest_row = entries[-1][2]
        item = TrendItem(
            member_id=member_id,
            test_name=str(meta[key]["name"]),
            test_code=(
                test.code
                if test is not None
                else (str(latest_row["test_code"]) if latest_row.get("test_code") else None)
            ),
            unit=unit,
            direction=stats.direction,
            point_count=len(points),
            confirmed_count=sum(1 for point in points if point.confirmed_by_user),
            unconfirmed_count=sum(1 for point in points if not point.confirmed_by_user),
            points=points,
            first_value=values[0],
            latest_value=values[-1],
            total_change=stats.total_change,
            rate_per_month=stats.rate_per_month,
            latest_flag=latest.flag,
            risk_flag=risk_flag,
            risk_label=risk_label_for(risk_flag, "en"),
            explanation="",
            normal_low=rule.normal_low if rule is not None else None,
            normal_high=rule.normal_high if rule is not None else None,
            borderline_low=rule.borderline_low if rule is not None else None,
            borderline_high=rule.borderline_high if rule is not None else None,
            critical_low=rule.critical_low if rule is not None else None,
            critical_high=rule.critical_high if rule is not None else None,
        )
        item.explanation = deterministic_trend_explanation(item)
        items.append(item)

    items.sort(
        key=lambda item: (
            len(item.points) < TREND_MIN_POINTS,
            -len(item.points),
            item.test_name.lower(),
        )
    )
    return items


def compute_trends_for_member(
    *,
    member: dict[str, Any],
    lab_results: list[dict[str, Any]],
    table: LabRangeTable | None = None,
    today: date | None = None,
) -> list[TrendItem]:
    """Deterministic-only helper used by the care plan and tests."""
    return build_trend_items(member=member, lab_results=lab_results, table=table, today=today)


class TrendRiskAgent:
    """Deterministic trend computation plus LLM-written explanations."""

    def __init__(
        self,
        *,
        router: LLMRouter | None = None,
        table: LabRangeTable | None = None,
    ) -> None:
        self._router = router
        self._table = table or get_range_table()

    def _rule_explanations(self, items: list[TrendItem]) -> TrendExplanations:
        return TrendExplanations(
            explanations=[
                ExplanationItem(
                    test_name=item.test_name[:160],
                    explanation=deterministic_trend_explanation(item)[:800],
                )
                for item in items
            ]
        )

    @staticmethod
    def _prompt_payload(items: list[TrendItem]) -> list[dict[str, Any]]:
        return [
            {
                "test_name": item.test_name,
                "unit": item.unit,
                "point_count": item.point_count,
                "confirmed_count": item.confirmed_count,
                "unconfirmed_count": item.unconfirmed_count,
                "direction": item.direction,
                "first_value": item.first_value,
                "latest_value": item.latest_value,
                "total_change": item.total_change,
                "rate_per_month": item.rate_per_month,
                "latest_flag": item.latest_flag,
                "risk_flag": item.risk_flag,
                "risk_label": item.risk_label,
                "normal_low": item.normal_low,
                "normal_high": item.normal_high,
                "borderline_low": item.borderline_low,
                "borderline_high": item.borderline_high,
            }
            for item in items
        ]

    async def analyze(
        self,
        *,
        member: dict[str, Any],
        lab_results: list[dict[str, Any]],
        family_id: str | None = None,
        today: date | None = None,
    ) -> AgentResult[TrendRiskOutput]:
        reference_today = today or date.today()
        items = build_trend_items(
            member=member,
            lab_results=lab_results,
            table=self._table,
            today=reference_today,
        )
        degraded_agents: list[str] = []
        errors: list[str] = []
        provider: str | None = None
        model: str | None = None
        mode = "deterministic"

        if items and self._router is not None:
            prompt = render_prompt(
                "trend_risk",
                schema=schema_json(TrendExplanations)[:4000],
                trends=json.dumps(self._prompt_payload(items), ensure_ascii=False),
            )
            llm_result = await self._router.complete(
                prompt,
                TrendExplanations,
                temperature=0.1,
                rule_fallback=lambda: self._rule_explanations(items),
            )
            provider = llm_result.provider
            model = llm_result.model
            mode = llm_result.mode
            errors.extend(llm_result.errors)
            for name in llm_result.degraded:
                if name not in degraded_agents:
                    degraded_agents.append(name)
            if llm_result.mode == "degraded" or llm_result.data is None:
                if "trend_risk" not in degraded_agents:
                    degraded_agents.append("trend_risk")
            else:
                explanations: dict[str, str] = {}
                if isinstance(llm_result.data, TrendExplanations):
                    for entry in llm_result.data.explanations:
                        key = normalize_text(entry.test_name)
                        text = entry.explanation.strip()
                        if key and text:
                            explanations[key] = text[:800]
                for item in items:
                    candidate = explanations.get(normalize_text(item.test_name))
                    if (
                        candidate
                        and is_safe_guidance_text(candidate)
                        and "doctor" in candidate.lower()
                    ):
                        item.explanation = candidate
                    else:
                        if candidate is not None:
                            errors.append(
                                f"trend_risk:safety_filter_replaced_explanation:{item.test_name}"[
                                    :300
                                ]
                            )
                        item.explanation = deterministic_trend_explanation(item)

        age = member_age_on(member.get("date_of_birth"), reference_today)
        gender = str(member.get("gender") or "") or None
        not_enough_history = all(item.direction == "not_enough_history" for item in items)
        return AgentResult(
            agent="trend_risk",
            status="degraded" if degraded_agents else "ok",
            output=TrendRiskOutput(
                family_id=family_id,
                member_id=str(member.get("id") or ""),
                member_name=member_display_name(member),
                age=age,
                gender=gender,
                trends=items,
                not_enough_history=not_enough_history,
            ),
            provider=provider,
            model=model,
            mode=mode,  # type: ignore[arg-type]
            degraded_agents=degraded_agents,
            errors=errors,
        )
