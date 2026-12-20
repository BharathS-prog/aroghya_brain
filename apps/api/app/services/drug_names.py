"""Medicine name normalization and same-salt generic lookup.

Brand names, salt names and strengths all map to canonical ingredient keys
using ``data/generics.json``. For example, ``Glycomet 500`` and
``Metformin 500 mg`` both become ``metformin``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

GENERICS_PATH = Path(__file__).resolve().parents[2] / "data" / "generics.json"

_FORM_WORDS = (
    "tablet",
    "tablets",
    "tab",
    "tabs",
    "capsule",
    "capsules",
    "cap",
    "caps",
    "syrup",
    "syp",
    "injection",
    "inj",
    "suspension",
    "susp",
    "drops",
    "drop",
    "ointment",
    "cream",
    "gel",
    "sr",
    "er",
    "cr",
    "xr",
    "mr",
    "od",
    "bd",
    "tds",
    "sos",
)
_FORM_RE = re.compile(r"\b(?:" + "|".join(_FORM_WORDS) + r")\b\.?")
_STRENGTH_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|micrograms?|g|gm|ml|iu|units?|%)\b", re.IGNORECASE
)
_STANDALONE_NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?\b")
_SPLIT_RE = re.compile(r"\+|/|&|,|\band\b", re.IGNORECASE)


@dataclass(frozen=True)
class GenericOption:
    ingredients: tuple[str, ...]
    salt: str
    generic: str
    generic_price_approx_inr: float | None
    jan_aushadhi: bool
    jan_aushadhi_price_approx_inr: float | None
    pack: str | None = None
    brand_name: str | None = None
    brand_price_approx_inr: float | None = None


@dataclass(frozen=True)
class NormalizedMedicine:
    raw: str
    normalized: str
    ingredients: tuple[str, ...]
    salt_display: str
    brand: str | None = None


def _clean(text: str) -> str:
    value = (text or "").lower()
    value = _FORM_RE.sub(" ", value)
    value = _STRENGTH_RE.sub(" ", value)
    value = _STANDALONE_NUMBER_RE.sub(" ", value)
    value = re.sub(r"[^a-z0-9+\s]", " ", value)
    return " ".join(value.split())


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class DrugCatalog:
    """Loaded generics.json with normalization and generic lookup."""

    def __init__(self, data: dict[str, Any]) -> None:
        self._raw = data
        self._brands: dict[str, dict[str, Any]] = {}
        for key, entry in (data.get("brands") or {}).items():
            if isinstance(entry, dict):
                self._brands[_clean(str(key))] = entry
        self._brands_by_length = sorted(self._brands, key=len, reverse=True)

        self._salts: dict[str, dict[str, Any]] = {}
        aliases: dict[str, tuple[str, ...]] = {}
        for key, entry in (data.get("salts") or {}).items():
            canonical = _clean(str(key))
            if not canonical or not isinstance(entry, dict):
                continue
            self._salts[canonical] = entry
            aliases[canonical] = (canonical,)
            salt_name = _clean(str(entry.get("salt") or ""))
            if salt_name:
                aliases.setdefault(salt_name, (canonical,))
            generic = _clean(str(entry.get("generic") or ""))
            if generic:
                aliases.setdefault(generic, (canonical,))
        for alias, targets in (data.get("salt_aliases") or {}).items():
            cleaned_alias = _clean(str(alias))
            if not cleaned_alias:
                continue
            if isinstance(targets, str):
                items = [targets]
            elif isinstance(targets, list):
                items = [str(item) for item in targets]
            else:
                items = []
            canonical_targets = tuple(_clean(item) for item in items if _clean(item))
            if canonical_targets:
                aliases[cleaned_alias] = canonical_targets
        self._aliases = aliases
        self._alias_keys = sorted(aliases, key=len, reverse=True)

        self._combinations: dict[str, dict[str, Any]] = {}
        for key, entry in (data.get("combination_generics") or {}).items():
            if not isinstance(entry, dict):
                continue
            key_clean = _clean(str(key))
            self._combinations[key_clean] = entry
            ingredients = entry.get("ingredients")
            if isinstance(ingredients, list) and ingredients:
                sorted_key = " + ".join(sorted(_clean(str(item)) for item in ingredients))
                self._combinations.setdefault(sorted_key, entry)

    @classmethod
    def load(cls, path: Path | None = None) -> DrugCatalog:
        source = path or GENERICS_PATH
        return cls(json.loads(source.read_text(encoding="utf-8")))

    @property
    def price_note(self) -> str:
        return str(
            self._raw.get("price_note")
            or "All prices are approximate and may vary by pharmacy, pack size and city."
        )

    def _find_brand(self, text: str) -> str | None:
        if not text:
            return None
        if text in self._brands:
            return text
        for key in self._brands_by_length:
            if text.startswith(key + " ") or text.endswith(" " + key) or f" {key} " in text:
                return key
        return None

    def _resolve_component(self, component: str) -> tuple[str, ...]:
        brand_key = self._find_brand(component)
        if brand_key is not None:
            entry = self._brands[brand_key]
            ingredients = entry.get("ingredients")
            if isinstance(ingredients, list) and ingredients:
                return tuple(_clean(str(item)) for item in ingredients if _clean(str(item)))
            salt = entry.get("salt")
            if isinstance(salt, str) and _clean(salt):
                return (_clean(salt),)
        if component in self._aliases:
            return self._aliases[component]
        for alias in self._alias_keys:
            if component.startswith(alias + " ") or component.endswith(" " + alias):
                return self._aliases[alias]
        return (component,) if component else ()

    def _display(self, ingredient: str) -> str:
        entry = self._salts.get(ingredient)
        if entry:
            return str(entry.get("salt") or entry.get("generic") or ingredient)
        for candidate, value in self._combinations.items():
            if ingredient == candidate:
                return str(value.get("salt") or value.get("generic") or ingredient)
        return ingredient.title()

    def normalize_medicine(self, name: str) -> NormalizedMedicine:
        raw = name or ""
        cleaned = _clean(raw)
        if not cleaned:
            return NormalizedMedicine(raw=raw, normalized="", ingredients=(), salt_display="")

        brand_key = self._find_brand(cleaned)
        if brand_key is not None:
            ingredients = self._resolve_component(brand_key)
        else:
            ingredients_list: list[str] = []
            for part in _SPLIT_RE.split(cleaned):
                component = " ".join(part.split())
                if not component:
                    continue
                for ingredient in self._resolve_component(component):
                    if ingredient and ingredient not in ingredients_list:
                        ingredients_list.append(ingredient)
            ingredients = tuple(ingredients_list)

        salt_display = " + ".join(self._display(item) for item in ingredients)
        return NormalizedMedicine(
            raw=raw,
            normalized=cleaned,
            ingredients=ingredients,
            salt_display=salt_display,
            brand=brand_key,
        )

    def normalize_ingredients(self, name: str) -> list[str]:
        return list(self.normalize_medicine(name).ingredients)

    def display_name(self, ingredient: str) -> str:
        """Human-readable salt name for a canonical ingredient key."""
        return self._display(ingredient)

    def generic_option(self, normalized: NormalizedMedicine) -> GenericOption | None:
        ingredients = normalized.ingredients
        if not ingredients:
            return None

        entry: dict[str, Any] | None = None
        if len(ingredients) > 1:
            combination_key = " + ".join(ingredients)
            sorted_key = " + ".join(sorted(ingredients))
            entry = self._combinations.get(combination_key) or self._combinations.get(sorted_key)
        if entry is None and len(ingredients) == 1:
            entry = self._salts.get(ingredients[0])
        if entry is None:
            return None

        brand_entry: dict[str, Any] | None = None
        if normalized.brand:
            candidate = self._brands.get(normalized.brand)
            if candidate is not None:
                brand_ingredients = candidate.get("ingredients")
                if (
                    isinstance(brand_ingredients, list)
                    and tuple(_clean(str(item)) for item in brand_ingredients) == ingredients
                ):
                    brand_entry = candidate

        return GenericOption(
            ingredients=ingredients,
            salt=str(entry.get("salt") or " + ".join(self._display(item) for item in ingredients)),
            generic=str(entry.get("generic") or entry.get("salt") or ingredients[0].title()),
            generic_price_approx_inr=_optional_float(entry.get("generic_price_approx_inr")),
            jan_aushadhi=bool(entry.get("jan_aushadhi", False)),
            jan_aushadhi_price_approx_inr=_optional_float(
                entry.get("jan_aushadhi_price_approx_inr")
            ),
            pack=str(entry["pack"]) if entry.get("pack") else None,
            brand_name=(
                str(brand_entry.get("brand") or normalized.brand)
                if brand_entry is not None
                else None
            ),
            brand_price_approx_inr=(
                _optional_float(brand_entry.get("brand_price_approx_inr"))
                if brand_entry is not None
                else None
            ),
        )


@lru_cache(maxsize=1)
def get_drug_catalog() -> DrugCatalog:
    return DrugCatalog.load()


def normalize_ingredients(name: str, catalog: DrugCatalog | None = None) -> list[str]:
    return (catalog or get_drug_catalog()).normalize_ingredients(name)


def normalize_medicine(name: str, catalog: DrugCatalog | None = None) -> NormalizedMedicine:
    return (catalog or get_drug_catalog()).normalize_medicine(name)
