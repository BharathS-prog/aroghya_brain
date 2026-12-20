"""Cost Saver agent: same-salt generic suggestions with approximate prices.

Every price is labelled approximate. The agent never changes a medicine; it
only lists lower-cost same-salt generic options for discussion.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from ..services.drug_names import DrugCatalog, get_drug_catalog
from .state import (
    AgentResult,
    CostSaverOutput,
    CostSavingSuggestion,
)


def _to_date(value: Any) -> date | None:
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


def _is_active(medicine: dict[str, Any], today: date) -> bool:
    raw_active = medicine.get("is_active")
    if raw_active is not None and not isinstance(raw_active, str):
        if not bool(raw_active):
            return False
    elif isinstance(raw_active, str):
        if raw_active.strip().lower() in {"false", "0", "no", "inactive"}:
            return False
    end_date = _to_date(medicine.get("end_date"))
    if end_date is not None and end_date < today:
        return False
    return True


def _member_name(member: dict[str, Any] | None) -> str | None:
    if member is None:
        return None
    name = member.get("display_name") or member.get("nickname")
    return str(name).strip() if name else None


class CostSaverAgent:
    """Look up same-salt generics and approximate savings for active medicines."""

    def __init__(self, catalog: DrugCatalog | None = None) -> None:
        self._catalog = catalog or get_drug_catalog()

    async def analyze(
        self,
        *,
        members: list[dict[str, Any]],
        medications: list[dict[str, Any]],
        today: date | None = None,
    ) -> AgentResult[CostSaverOutput]:
        reference_today = today or date.today()
        members_by_id = {
            str(member.get("id")): member
            for member in members
            if str(member.get("id") or "").strip()
        }
        suggestions: list[CostSavingSuggestion] = []
        for medicine in medications:
            if not _is_active(medicine, reference_today):
                continue
            member_id = str(medicine.get("member_id") or "").strip()
            member = members_by_id.get(member_id) if member_id else None
            if member_id and member_id not in members_by_id:
                continue
            raw_name = str(medicine.get("name") or "").strip()
            if not raw_name:
                continue
            normalized = self._catalog.normalize_medicine(raw_name)
            option = self._catalog.generic_option(normalized)
            if option is None:
                continue

            prices = [
                price
                for price in (
                    option.generic_price_approx_inr,
                    option.jan_aushadhi_price_approx_inr,
                )
                if price is not None
            ]
            lowest = min(prices) if prices else None
            saving: float | None = None
            if option.brand_price_approx_inr is not None and lowest is not None:
                saving = round(max(0.0, option.brand_price_approx_inr - lowest), 2)

            suggestions.append(
                CostSavingSuggestion(
                    member_id=member_id or None,
                    member_name=_member_name(member),
                    medicine_id=str(medicine["id"]) if medicine.get("id") else None,
                    medicine_name=raw_name,
                    dosage=str(medicine["dosage"]) if medicine.get("dosage") else None,
                    salt=option.salt,
                    generic_name=option.generic,
                    brand_name=option.brand_name,
                    brand_price_approx_inr=option.brand_price_approx_inr,
                    generic_price_approx_inr=option.generic_price_approx_inr,
                    jan_aushadhi=option.jan_aushadhi,
                    jan_aushadhi_price_approx_inr=option.jan_aushadhi_price_approx_inr,
                    estimated_saving_approx_inr=saving,
                    pack=option.pack,
                    price_label="approximate",
                )
            )

        total = round(sum(item.estimated_saving_approx_inr or 0.0 for item in suggestions), 2)
        return AgentResult(
            agent="cost_saver",
            status="ok",
            output=CostSaverOutput(
                suggestions=suggestions,
                total_potential_saving_approx_inr=total,
                prices_approximate=True,
                price_note=self._catalog.price_note,
            ),
            mode="deterministic",
        )
