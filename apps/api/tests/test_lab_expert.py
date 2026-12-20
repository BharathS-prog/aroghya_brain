"""Lab Expert tests: deterministic classification boundaries and explanations."""

from __future__ import annotations

import pytest

from app.agents.lab_expert import (
    LabExpertAgent,
    classify_lab_value,
    get_range_table,
)
from app.agents.state import LabValue
from app.llm.base import LLMProviderError
from tests.conftest import FakeLLMProvider, make_router, make_settings

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (5.6, "normal"),
        (5.7, "borderline"),
        (6.4, "borderline"),
        (6.5, "high"),
    ],
)
def test_hba1c_boundary_values(value, expected):
    assert classify_lab_value("HbA1c", value, age=58, gender="male") == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (2.9, "critical"),
        (3.4, "low"),
        (3.5, "borderline"),
        (4.0, "normal"),
        (8.9, "high"),
        (9.0, "critical"),
    ],
)
def test_hba1c_outer_classes(value, expected):
    assert classify_lab_value("HbA1c", value, age=58, gender="male") == expected


def test_ranges_use_gender_and_age():
    # Hemoglobin 12.8: below the male range, normal for a female.
    assert classify_lab_value("Hemoglobin", 12.8, age=58, gender="male") == "borderline"
    assert classify_lab_value("Hemoglobin", 12.8, age=53, gender="female") == "normal"
    # Creatinine 1.2: normal for a male, borderline high for a female.
    assert classify_lab_value("Creatinine", 1.2, age=58, gender="male") == "normal"
    assert classify_lab_value("Creatinine", 1.2, age=53, gender="female") == "borderline"
    # TSH 5.5 depends on the age range.
    assert classify_lab_value("TSH", 5.5, age=10, gender="male") == "normal"
    assert classify_lab_value("TSH", 5.5, age=53, gender="female") == "high"
    assert classify_lab_value("TSH", 5.5, age=70, gender="female") == "borderline"


def test_all_seven_tests_and_aliases_exist():
    table = get_range_table()
    expected = {"hba1c", "fbs", "tsh", "creatinine", "ldl", "vitamin_d", "hemoglobin"}
    assert expected.issubset({test.key for test in table.tests()})
    assert table.match("Fasting Blood Sugar (FBS)").code == "FBS"
    assert table.match("25-OH Vitamin D").code == "VITD"
    assert table.match("LDL Cholesterol").code == "LDL"
    assert table.match("HbA1c").code == "HBA1C"


def test_unknown_test_and_non_numeric_value_are_unknown():
    assert classify_lab_value("Unknown Marker", 12, age=40, gender="male") == "unknown"
    agent = LabExpertAgent(
        make_router(make_settings(), FakeLLMProvider("gemini")),
        get_range_table(),
    )
    value = agent.classify_value(
        LabValue(test_name="HbA1c", value_text="not available", unit="%"),
        age=58,
        gender="male",
    )
    assert value.classification == "unknown"


async def test_llm_writes_explanation_only_and_cannot_change_classification():
    provider = FakeLLMProvider(
        "gemini",
        responses=[
            '{"explanations": [{"test_name": "HbA1c", "explanation": '
            '"This sugar value is above the expected range. Please talk to your doctor.", '
            '"classification": "normal"}]}'
        ],
    )
    router = make_router(make_settings(), provider)
    agent = LabExpertAgent(router, get_range_table())
    value = LabValue(test_name="HbA1c", value_numeric=7.8, unit="%", reference_text="4.0 - 5.6")

    result = await agent.analyze(lab_values=[value], age=58, gender="male")

    assert result.status == "ok"
    assert result.provider == "gemini"
    assert result.mode == "llm"
    output = result.output
    assert len(output.lab_values) == 1
    classified = output.lab_values[0]
    assert classified.test_name == "HbA1c"
    assert classified.test_code == "HBA1C"
    assert classified.classification == "high"
    assert classified.confirmed_by_user is False
    assert classified.explanation.startswith("This sugar value is above")
    assert output.classification_counts == {"high": 1}
    assert '"classification": "high"' in provider.calls[0]["prompt"]


async def test_rule_explanations_when_llm_fails():
    provider = FakeLLMProvider("gemini", responses=[LLMProviderError("down")])
    router = make_router(make_settings(), provider)
    agent = LabExpertAgent(router, get_range_table())
    value = LabValue(test_name="HbA1c", value_numeric=7.8, unit="%")

    result = await agent.analyze(lab_values=[value], age=58, gender="male")

    assert result.status == "ok"
    assert result.mode == "rule_fallback"
    assert "gemini" in result.degraded_agents
    classified = result.output.lab_values[0]
    assert classified.classification == "high"
    assert "classified as high" in classified.explanation
    assert "doctor" in classified.explanation.lower()


async def test_lab_expert_is_degraded_when_rule_explanations_also_fail():
    provider = FakeLLMProvider("gemini", responses=["bad json", "bad json", "bad json"])

    def broken(values):
        raise RuntimeError("rule text down")

    router = make_router(make_settings(), provider)
    agent = LabExpertAgent(router, get_range_table(), explanation_fallback=broken)
    value = LabValue(test_name="HbA1c", value_numeric=7.8, unit="%")

    result = await agent.analyze(lab_values=[value], age=58, gender="male")

    assert result.status == "degraded"
    assert result.mode == "degraded"
    assert "lab_expert" in result.degraded_agents
    # Classification is still deterministic.
    assert result.output.lab_values[0].classification == "high"
    assert result.output.lab_values[0].explanation == ""
