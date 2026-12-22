"""Family-wide medicine safety agent.

The agent pulls active medicines for every family member and checks:

* drug-drug interactions (rules first, then RAG for explanation and citations);
* duplicate salts, including across members;
* elder-risk cautions from age and conditions (for example an NSAID with CKD);
* allergy conflicts.

All wording is guidance only. It never diagnoses, prescribes or changes a dose.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from ..services.drug_names import DrugCatalog, NormalizedMedicine, get_drug_catalog
from ..services.rag import NO_RELIABLE_REFERENCE, RAGService
from .state import (
    AgentResult,
    Citation,
    Finding,
    MatrixSeverity,
    MedicineMatrixRow,
    MedicineSafetyOutput,
    MemberMedicineMatrix,
    Severity,
)

logger = logging.getLogger(__name__)

INTERACTIONS_PATH = Path(__file__).resolve().parents[2] / "data" / "interactions.json"

_SEVERITY_RANK: dict[str, int] = {
    "info": 0,
    "low": 1,
    "moderate": 2,
    "high": 3,
    "critical": 4,
}


def _severity(value: Any, default: Severity = "moderate") -> Severity:
    text = str(value or "").strip().lower()
    if text in _SEVERITY_RANK:
        return text  # type: ignore[return-value]
    return default


def _confidence(severity: Severity, cited: bool) -> float:
    base = {
        "critical": 0.95,
        "high": 0.9,
        "moderate": 0.8,
        "low": 0.7,
        "info": 0.6,
    }.get(severity, 0.7)
    return round(base if cited else max(0.0, base - 0.1), 2)


@dataclass(frozen=True)
class InteractionRule:
    id: str
    pair: tuple[str, str]
    title: str
    severity: Severity
    mechanism: str
    when_to_ask_doctor: str
    rag_query: str
    reviewed_by: str = ""
    reviewed_at: str = ""


@dataclass(frozen=True)
class ElderCautionRule:
    id: str
    title: str
    ingredients: tuple[str, ...]
    min_age: int
    conditions: tuple[str, ...]
    severity: Severity
    mechanism: str
    when_to_ask_doctor: str
    rag_query: str
    reviewed_by: str = ""
    reviewed_at: str = ""


@dataclass(frozen=True)
class AllergyGroupRule:
    id: str
    title: str
    allergy: str
    aliases: tuple[str, ...]
    ingredients: tuple[str, ...]
    severity: Severity
    when_to_ask_doctor: str
    reviewed_by: str = ""
    reviewed_at: str = ""

    @property
    def allergy_label(self) -> str:
        return self.allergy.replace("_", " ")


@dataclass(frozen=True)
class InteractionData:
    rules: tuple[InteractionRule, ...]
    elder_cautions: tuple[ElderCautionRule, ...]
    allergy_groups: tuple[AllergyGroupRule, ...]


def _str_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if item is not None and str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _rule_text(raw: dict[str, Any], default: str = "") -> str:
    return str(
        raw.get("when_to_ask_doctor") or raw.get("ask_doctor") or raw.get("note") or default
    ).strip()


def load_interaction_data(path: Path | None = None) -> InteractionData:
    source = path or INTERACTIONS_PATH
    raw = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("interactions.json must be a JSON object.")

    rules: list[InteractionRule] = []
    for item in raw.get("rules") or raw.get("drug_pairs") or []:
        if not isinstance(item, dict):
            continue
        pair = item.get("pair") or item.get("ingredients") or []
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError(f"Interaction rule {item.get('id')!r} needs a pair of two salts.")
        first, second = str(pair[0]).strip().lower(), str(pair[1]).strip().lower()
        if not first or not second:
            raise ValueError(f"Interaction rule {item.get('id')!r} has an empty salt.")
        rule_id = str(item.get("id") or f"{first}_{second}").strip()
        rules.append(
            InteractionRule(
                id=rule_id,
                pair=(first, second),
                title=str(item.get("title") or f"{first.title()} with {second.title()}")[:200],
                severity=_severity(item.get("severity")),
                mechanism=str(item.get("mechanism") or "").strip(),
                when_to_ask_doctor=_rule_text(
                    item, "These medicines may interact. Discuss with your doctor."
                ),
                rag_query=str(
                    item.get("rag_query") or f"{first} {second} drug interaction"
                ).strip(),
                reviewed_by=str(item.get("reviewed_by") or "").strip(),
                reviewed_at=str(item.get("reviewed_at") or "").strip(),
            )
        )

    elder_cautions: list[ElderCautionRule] = []
    for item in raw.get("elder_cautions") or []:
        if not isinstance(item, dict):
            continue
        ingredients = tuple(
            str(name).strip().lower()
            for name in (item.get("ingredients") or [])
            if str(name).strip()
        )
        if not ingredients:
            continue
        rule_id = str(item.get("id") or "elder_caution").strip()
        elder_cautions.append(
            ElderCautionRule(
                id=rule_id,
                title=str(item.get("title") or "Elder medicine caution")[:200],
                ingredients=ingredients,
                min_age=int(item.get("min_age") or 60),
                conditions=tuple(
                    str(condition).strip()
                    for condition in (item.get("conditions") or [])
                    if str(condition).strip()
                ),
                severity=_severity(item.get("severity")),
                mechanism=str(item.get("mechanism") or "").strip(),
                when_to_ask_doctor=_rule_text(
                    item, "This medicine may be risky at this age. Discuss with your doctor."
                ),
                rag_query=str(
                    item.get("rag_query") or f"{ingredients[0]} older adults caution"
                ).strip(),
                reviewed_by=str(item.get("reviewed_by") or "").strip(),
                reviewed_at=str(item.get("reviewed_at") or "").strip(),
            )
        )

    allergy_groups: list[AllergyGroupRule] = []
    for item in raw.get("allergy_groups") or []:
        if not isinstance(item, dict):
            continue
        ingredients = tuple(
            str(name).strip().lower()
            for name in (item.get("ingredients") or [])
            if str(name).strip()
        )
        if not ingredients:
            continue
        allergy = str(item.get("allergy") or "").strip()
        aliases = tuple(
            str(alias).strip()
            for alias in (item.get("allergy_aliases") or [allergy])
            if str(alias).strip()
        )
        allergy_groups.append(
            AllergyGroupRule(
                id=str(item.get("id") or allergy or "allergy").strip(),
                title=str(item.get("title") or "Possible allergy conflict")[:200],
                allergy=allergy or "allergy",
                aliases=aliases,
                ingredients=ingredients,
                severity=_severity(item.get("severity"), "high"),
                when_to_ask_doctor=_rule_text(
                    item, "Discuss with your doctor or pharmacist before taking it."
                ),
                reviewed_by=str(item.get("reviewed_by") or "").strip(),
                reviewed_at=str(item.get("reviewed_at") or "").strip(),
            )
        )

    return InteractionData(
        rules=tuple(rules),
        elder_cautions=tuple(elder_cautions),
        allergy_groups=tuple(allergy_groups),
    )


@lru_cache(maxsize=1)
def get_interaction_data() -> InteractionData:
    return load_interaction_data()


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


def member_age(date_of_birth: Any, on_date: date | None = None) -> int | None:
    born = _to_date(date_of_birth)
    reference = on_date or date.today()
    if born is None:
        return None
    years = reference.year - born.year - ((reference.month, reference.day) < (born.month, born.day))
    if years < 0 or years > 130:
        return None
    return years


def _normalize_condition(value: Any) -> str:
    text = str(value or "").lower().replace("_", " ").replace("-", " ")
    return " ".join(text.split())


def _condition_matches(conditions: list[str], expected_conditions: tuple[str, ...]) -> bool:
    if not expected_conditions:
        return True
    normalized = [_normalize_condition(item) for item in conditions if _normalize_condition(item)]
    for expected in expected_conditions:
        needle = _normalize_condition(expected)
        if not needle:
            continue
        for actual in normalized:
            if needle in actual or (len(actual) >= 4 and actual in needle):
                return True
    return False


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


def _member_name(member: dict[str, Any]) -> str:
    name = member.get("display_name") or member.get("nickname") or "Family member"
    return str(name).strip() or "Family member"


def _medicine_name(medicine: dict[str, Any]) -> str:
    name = medicine.get("name") or "Medicine"
    return str(name).strip() or "Medicine"


def _medicine_id(medicine: dict[str, Any], fallback: str) -> str:
    value = medicine.get("id") or medicine.get("medicine_id")
    return str(value) if value else fallback


def _description(*parts: str) -> str:
    cleaned = [" ".join((part or "").split()) for part in parts if (part or "").strip()]
    if not cleaned:
        return "No detail available."
    text = " ".join(cleaned)
    if len(text) <= 600:
        return text
    tail = cleaned[-1]
    head = " ".join(cleaned[:-1])
    room = max(0, 600 - len(tail) - 1)
    combined = (head[:room].rstrip() + " " + tail).strip()
    return combined[:600]


class MedicineSafetyAgent:
    """Deterministic family-wide medicine checks with cited RAG explanations."""

    def __init__(
        self,
        *,
        rag: RAGService | None = None,
        catalog: DrugCatalog | None = None,
        data: InteractionData | None = None,
    ) -> None:
        self._rag = rag
        self._catalog = catalog or get_drug_catalog()
        self._data = data or get_interaction_data()

    async def load_family(
        self, gateway: Any, family_id: str
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Pull all family members and active medicines for the family."""
        members = await gateway.select(
            "family_members",
            columns="*",
            eq={"family_id": family_id},
        )
        medications = await gateway.select(
            "medications",
            columns="*",
            eq={"family_id": family_id, "is_active": True},
        )
        return list(members), list(medications)

    async def check_family(self, gateway: Any, family_id: str) -> AgentResult[MedicineSafetyOutput]:
        members, medications = await self.load_family(gateway, family_id)
        return await self.analyze(members=members, medications=medications, family_id=family_id)

    async def analyze(
        self,
        *,
        members: list[dict[str, Any]],
        medications: list[dict[str, Any]],
        family_id: str | None = None,
        today: date | None = None,
    ) -> AgentResult[MedicineSafetyOutput]:
        reference_today = today or date.today()
        members_by_id: dict[str, dict[str, Any]] = {}
        for member in members:
            member_id = str(member.get("id") or "").strip()
            if member_id:
                members_by_id[member_id] = member

        normalized_meds: list[tuple[dict[str, Any], NormalizedMedicine]] = []
        meds_by_member: dict[str, list[tuple[dict[str, Any], NormalizedMedicine]]] = {}
        for medicine in medications:
            if not _is_active(medicine, reference_today):
                continue
            member_id = str(medicine.get("member_id") or "").strip()
            if not member_id or member_id not in members_by_id:
                continue
            name = _medicine_name(medicine)
            normalized = self._catalog.normalize_medicine(name)
            if not normalized.ingredients:
                continue
            normalized_meds.append((medicine, normalized))
            meds_by_member.setdefault(member_id, []).append((medicine, normalized))

        findings: list[Finding] = []
        no_reliable_reference = False
        rag_errors: list[str] = []
        rag_cache: dict[str, list[Citation]] = {}

        async def citations_for(query: str) -> tuple[list[Citation], bool]:
            nonlocal no_reliable_reference
            key = " ".join((query or "").split())
            if not key:
                no_reliable_reference = True
                return [], True
            if key in rag_cache:
                citations = rag_cache[key]
                if not citations:
                    no_reliable_reference = True
                return list(citations), not citations
            if self._rag is None:
                rag_cache[key] = []
                no_reliable_reference = True
                return [], True
            try:
                result = await self._rag.search(key)
            except Exception as exc:  # noqa: BLE001 - keep deterministic findings usable
                logger.warning("Knowledge lookup failed for %r: %s", key, exc)
                message = f"rag:{type(exc).__name__}: {exc}"[:300]
                if message not in rag_errors:
                    rag_errors.append(message)
                rag_cache[key] = []
                no_reliable_reference = True
                return [], True
            citations = list(result.citations)
            if not citations or result.message == NO_RELIABLE_REFERENCE:
                citations = []
                no_reliable_reference = True
            rag_cache[key] = citations
            return list(citations), not citations

        # 1) Drug-drug interactions: rules first, then RAG for citations.
        interactions: dict[tuple[str, str], Finding] = {}
        for member_id, member_meds in meds_by_member.items():
            member = members_by_id[member_id]
            member_label = _member_name(member)
            for i in range(len(member_meds)):
                med_i, norm_i = member_meds[i]
                ingredients_i = set(norm_i.ingredients)
                for j in range(i + 1, len(member_meds)):
                    med_j, norm_j = member_meds[j]
                    ingredients_j = set(norm_j.ingredients)
                    for rule in self._data.rules:
                        first, second = rule.pair
                        if not (
                            (first in ingredients_i and second in ingredients_j)
                            or (second in ingredients_i and first in ingredients_j)
                        ):
                            continue
                        key = (member_id, rule.id)
                        ids = [
                            _medicine_id(med_i, f"{member_id}-{i}"),
                            _medicine_id(med_j, f"{member_id}-{j}"),
                        ]
                        names = [_medicine_name(med_i), _medicine_name(med_j)]
                        existing = interactions.get(key)
                        if existing is not None:
                            for item in ids:
                                if item not in existing.medicine_ids:
                                    existing.medicine_ids.append(item)
                            for item in names:
                                if item not in existing.medicine_names:
                                    existing.medicine_names.append(item)
                            continue
                        citations, missing = await citations_for(rule.rag_query)
                        reference = (
                            " No reliable reference found in the knowledge base." if missing else ""
                        )
                        finding = Finding(
                            category="drug_interaction",
                            title=rule.title,
                            description=_description(
                                rule.mechanism, rule.when_to_ask_doctor, reference
                            ),
                            severity=rule.severity,
                            confidence=_confidence(rule.severity, bool(citations)),
                            citation_chunk_ids=[citation.chunk_id for citation in citations],
                            citations=citations,
                            member_id=member_id,
                            member_name=member_label,
                            medicine_ids=ids,
                            medicine_names=names,
                        )
                        interactions[key] = finding
                        findings.append(finding)

        # 2) Elder-risk cautions from age and conditions (for example NSAID + CKD).
        for member_id, member_meds in meds_by_member.items():
            member = members_by_id[member_id]
            member_label = _member_name(member)
            age = member_age(member.get("date_of_birth"), reference_today)
            if age is None:
                continue
            conditions = _str_list(member.get("conditions"))
            for index, (medicine, normalized) in enumerate(member_meds):
                ingredients = set(normalized.ingredients)
                matches: list[ElderCautionRule] = []
                for rule in self._data.elder_cautions:
                    if age < rule.min_age:
                        continue
                    if not (ingredients & set(rule.ingredients)):
                        continue
                    if not _condition_matches(conditions, rule.conditions):
                        continue
                    matches.append(rule)
                if not matches:
                    continue
                matches.sort(
                    key=lambda rule: (
                        _SEVERITY_RANK.get(rule.severity, 0),
                        1 if rule.conditions else 0,
                    ),
                    reverse=True,
                )
                rule = matches[0]
                citations, missing = await citations_for(rule.rag_query)
                reference = " No reliable reference found in the knowledge base." if missing else ""
                context = f"{member_label} is {age} years old."
                if conditions:
                    context += f" Recorded conditions include {', '.join(conditions)}."
                finding = Finding(
                    category="elder_caution",
                    title=rule.title,
                    description=_description(
                        context, rule.mechanism, rule.when_to_ask_doctor, reference
                    ),
                    severity=rule.severity,
                    confidence=_confidence(rule.severity, bool(citations)),
                    citation_chunk_ids=[citation.chunk_id for citation in citations],
                    citations=citations,
                    member_id=member_id,
                    member_name=member_label,
                    medicine_ids=[_medicine_id(medicine, f"{member_id}-{index}")],
                    medicine_names=[_medicine_name(medicine)],
                )
                findings.append(finding)

        # 3) Duplicate salts across the whole family (same member or across members).
        usage: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = {}
        for medicine, normalized in normalized_meds:
            member_id = str(medicine.get("member_id") or "")
            member = members_by_id.get(member_id)
            if member is None:
                continue
            for ingredient in normalized.ingredients:
                usage.setdefault(ingredient, []).append((member, medicine))
        for ingredient, entries in usage.items():
            if len(entries) < 2:
                continue
            member_ids = {str(member.get("id")) for member, _ in entries}
            single_member = entries[0][0] if len(member_ids) == 1 else None
            labels: list[str] = []
            for member, medicine in entries:
                label = f"{_member_name(member)} ({_medicine_name(medicine)})"
                if label not in labels:
                    labels.append(label)
            salt_name = self._catalog.display_name(ingredient)
            finding = Finding(
                category="duplicate_salt",
                title=f"Duplicate salt: {salt_name}",
                description=_description(
                    f"The same active salt ({salt_name}) appears in {len(entries)} active "
                    f"medicines: {', '.join(labels)}.",
                    "Taking two medicines with the same salt may increase the risk of double "
                    "dosing.",
                    "Discuss with your doctor or pharmacist before changing anything.",
                ),
                severity="moderate",
                confidence=0.95,
                member_id=str(single_member.get("id")) if single_member is not None else None,
                member_name=_member_name(single_member) if single_member is not None else None,
                medicine_ids=[
                    _medicine_id(medicine, f"dup-{ingredient}-{position}")
                    for position, (_, medicine) in enumerate(entries)
                ],
                medicine_names=[_medicine_name(medicine) for _, medicine in entries],
            )
            findings.append(finding)

        # 4) Allergy conflicts from recorded member allergies.
        for member_id, member_meds in meds_by_member.items():
            member = members_by_id[member_id]
            member_label = _member_name(member)
            allergies = {_normalize_condition(item) for item in _str_list(member.get("allergies"))}
            if not allergies:
                continue
            for index, (medicine, normalized) in enumerate(member_meds):
                ingredients = set(normalized.ingredients)
                for group in self._data.allergy_groups:
                    aliases = {
                        _normalize_condition(alias)
                        for alias in (group.allergy, *group.aliases)
                        if _normalize_condition(alias)
                    }
                    if not (aliases & allergies):
                        continue
                    overlap = ingredients & set(group.ingredients)
                    if not overlap:
                        continue
                    matched_salt = self._catalog.display_name(sorted(overlap)[0])
                    finding = Finding(
                        category="allergy_conflict",
                        title=group.title,
                        description=_description(
                            f"{member_label} has a recorded allergy to {group.allergy_label}. "
                            f"{_medicine_name(medicine)} contains {matched_salt}, which may "
                            "belong to this group. This may cause an allergic reaction.",
                            group.when_to_ask_doctor,
                        ),
                        severity=group.severity,
                        confidence=0.95,
                        member_id=member_id,
                        member_name=member_label,
                        medicine_ids=[_medicine_id(medicine, f"{member_id}-{index}")],
                        medicine_names=[_medicine_name(medicine)],
                    )
                    findings.append(finding)

        findings.sort(key=lambda finding: -_SEVERITY_RANK.get(finding.severity, 0))

        # Build the member-by-medicine matrix from all findings.
        matrix: list[MemberMedicineMatrix] = []
        for member in members:
            member_id = str(member.get("id") or "").strip()
            if not member_id:
                continue
            member_meds = meds_by_member.get(member_id, [])
            rows: list[MedicineMatrixRow] = []
            for index, (medicine, normalized) in enumerate(member_meds):
                medicine_id = _medicine_id(medicine, f"{member_id}-{index}")
                related = [finding for finding in findings if medicine_id in finding.medicine_ids]
                severity: MatrixSeverity = "none"
                best_rank = -1
                for finding in related:
                    rank = _SEVERITY_RANK.get(finding.severity, 0)
                    if rank > best_rank:
                        best_rank = rank
                        severity = finding.severity
                citations: list[Citation] = []
                seen_chunks: set[str] = set()
                for finding in sorted(
                    related, key=lambda item: -_SEVERITY_RANK.get(item.severity, 0)
                ):
                    for citation in finding.citations:
                        if citation.chunk_id not in seen_chunks:
                            seen_chunks.add(citation.chunk_id)
                            citations.append(citation)
                rows.append(
                    MedicineMatrixRow(
                        medicine_id=medicine_id,
                        name=_medicine_name(medicine),
                        dosage=str(medicine["dosage"]) if medicine.get("dosage") else None,
                        ingredients=list(normalized.ingredients),
                        severity=severity,
                        citations=citations,
                    )
                )
            matrix.append(
                MemberMedicineMatrix(
                    member_id=member_id,
                    member_name=_member_name(member),
                    nickname=str(member["nickname"]) if member.get("nickname") else None,
                    relationship=str(member["relation"]) if member.get("relation") else None,
                    age=member_age(member.get("date_of_birth"), reference_today),
                    conditions=_str_list(member.get("conditions")),
                    allergies=_str_list(member.get("allergies")),
                    medicines=rows,
                )
            )

        degraded_agents = ["rag"] if rag_errors else []
        return AgentResult(
            agent="medicine_safety",
            status="degraded" if rag_errors else "ok",
            output=MedicineSafetyOutput(
                family_id=family_id,
                findings=findings,
                interaction_matrix=matrix,
                no_reliable_reference_found=no_reliable_reference,
            ),
            mode="rule_fallback" if rag_errors else "deterministic",
            degraded_agents=degraded_agents,
            errors=rag_errors,
        )
