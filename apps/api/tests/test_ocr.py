"""OCR service tests with the synthetic sample reports."""

from __future__ import annotations

import io
from pathlib import Path

import pytesseract
import pytest
from PIL import Image

from app.config import Settings
from app.errors import OCRError, UnsupportedFileError
from app.services import ocr as ocr_module
from app.services.ocr import OCRService
from tests.pdf_utils import make_text_pdf

ROOT = Path(__file__).resolve().parents[3]
SAMPLES = ROOT / "samples"


def _settings(**overrides) -> Settings:
    values = {"_env_file": None, "ocr_languages": "eng+tam"}
    values.update(overrides)
    return Settings(**values)


def _png_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (300, 80), "white").save(buffer, format="PNG")
    return buffer.getvalue()


def _sample_pdf(name: str) -> bytes:
    lines = (SAMPLES / name).read_text(encoding="utf-8").splitlines()
    return make_text_pdf(lines)


def test_digital_pdf_uses_pdfplumber_for_appa_sample():
    result = OCRService(_settings()).extract(
        _sample_pdf("appa_blood_report.txt"), "application/pdf", "appa.pdf"
    )
    assert result.method == "pdfplumber"
    assert result.confidence == 1.0
    assert result.pages == 1
    assert "HbA1c" in result.text
    assert "7.8" in result.text
    assert "Fasting Blood Sugar" in result.text
    assert "142" in result.text
    assert "HIGH" in result.text


def test_digital_pdf_uses_pdfplumber_for_amma_sample():
    result = OCRService(_settings()).extract(
        _sample_pdf("amma_thyroid_report.txt"), "application/pdf", "amma.pdf"
    )
    assert result.method == "pdfplumber"
    assert result.confidence == 1.0
    assert "Thyroid Stimulating Hormone (TSH)" in result.text
    assert "8.6" in result.text
    assert "Anti-TPO" in result.text
    assert "145" in result.text


def test_image_ocr_returns_text_and_mean_word_confidence(monkeypatch):
    captured: dict[str, object] = {}

    def fake_image_to_data(image, lang=None, output_type=None):
        captured["lang"] = lang
        captured["output_type"] = output_type
        return {
            "text": ["", "HbA1c", "7.8", "HIGH", "", "Next", "line"],
            "conf": ["-1", "92", "88", "80", "-1", "60", "40"],
            "page_num": [1] * 7,
            "block_num": [1] * 7,
            "par_num": [1] * 7,
            "line_num": [1, 1, 1, 1, 1, 2, 2],
        }

    monkeypatch.setattr(ocr_module.pytesseract, "image_to_data", fake_image_to_data)
    result = OCRService(_settings()).extract(_png_bytes(), "image/png", "report.png")
    assert result.method == "tesseract_image"
    assert result.pages == 1
    assert captured["lang"] == "eng+tam"
    assert result.text == "HbA1c 7.8 HIGH\nNext line"
    # Mean of 92, 88, 80, 60, 40 = 72 -> 0.72
    assert result.confidence == pytest.approx(0.72)


def test_scanned_pdf_falls_back_to_pdf2image_and_tesseract(monkeypatch):
    pages = [
        {
            "text": ["TSH", "8.6"],
            "conf": ["90", "80"],
            "page_num": [1, 1],
            "block_num": [1, 1],
            "par_num": [1, 1],
            "line_num": [1, 1],
        },
        {
            "text": ["HIGH"],
            "conf": ["70"],
            "page_num": [1],
            "block_num": [1],
            "par_num": [1],
            "line_num": [1],
        },
    ]
    calls: list[dict[str, object]] = []

    monkeypatch.setattr(
        ocr_module,
        "convert_from_bytes",
        lambda data, dpi=200: [Image.new("RGB", (200, 50), "white") for _ in pages],
    )

    def fake_image_to_data(image, lang=None, output_type=None):
        calls.append({"lang": lang, "output_type": output_type})
        return pages[len(calls) - 1]

    monkeypatch.setattr(ocr_module.pytesseract, "image_to_data", fake_image_to_data)
    # A PDF with no text layer forces the OCR path.
    result = OCRService(_settings()).extract(make_text_pdf([]), "application/pdf", "scan.pdf")
    assert result.method == "tesseract_pdf"
    assert result.pages == 2
    assert result.text == "TSH 8.6\nHIGH"
    # Page 1: 0.85 (2 words), page 2: 0.70 (1 word) -> 2.40 / 3 = 0.80
    assert result.confidence == pytest.approx(0.80)
    assert all(call["lang"] == "eng+tam" for call in calls)


def test_missing_tesseract_raises_ocr_error(monkeypatch):
    def missing(*args, **kwargs):
        raise pytesseract.TesseractNotFoundError()

    monkeypatch.setattr(ocr_module.pytesseract, "image_to_data", missing)
    with pytest.raises(OCRError, match="Tesseract"):
        OCRService(_settings()).extract(_png_bytes(), "image/png", "report.png")


def test_unsupported_type_raises_unsupported_file_error():
    with pytest.raises(UnsupportedFileError):
        OCRService(_settings()).extract(b"plain text", "text/plain", "notes.txt")
