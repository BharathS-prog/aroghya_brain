"""Lab Expert agent.

Classification is deterministic and rule-based: it uses data/lab_ranges.json
with age and gender ranges. The LLM only writes the explanation text, so a
model failure can never change a classification.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from ..llm.base import schema_json
from ..llm.router import LLMRouter
from .prompts import render_prompt
from .state import (
    AgentResult,
    Classification,
    LabExpertOutput,
    LabExplanations,
    LabValue,
)

DATA_PATH = Path(__file__).resolve().parents[2] / "data" / "lab_ranges.json"


@dataclass(frozen=True)
class RangeRule:
    gender: str
    age_min: int
    age_max: int
    critical_low: float | None
    borderline_low: float | None
    normal_low: float | None
    normal_high: float | None
    borderline_high: float | None
    critical_high: float | None


@dataclass(frozen=True)
class TestRange:
    key: str
    name: str
    code: str
    unit: str | None
    aliases: tuple[str, ...]
    ranges: tuple[RangeRule, ...]
    reviewed_by: str = ""
    reviewed_at: str = ""


def _normalize_name(value: str) -> str:
    return " ".join((value or "").lower().replace("_", " ").split())


def _normalize_gender(value: str | None) -> str:
    text = (value or "").strip().lower()
    if text in {"male", "m", "man", "boy"}:
        return "male"
    if text in {"female", "f", "woman", "girl"}:
        return "female"
    return "any"


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    return float(value)


class LabRangeTable:
    """Loaded lab_ranges.json with alias matching and age/gender selection."""

    def __init__(self, tests: list[TestRange]) -> None:
        self._tests = {test.key: test for test in tests}
        alias_pairs: list[tuple[str, TestRange]] = []
        for test in tests:
            alias_pairs.append((_normalize_name(test.name), test))
            alias_pairs.append((_normalize_name(test.key), test))
            for alias in test.aliases:
                alias_pairs.append((_normalize_name(alias), test))
        # Longest alias first so "fasting blood sugar" wins over "fbs".
        self._aliases = sorted(alias_pairs, key=lambda item: len(item[0]), reverse=True)

    @classmethod
    def load(cls, path: Path | None = None) -> LabRangeTable:
        data_path = path or DATA_PATH
        raw = json.loads(data_path.read_text(encoding="utf-8"))
        tests: list[TestRange] = []
        for key, item in raw.get("tests", {}).items():
            rules = tuple(
                RangeRule(
                    gender=str(rule.get("gender", "any")).lower(),
                    age_min=int(rule.get("age_min", 0)),
                    age_max=int(rule.get("age_max", 150)),
                    critical_low=_optional_float(rule.get("critical_low")),
                    borderline_low=_optional_float(rule.get("borderline_low")),
                    normal_low=_optional_float(rule.get("normal_low")),
                    normal_high=_optional_float(rule.get("normal_high")),
                    borderline_high=_optional_float(rule.get("borderline_high")),
                    critical_high=_optional_float(rule.get("critical_high")),
                )
                for rule in item.get("ranges", [])
            )
            tests.append(
                TestRange(
                    key=key,
                    name=str(item["name"]),
                    code=str(item.get("code") or key.upper()),
                    unit=item.get("unit"),
                    aliases=tuple(str(alias) for alias in item.get("aliases", [])),
                    ranges=rules,
                    reviewed_by=str(item.get("reviewed_by") or "").strip(),
                    reviewed_at=str(item.get("reviewed_at") or "").strip(),
                )
            )
        return cls(tests)

    def tests(self) -> list[TestRange]:
        return list(self._tests.values())

    def match(self, test_name: str) -> TestRange | None:
        normalized = _normalize_name(test_name)
        if not normalized:
            return None
        for alias, test in self._aliases:
            if normalized == alias:
                return test
        for alias, test in self._aliases:
            if len(alias) >= 2 and alias in normalized:
                return test
        return None


@lru_cache(maxsize=1)
def get_range_table() -> LabRangeTable:
    return LabRangeTable.load()


def select_range(
    test: TestRange,
    *,
    age: int | None = None,
    gender: str | None = None,
) -> RangeRule | None:
    """Pick the range rule for an age and gender.

    When age is unknown, the adult window (age 30) is used. Exact gender wins
    over the shared "any" range.
    """
    if not test.ranges:
        return None
    reference_age = age if age is not None else 30
    candidates = [rule for rule in test.ranges if rule.age_min <= reference_age <= rule.age_max]
    if not candidates:
        candidates = list(test.ranges)
    normalized_gender = _normalize_gender(gender)
    if normalized_gender in {"male", "female"}:
        for rule in candidates:
            if rule.gender == normalized_gender:
                return rule
    for rule in candidates:
        if rule.gender == "any":
            return rule
    return candidates[0]


def classify_with_rule(value: float, rule: RangeRule) -> Classification:
    """Classify a numeric value against one range rule.

    Boundaries: normal and borderline ranges include their outer edges. A high
    or critical-high value starts just above the edge; a low value starts just
    below the edge. For HbA1c this makes 5.6 normal, 5.7-6.4 borderline and
    6.5+ high.
    """
    if rule.critical_low is not None and value < rule.critical_low:
        return "critical"
    if rule.critical_high is not None and value >= rule.critical_high:
        return "critical"
    if rule.borderline_low is not None and value < rule.borderline_low:
        return "low"
    if rule.borderline_high is not None and value > rule.borderline_high:
        return "high"
    if rule.normal_low is not None and value < rule.normal_low:
        return "borderline"
    if rule.normal_high is not None and value > rule.normal_high:
        return "borderline"
    return "normal"


def numeric_value(lab_value: LabValue) -> float | None:
    if lab_value.value_numeric is not None:
        return float(lab_value.value_numeric)
    text = (lab_value.value_text or "").strip().replace(",", "")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def classify_lab_value(
    test_name: str,
    value: float,
    *,
    age: int | None = None,
    gender: str | None = None,
    table: LabRangeTable | None = None,
) -> Classification:
    """Classify one numeric result. Returns "unknown" when no range matches."""
    ranges = table or get_range_table()
    test = ranges.match(test_name)
    if test is None:
        return "unknown"
    rule = select_range(test, age=age, gender=gender)
    if rule is None:
        return "unknown"
    return classify_with_rule(float(value), rule)


def deterministic_explanation(lab_value: LabValue) -> str:
    """Rule-based explanation used when the LLM is unavailable."""
    name = lab_value.test_name
    unit = f" {lab_value.unit}" if lab_value.unit else ""
    value = f"{lab_value.value_display()}{unit}"
    if lab_value.classification == "unknown":
        return (
            f"{name}: {value}. No matching age and gender reference range was found. "
            "Please ask your doctor about this result."
        )
    return (
        f"{name}: {value}. This result is classified as {lab_value.classification} "
        "for the person's age and gender. Please discuss this result with your doctor."
    )


class LabExpertAgent:
    """Deterministic classifier plus LLM-written explanations."""

    def __init__(
        self,
        router: LLMRouter,
        table: LabRangeTable | None = None,
        *,
        explanation_fallback: Callable[[list[LabValue]], LabExplanations | None] | None = None,
    ) -> None:
        self._router = router
        self._table = table or get_range_table()
        self._fallback = explanation_fallback

    def classify_value(
        self,
        lab_value: LabValue,
        *,
        age: int | None = None,
        gender: str | None = None,
    ) -> LabValue:
        data = lab_value.model_dump()
        test = self._table.match(lab_value.test_name)
        number = numeric_value(lab_value)
        if test is not None:
            data["test_name"] = test.name
            data["test_code"] = test.code
            if not data.get("unit") and test.unit:
                data["unit"] = test.unit
            rule = select_range(test, age=age, gender=gender)
            if rule is not None and number is not None:
                data["classification"] = classify_with_rule(number, rule)
            else:
                data["classification"] = "unknown"
        else:
            data["classification"] = "unknown"
        data["confirmed_by_user"] = False
        # The explanation is always rewritten by this agent.
        data["explanation"] = ""
        return LabValue.model_validate(data)

    def classify_all(
        self,
        lab_values: list[LabValue],
        *,
        age: int | None = None,
        gender: str | None = None,
    ) -> list[LabValue]:
        return [self.classify_value(lab_value, age=age, gender=gender) for lab_value in lab_values]

    def _rule_explanations(self, values: list[LabValue]) -> LabExplanations:
        if self._fallback is not None:
            custom = self._fallback(values)
            if custom is not None:
                return custom
        return LabExplanations(
            explanations=[
                {
                    "test_name": value.test_name,
                    "explanation": deterministic_explanation(value)[:800],
                }
                for value in values
            ]
        )

    async def analyze(
        self,
        *,
        lab_values: list[LabValue],
        age: int | None = None,
        gender: str | None = None,
    ) -> AgentResult[LabExpertOutput]:
        classified = self.classify_all(lab_values, age=age, gender=gender)
        counts = dict(Counter(value.classification for value in classified))
        if not classified:
            return AgentResult(
                agent="lab_expert",
                status="ok",
                output=LabExpertOutput(lab_values=[], classification_counts=counts),
                mode="deterministic",
            )

        prompt_data = [
            {
                "test_name": value.test_name,
                "test_code": value.test_code,
                "value_numeric": value.value_numeric,
                "value_text": value.value_text,
                "unit": value.unit,
                "reference_low": value.reference_low,
                "reference_high": value.reference_high,
                "reference_text": value.reference_text,
                "classification": value.classification,
            }
            for value in classified
        ]
        prompt = render_prompt(
            "lab_expert",
            schema=schema_json(LabExplanations)[:4000],
            results=json.dumps(prompt_data, ensure_ascii=False),
        )
        llm_result = await self._router.complete(
            prompt,
            LabExplanations,
            temperature=0.1,
            rule_fallback=lambda: self._rule_explanations(classified),
        )

        explanations: dict[str, str] = {}
        if isinstance(llm_result.data, LabExplanations):
            for item in llm_result.data.explanations:
                key = _normalize_name(item.test_name)
                text = item.explanation.strip()
                if key and text:
                    explanations[key] = text[:800]

        degraded = llm_result.mode == "degraded" or llm_result.data is None
        for value in classified:
            text = explanations.get(_normalize_name(value.test_name))
            if not text:
                if degraded:
                    text = ""
                else:
                    text = deterministic_explanation(value)
            value.explanation = text

        degraded_agents = list(llm_result.degraded)
        if degraded and "lab_expert" not in degraded_agents:
            degraded_agents.append("lab_expert")
        return AgentResult(
            agent="lab_expert",
            status="degraded" if degraded else "ok",
            output=LabExpertOutput(lab_values=classified, classification_counts=counts),
            provider=llm_result.provider,
            model=llm_result.model,
            mode=llm_result.mode,
            repair_attempts=llm_result.repair_attempts,
            degraded_agents=degraded_agents,
            errors=list(llm_result.errors),
        )
