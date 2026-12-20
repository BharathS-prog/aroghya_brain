"""Drug name normalization and generic lookup tests."""

from __future__ import annotations

import pytest

from app.services.drug_names import get_drug_catalog


@pytest.mark.parametrize(
    ("brand_name", "salt_name", "expected"),
    [
        ("Glycomet 500", "Metformin 500 mg", ["metformin"]),
        ("Glucophage 500 mg", "Metformin Hydrochloride 500 mg", ["metformin"]),
        ("Dolo 650", "Paracetamol 650 mg", ["paracetamol"]),
        ("Crocin 650", "Acetaminophen 650 mg", ["paracetamol"]),
        ("Thyronorm 50 mcg", "Levothyroxine 50 mcg", ["levothyroxine"]),
        ("Eltroxin 50 mcg", "Levothyroxine Sodium 50 mcg", ["levothyroxine"]),
        ("Amlong 5 mg", "Amlodipine 5 mg", ["amlodipine"]),
        ("Stamlo 5 mg", "Amlodipine Besylate 5 mg", ["amlodipine"]),
        ("Brufen 400 mg", "Ibuprofen 400 mg", ["ibuprofen"]),
        ("Atorva 10 mg", "Atorvastatin Calcium 10 mg", ["atorvastatin"]),
        ("Shelcal 500", "Calcium Carbonate + Vitamin D3", ["calcium carbonate", "vitamin d3"]),
        ("Calcimax 500", "Calcium Carbonate + Vitamin D3", ["calcium carbonate", "vitamin d3"]),
        ("Combiflam", "Ibuprofen + Paracetamol", ["ibuprofen", "paracetamol"]),
        (
            "Tab. Amlodipine 5 mg",
            "Amlodipine 5 mg",
            ["amlodipine"],
        ),
    ],
)
def test_brand_and_salt_names_map_to_same_ingredients(brand_name, salt_name, expected):
    catalog = get_drug_catalog()
    brand = catalog.normalize_medicine(brand_name)
    salt = catalog.normalize_medicine(salt_name)

    assert brand.ingredients == tuple(expected)
    assert salt.ingredients == tuple(expected)
    assert brand.ingredients == salt.ingredients


def test_brand_normalization_keeps_brand_key_for_generic_lookup():
    catalog = get_drug_catalog()
    brand = catalog.normalize_medicine("Glycomet 500 mg")
    salt = catalog.normalize_medicine("Metformin 500 mg")

    assert brand.brand == "glycomet"
    assert salt.brand is None
    option = catalog.generic_option(brand)
    assert option is not None
    assert option.salt == "Metformin"
    assert option.generic == "Metformin"
    assert option.brand_name == "Glycomet"
    assert option.brand_price_approx_inr == 28.0
    assert option.generic_price_approx_inr == 12.0
    assert option.jan_aushadhi is True
    assert option.jan_aushadhi_price_approx_inr == 6.0

    generic_option = catalog.generic_option(salt)
    assert generic_option is not None
    assert generic_option.generic == "Metformin"
    assert generic_option.brand_name is None
    assert generic_option.brand_price_approx_inr is None
    assert generic_option.generic_price_approx_inr == 12.0


def test_combination_brand_and_salt_get_combination_generic():
    catalog = get_drug_catalog()
    option = catalog.generic_option(catalog.normalize_medicine("Shelcal 500"))
    salt_option = catalog.generic_option(
        catalog.normalize_medicine("Calcium Carbonate + Vitamin D3")
    )

    assert option is not None
    assert salt_option is not None
    assert option.generic == "Calcium Carbonate + Vitamin D3"
    assert salt_option.generic == "Calcium Carbonate + Vitamin D3"
    assert option.jan_aushadhi is True
    assert option.brand_price_approx_inr == 110.0
    assert option.jan_aushadhi_price_approx_inr == 30.0


def test_unknown_medicine_passes_through_without_generic():
    catalog = get_drug_catalog()
    normalized = catalog.normalize_medicine("Some Unknown Herbal Tonic")

    assert normalized.ingredients == ("some unknown herbal tonic",)
    assert catalog.generic_option(normalized) is None
    assert catalog.normalize_medicine("   ").ingredients == ()
