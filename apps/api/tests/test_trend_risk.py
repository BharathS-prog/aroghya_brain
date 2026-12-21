"""Trend and Risk tests: directions, history rule, flags, ranges, endpoint."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import pytest

from app.agents.guidance import contains_forbidden_medical_wording
from app.agents.trend_risk import (
    TrendRiskAgent,
    build_trend_items,
    compute_direction,
    risk_label_for,
)
from tests.conftest import (
    FAMILY_ID,
    MEMBER_APPA,
    OTHER_FAMILY_ID,
    OTHER_MEMBER,
    OUTSIDER_ID,
    OWNER_ID,
    VIEWER_ID,
    FakeLLMProvider,
    auth_header,
    make_router,
    make_settings,
)

pytestmark = pytest.mark.anyio

TODAY = date(2026, 12, 20)
DATES = [date(2026, 1, 1), date(2026, 2, 1), date(2026, 3, 1)]


def _member(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": MEMBER_APPA,
        "family_id": FAMILY_ID,
        "display_name": "Krishnamurthy R",
        "nickname": "Appa",
        "relation": "father",
        "date_of_birth": "1968-03-12",
        "gender": "male",
        "conditions": [],
        "allergies": [],
    }
    data.update(overrides)
    return data


def _lab(
    value: float,
    measured_at: date | str,
    *,
    test_name: str = "HbA1c",
    test_code: str = "HBA1C",
    unit: str = "%",
    flag: str = "unknown",
    confirmed: bool = False,
    row_id: str | None = None,
) -> dict[str, Any]:
    measured = measured_at.isoformat() if isinstance(measured_at, date) else measured_at
    return {
        "id": row_id or f"lab-{test_name}-{measured}",
        "family_id": FAMILY_ID,
        "member_id": MEMBER_APPA,
        "document_id": "doc-trend",
        "test_name": test_name,
        "test_code": test_code,
        "value_numeric": value,
        "unit": unit,
        "flag": flag,
        "measured_at": measured,
        "confirmed_by_user": confirmed,
    }


def _hba1c_rows() -> list[dict[str, Any]]:
    return [
        _lab(5.6, DATES[0], confirmed=True),
        _lab(5.9, DATES[1], confirmed=True),
        _lab(6.2, DATES[2], confirmed=False),
    ]


def test_trend_direction_for_rising_falling_and_flat_hba1c():
    rising = compute_direction([5.6, 5.9, 6.2], DATES, stable_epsilon=0.03)
    assert rising.direction == "rising"
    assert rising.rate_per_month is not None and rising.rate_per_month > 0
    assert rising.total_change == pytest.approx(0.6)

    falling = compute_direction([7.8, 7.1, 6.4], DATES, stable_epsilon=0.03)
    assert falling.direction == "falling"
    assert falling.rate_per_month is not None and falling.rate_per_month < 0
    assert falling.total_change == pytest.approx(-1.4)

    flat = compute_direction([5.6, 5.6, 5.6], DATES, stable_epsilon=0.03)
    assert flat.direction == "stable"
    assert flat.total_change == 0
    assert flat.rate_per_month == 0


def test_fewer_than_three_points_returns_not_enough_history():
    stats = compute_direction([5.9, 6.2], DATES[:2])
    assert stats.direction == "not_enough_history"
    assert stats.rate_per_month is None

    items = build_trend_items(member=_member(), lab_results=_hba1c_rows()[:2], today=TODAY)
    assert len(items) == 1
    item = items[0]
    assert item.direction == "not_enough_history"
    assert item.point_count == 2
    assert item.risk_flag == "none"
    assert item.rate_per_month is None
    assert "not enough history" in item.explanation.lower()
    assert "worth discussing with your doctor" in item.explanation.lower()
    assert contains_forbidden_medical_wording(item.explanation) is None


def test_hba1c_rising_sequence_flags_moving_toward_borderline_high():
    items = build_trend_items(member=_member(), lab_results=_hba1c_rows(), today=TODAY)
    item = items[0]
    assert item.test_name == "HbA1c"
    assert item.direction == "rising"
    assert item.point_count == 3
    assert item.confirmed_count == 2
    assert item.unconfirmed_count == 1
    assert [point.confirmed_by_user for point in item.points] == [True, True, False]
    assert item.first_value == 5.6
    assert item.latest_value == 6.2
    assert item.latest_flag == "borderline"
    assert item.risk_flag == "moving_toward_borderline_high"
    assert item.risk_label == "Moving toward borderline/high"
    assert risk_label_for(item.risk_flag, "ta") != item.risk_label
    assert item.normal_high == 5.6
    assert item.borderline_high == 6.4
    assert "worth discussing with your doctor" in item.explanation.lower()
    assert contains_forbidden_medical_wording(item.explanation) is None


def test_age_and_gender_aware_ranges_are_used():
    rows = [
        _lab(11.8, DATES[0], test_name="Hemoglobin", test_code="HGB", unit="g/dL"),
        _lab(11.5, DATES[1], test_name="Hemoglobin", test_code="HGB", unit="g/dL"),
        _lab(11.2, DATES[2], test_name="Hemoglobin", test_code="HGB", unit="g/dL"),
    ]
    female = build_trend_items(
        member=_member(gender="female", date_of_birth="1980-01-01"),
        lab_results=rows,
        today=TODAY,
    )[0]
    male = build_trend_items(
        member=_member(gender="male", date_of_birth="1980-01-01"),
        lab_results=rows,
        today=TODAY,
    )[0]
    assert female.normal_low == 12.0
    assert female.normal_high == 15.5
    assert male.normal_low == 13.0
    assert male.normal_high == 17.0
    assert female.latest_flag == "borderline"
    assert male.latest_flag == "low"
    assert female.direction == "falling"
    assert male.direction == "falling"
    assert female.risk_flag == "moving_toward_borderline_low"
    assert male.risk_flag == "already_low_and_falling"


async def test_llm_explanation_is_sanitised_and_numbers_stay_deterministic():
    unsafe = json.dumps(
        {
            "explanations": [
                {
                    "test_name": "HbA1c",
                    "explanation": "You have diabetes and will develop kidney disease.",
                }
            ]
        }
    )
    provider = FakeLLMProvider("gemini", responses=[unsafe])
    agent = TrendRiskAgent(router=make_router(make_settings(), provider))

    result = await agent.analyze(
        member=_member(), lab_results=_hba1c_rows(), family_id=FAMILY_ID, today=TODAY
    )

    assert result.output is not None
    item = result.output.trends[0]
    assert item.direction == "rising"
    assert item.risk_flag == "moving_toward_borderline_high"
    assert item.explanation
    assert "you have" not in item.explanation.lower()
    assert "will develop" not in item.explanation.lower()
    assert "worth discussing with your doctor" in item.explanation.lower()
    assert any("safety_filter_replaced_explanation" in error for error in result.errors)


async def test_safe_llm_explanation_is_used_for_text_only():
    safe = json.dumps(
        {
            "explanations": [
                {
                    "test_name": "HbA1c",
                    "explanation": (
                        "HbA1c has moved up over three tests. "
                        "This is worth discussing with your doctor."
                    ),
                }
            ]
        }
    )
    provider = FakeLLMProvider("gemini", responses=[safe])
    agent = TrendRiskAgent(router=make_router(make_settings(), provider))

    result = await agent.analyze(
        member=_member(), lab_results=_hba1c_rows(), family_id=FAMILY_ID, today=TODAY
    )

    assert result.status == "ok"
    assert result.output is not None
    item = result.output.trends[0]
    assert item.explanation.startswith("HbA1c has moved up over three tests.")
    assert item.rate_per_month is not None
    assert provider.calls and "moving_toward_borderline_high" in provider.calls[0]["prompt"]


def test_seed_family_trends_endpoint_returns_hba1c_trend_with_flag(api_app, client, fake_gateway):
    for value, measured, confirmed in (
        (5.9, "2026-02-14", True),
        (6.4, "2026-05-16", True),
        (6.9, "2026-08-17", True),
        (7.8, "2026-11-18", False),
    ):
        fake_gateway.add(
            "lab_results",
            family_id=FAMILY_ID,
            member_id=MEMBER_APPA,
            document_id=f"doc-{measured}",
            test_name="HbA1c",
            test_code="HBA1C",
            value_numeric=value,
            unit="%",
            flag="high" if value > 6.4 else "borderline",
            measured_at=measured,
            confirmed_by_user=confirmed,
        )
    fake_gateway.add(
        "lab_results",
        family_id=FAMILY_ID,
        member_id=MEMBER_APPA,
        document_id="doc-fbs",
        test_name="Fasting Blood Sugar",
        test_code="FBS",
        value_numeric=142,
        unit="mg/dL",
        flag="high",
        measured_at="2026-11-18",
        confirmed_by_user=False,
    )

    response = client.get(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/trends",
        headers=auth_header(OWNER_ID),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["member_id"] == MEMBER_APPA
    assert body["not_enough_history"] is False
    assert "not a diagnosis" in body["disclaimer"].lower()
    trends = {item["test_name"]: item for item in body["trends"]}
    hba1c = trends["HbA1c"]
    assert hba1c["direction"] == "rising"
    assert hba1c["point_count"] == 4
    assert hba1c["confirmed_count"] == 3
    assert hba1c["unconfirmed_count"] == 1
    assert hba1c["risk_flag"] == "already_high_and_rising"
    assert hba1c["risk_label"]
    assert "worth discussing with your doctor" in hba1c["explanation"].lower()
    assert hba1c["normal_high"] == 5.6
    fbs = trends["Fasting Blood Sugar"]
    assert fbs["direction"] == "not_enough_history"
    assert "not enough history" in fbs["explanation"].lower()

    viewer = client.get(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/trends",
        headers=auth_header(VIEWER_ID),
    )
    assert viewer.status_code == 200

    outsider = client.get(
        f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/trends",
        headers=auth_header(OUTSIDER_ID),
    )
    assert outsider.status_code in {403, 404}
    assert outsider.json()["error"]["code"] == "NOT_FOUND"

    unauthenticated = client.get(f"/api/v1/families/{FAMILY_ID}/members/{MEMBER_APPA}/trends")
    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["error"]["code"] == "AUTH_ERROR"

    fake_gateway.add("family_users", family_id=OTHER_FAMILY_ID, user_id=OUTSIDER_ID, role="owner")
    own = client.get(
        f"/api/v1/families/{OTHER_FAMILY_ID}/members/{OTHER_MEMBER}/trends",
        headers=auth_header(OUTSIDER_ID),
    )
    assert own.status_code == 200
    assert own.json()["trends"] == []
    assert own.json()["not_enough_history"] is True


def test_missing_member_returns_404(api_app, client):
    response = client.get(
        f"/api/v1/families/{FAMILY_ID}/members/a0000000-0000-4000-8000-000000000099/trends",
        headers=auth_header(OWNER_ID),
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"
