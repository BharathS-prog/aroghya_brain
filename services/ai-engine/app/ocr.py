"""OCR and text extraction for uploaded health documents (Phase 2).

All tools are free and local:

* plain text / markdown / CSV -> UTF-8 decode;
* PDF -> text layer first (pypdf), then Tesseract OCR of rendered pages
  (pypdfium2) when the text layer is empty or very short;
* images (PNG, JPEG, TIFF, BMP, WEBP) -> Tesseract OCR, English and Tamil
  when both language packs are installed.

Optional libraries are imported lazily so the plain-text path works even when
an OCR component is missing on the host.
"""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass, field
from pathlib import PurePath

from .config import Settings
from .text_utils import clean_text

logger = logging.getLogger(__name__)

TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".text"}
PDF_EXTENSIONS = {".pdf"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}

CONTENT_TYPE_EXTENSIONS = {
    "text/plain": ".txt",
    "text/markdown": ".md",
    "text/csv": ".csv",
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/tiff": ".tiff",
    "image/bmp": ".bmp",
    "image/webp": ".webp",
}

# PDFs with fewer characters than this in the text layer are sent to OCR.
MIN_PDF_TEXT_CHARS = 40

# Tesseract page segmentation mode 6: a single uniform block of text. It works
# well for reports and prescriptions with aligned columns.
OCR_TESSERACT_CONFIG = "--psm 6"


class OcrError(Exception):
    """Base error for document extraction failures."""


class UnsupportedFileTypeError(OcrError):
    """The file extension or content type is not supported."""


class EmptyDocumentError(OcrError):
    """No usable text could be read from the file."""


class OcrComponentUnavailableError(OcrError):
    """Tesseract or a Python OCR/PDF library is missing on the host."""


@dataclass
class OcrResult:
    text: str
    method: str  # plain_text | pdf_text_layer | pdf_ocr | image_ocr
    pages: int
    languages: str | None = None
    warnings: list[str] = field(default_factory=list)


def _resolve_extension(filename: str | None, content_type: str | None) -> str:
    ext = PurePath(filename or "").suffix.lower()
    if ext:
        return ext
    if content_type:
        base = content_type.split(";")[0].strip().lower()
        if base in CONTENT_TYPE_EXTENSIONS:
            return CONTENT_TYPE_EXTENSIONS[base]
    return ""


