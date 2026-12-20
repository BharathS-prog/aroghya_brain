"""OCR service: pdfplumber for digital PDFs, Tesseract for scans and images.

The mean word-confidence score is the average Tesseract confidence (0-100)
of all detected words, divided by 100 so it is in the 0.0-1.0 range. A digital
PDF text layer is deterministic and gets confidence 1.0.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import PurePath
from typing import Any

import pdfplumber
import pytesseract
from pdf2image import convert_from_bytes
from PIL import Image, UnidentifiedImageError
from pytesseract import Output

from ..config import Settings
from ..errors import OCRError, UnsupportedFileError

IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
IMAGE_CONTENT_TYPES = {
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}


@dataclass(frozen=True)
class OCRResult:
    text: str
    confidence: float
    method: str
    pages: int


def _clean_text(text: str) -> str:
    lines = [line.strip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return "\n".join(line for line in lines if line)


def _int_at(payload: dict[str, list[Any]], key: str, index: int, default: int) -> int:
    values = payload.get(key)
    if not isinstance(values, list) or index >= len(values):
        return default
    try:
        return int(values[index])
    except (TypeError, ValueError):
        return default


def _detect_kind(filename: str | None, content_type: str | None) -> str:
    suffix = PurePath(filename or "").suffix.lower().lstrip(".")
    media_type = (content_type or "").split(";")[0].strip().lower()
    if suffix == "pdf" or (not suffix and media_type == "application/pdf"):
        return "pdf"
    if suffix in IMAGE_EXTENSIONS or (not suffix and media_type in IMAGE_CONTENT_TYPES):
        return "image"
    if media_type == "application/pdf":
        return "pdf"
    if media_type in IMAGE_CONTENT_TYPES:
        return "image"
    raise UnsupportedFileError(
        "Unsupported document type. Supported types: pdf, jpg, jpeg, png, webp."
    )


class OCRService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def extract(self, data: bytes, content_type: str, filename: str) -> OCRResult:
        if not data:
            raise OCRError("The uploaded file is empty.")
        kind = _detect_kind(filename, content_type)
        if kind == "pdf":
            return self._extract_pdf(data)
        return self._extract_image(data)

    # -- PDF ---------------------------------------------------------------
    def _extract_pdf(self, data: bytes) -> OCRResult:
        text = ""
        pages = 0
        try:
            with pdfplumber.open(io.BytesIO(data)) as pdf:
                pages = len(pdf.pages)
                page_texts: list[str] = []
                for page in pdf.pages:
                    try:
                        page_texts.append(page.extract_text() or "")
                    except Exception:  # noqa: BLE001 - one bad page should not stop the rest
                        page_texts.append("")
                text = _clean_text("\n".join(page_texts))
        except Exception:  # noqa: BLE001 - corrupt text layer may still OCR
            text = ""
            pages = 0

        if len(text) >= self._settings.ocr_min_text_chars:
            return OCRResult(text=text, confidence=1.0, method="pdfplumber", pages=pages)

        try:
            images = convert_from_bytes(data, dpi=self._settings.ocr_dpi)
        except Exception as exc:  # noqa: BLE001 - pdf2image raises several error types
            raise OCRError("Could not read the PDF file.") from exc
        if not images:
            raise OCRError("The PDF has no pages to read.")

        texts: list[str] = []
        weighted_confidence = 0.0
        total_words = 0
        for image in images:
            page_text, confidence, word_count = self._ocr_image(image)
            if page_text:
                texts.append(page_text)
            weighted_confidence += confidence * word_count
            total_words += word_count

        combined = _clean_text("\n".join(texts))
        confidence = weighted_confidence / total_words if total_words else 0.0
        return OCRResult(
            text=combined,
            confidence=max(0.0, min(1.0, confidence)),
            method="tesseract_pdf",
            pages=len(images),
        )

    # -- Images ------------------------------------------------------------
    def _extract_image(self, data: bytes) -> OCRResult:
        try:
            with Image.open(io.BytesIO(data)) as opened:
                image = opened.convert("RGB")
        except (UnidentifiedImageError, OSError) as exc:
            raise OCRError("The image file could not be read.") from exc

        text, confidence, _word_count = self._ocr_image(image)
        return OCRResult(
            text=text,
            confidence=max(0.0, min(1.0, confidence)),
            method="tesseract_image",
            pages=1,
        )

    def _ocr_image(self, image: Image.Image) -> tuple[str, float, int]:
        try:
            payload = pytesseract.image_to_data(
                image,
                lang=self._settings.ocr_languages,
                output_type=Output.DICT,
            )
        except pytesseract.TesseractNotFoundError as exc:
            raise OCRError("Tesseract is not installed on the API host.") from exc
        except Exception as exc:  # noqa: BLE001 - Tesseract errors vary by platform
            raise OCRError(f"Tesseract OCR failed: {exc}") from exc

        words = payload.get("text") if isinstance(payload, dict) else None
        confidences = payload.get("conf") if isinstance(payload, dict) else None
        if not isinstance(words, list):
            words = []
        if not isinstance(confidences, list):
            confidences = []

        lines: dict[tuple[int, int, int, int], list[str]] = {}
        scores: list[float] = []
        for index, raw_word in enumerate(words):
            word = str(raw_word or "").strip()
            if not word:
                continue
            raw_confidence = confidences[index] if index < len(confidences) else -1
            try:
                confidence_value = float(raw_confidence)
            except (TypeError, ValueError):
                confidence_value = -1.0
            if confidence_value >= 0:
                scores.append(confidence_value)
            line_key = (
                _int_at(payload, "page_num", index, 1),
                _int_at(payload, "block_num", index, 0),
                _int_at(payload, "par_num", index, 0),
                _int_at(payload, "line_num", index, 0),
            )
            lines.setdefault(line_key, []).append(word)

        text = "\n".join(" ".join(line_words) for line_words in lines.values())
        mean_confidence = (sum(scores) / len(scores)) / 100.0 if scores else 0.0
        return text, mean_confidence, len(scores)
