"""Save extracted lab values and medicines in one database transaction."""

from __future__ import annotations

from typing import Any

from ..agents.state import LabValue, Medicine, SaveResult
from ..supabase import SupabaseGateway


def _lab_row(value: LabValue) -> dict[str, Any]:
    return {
        "test_name": value.test_name[:160],
        "test_code": value.test_code[:32] if value.test_code else None,
        "value_numeric": value.value_numeric,
        "value_text": value.value_text,
        "unit": value.unit[:40] if value.unit else None,
        "reference_low": value.reference_low,
        "reference_high": value.reference_high,
        "reference_text": value.reference_text[:120] if value.reference_text else None,
        "flag": value.classification,
        "measured_at": value.measured_at.isoformat() if value.measured_at else None,
    }


def _medicine_row(medicine: Medicine) -> dict[str, Any]:
    return {
        "name": medicine.name[:160],
        "dosage": medicine.dosage[:120] if medicine.dosage else None,
        "frequency": medicine.frequency[:200] if medicine.frequency else None,
        "route": (medicine.route or "oral")[:40],
        "purpose": medicine.purpose[:200] if medicine.purpose else None,
        "prescriber": medicine.prescriber[:160] if medicine.prescriber else None,
        "start_date": medicine.start_date.isoformat() if medicine.start_date else None,
        "end_date": medicine.end_date.isoformat() if medicine.end_date else None,
        "is_active": medicine.is_active,
    }


class ExtractionStore:
    """Call the transactional save RPC for one document."""

    def __init__(self, gateway: SupabaseGateway) -> None:
        self._gateway = gateway

    async def save_extraction(
        self,
        *,
        family_id: str,
        member_id: str,
        document_id: str,
        lab_values: list[LabValue],
        medicines: list[Medicine],
    ) -> SaveResult:
        lab_rows = [
            _lab_row(value)
            for value in lab_values
            if value.value_numeric is not None or (value.value_text or "").strip()
        ]
        medicine_rows = [_medicine_row(medicine) for medicine in medicines if medicine.name.strip()]
        result = await self._gateway.rpc(
            "save_document_extraction",
            {
                "p_family_id": family_id,
                "p_member_id": member_id,
                "p_document_id": document_id,
                "p_lab_results": lab_rows,
                "p_medications": medicine_rows,
            },
        )
        if isinstance(result, list) and result:
            result = result[0]
        counts = result if isinstance(result, dict) else {}
        return SaveResult(
            lab_results_saved=int(counts.get("lab_results", 0)),
            medications_saved=int(counts.get("medications", 0)),
        )