def _decode_text(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _tesseract_languages(settings: Settings) -> str:
    """Pick the requested OCR languages that Tesseract actually has."""
    try:
        import pytesseract
    except ImportError as exc:  # pragma: no cover - depends on host
        raise OcrComponentUnavailableError(
            "pytesseract is not installed on the AI engine host"
        ) from exc

    requested = [part.strip() for part in settings.ocr_languages.split("+") if part.strip()]
    if not requested:
        requested = ["eng"]
    try:
        available = set(pytesseract.get_languages(config=""))
    except Exception as exc:  # noqa: BLE001 - pytesseract raises several error types
        raise OcrComponentUnavailableError(
            f"Tesseract is not installed or cannot run: {exc}"
        ) from exc

    chosen = [lang for lang in requested if lang in available]
    if not chosen:
        if "eng" in available:
            chosen = ["eng"]
        else:
            raise OcrComponentUnavailableError(
                "Tesseract has none of the requested language packs "
                f"({', '.join(requested)}) and no English pack"
            )
    return "+".join(chosen)


def _ocr_image_bytes(image_bytes: bytes, settings: Settings, languages: str) -> str:
    try:
        import pytesseract
        from PIL import Image, UnidentifiedImageError
    except ImportError as exc:  # pragma: no cover - depends on host
        raise OcrComponentUnavailableError(
            "Pillow or pytesseract is not installed on the AI engine host"
        ) from exc

    try:
        with Image.open(io.BytesIO(image_bytes)) as image:
            prepared = image.convert("L")
            return pytesseract.image_to_string(
                prepared, lang=languages, config=OCR_TESSERACT_CONFIG
            )
    except UnidentifiedImageError as exc:
        raise EmptyDocumentError("The image file could not be read") from exc
    except OcrComponentUnavailableError:
        raise
    except Exception as exc:  # noqa: BLE001 - tesseract error types vary
        raise OcrComponentUnavailableError(f"Tesseract OCR failed: {exc}") from exc


def _extract_pdf(data: bytes, settings: Settings, warnings: list[str]) -> OcrResult:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - depends on host
        raise OcrComponentUnavailableError("pypdf is not installed on the AI engine host") from exc

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as exc:  # noqa: BLE001
                raise EmptyDocumentError("The PDF is password protected") from exc
        pages = len(reader.pages)
        page_texts: list[str] = []
        for page in reader.pages:
            try:
                page_texts.append(page.extract_text() or "")
            except Exception:  # noqa: BLE001 - a single bad page should not stop the rest
                page_texts.append("")
    except OcrError:
        raise
    except Exception as exc:  # noqa: BLE001 - pypdf raises several error types
        raise EmptyDocumentError(f"The PDF could not be read: {exc}") from exc

    layer_text = clean_text("\n\n".join(page_texts))
    if len(layer_text) >= MIN_PDF_TEXT_CHARS:
        return OcrResult(text=layer_text, method="pdf_text_layer", pages=pages)

    warnings.append("pdf_text_layer_empty_used_ocr")
    languages = _tesseract_languages(settings)
    try:
        import pypdfium2 as pdfium
    except ImportError as exc:  # pragma: no cover - depends on host
        raise OcrComponentUnavailableError(
            "pypdfium2 is not installed; cannot render PDF pages for OCR"
        ) from exc

    try:
        document = pdfium.PdfDocument(data)
        try:
            ocr_pages: list[str] = []
            for index in range(len(document)):
                page = document[index]
                bitmap = page.render(scale=200 / 72)
                image = bitmap.to_pil()
                buffer = io.BytesIO()
                image.save(buffer, format="PNG")
                ocr_pages.append(_ocr_image_bytes(buffer.getvalue(), settings, languages))
            page_count = len(document)
        finally:
            document.close()
    except OcrError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise EmptyDocumentError(f"The PDF pages could not be rendered: {exc}") from exc

    text = clean_text("\n\n".join(ocr_pages))
    if not text:
        raise EmptyDocumentError("No text could be read from the PDF")
    return OcrResult(text=text, method="pdf_ocr", pages=page_count, languages=languages)


def _extract_image(data: bytes, settings: Settings) -> OcrResult:
    languages = _tesseract_languages(settings)
    text = clean_text(_ocr_image_bytes(data, settings, languages))
    if not text:
        raise EmptyDocumentError("No text could be read from the image")
    return OcrResult(text=text, method="image_ocr", pages=1, languages=languages)


def extract_text(
    data: bytes,
    filename: str | None,
    content_type: str | None,
    settings: Settings,
) -> OcrResult:
    """Extract plain text from a text, PDF or image file."""
    if not data:
        raise EmptyDocumentError("The uploaded file is empty")

    extension = _resolve_extension(filename, content_type)
    warnings: list[str] = []

    if extension in TEXT_EXTENSIONS:
        text = clean_text(_decode_text(data))
        if not text:
            raise EmptyDocumentError("The text file is empty")
        return OcrResult(text=text, method="plain_text", pages=1)

    if extension in PDF_EXTENSIONS:
        return _extract_pdf(data, settings, warnings)

    if extension in IMAGE_EXTENSIONS:
        return _extract_image(data, settings)

    supported = ", ".join(sorted(TEXT_EXTENSIONS | PDF_EXTENSIONS | IMAGE_EXTENSIONS))
    raise UnsupportedFileTypeError(
        f"Unsupported file type '{extension or 'unknown'}'. Supported: {supported}"
    )
