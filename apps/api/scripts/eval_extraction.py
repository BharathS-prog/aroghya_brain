"""Evaluate extraction quality on the synthetic evaluation set.

Run from ``apps/api``::

    python scripts/eval_extraction.py
    python scripts/eval_extraction.py --output /tmp/eval.json

The script is honest about the environment: printed PDFs are read through the
real pdfplumber text-layer path, while scanned/photo/handwritten cases need
Tesseract and poppler. Missing OCR binaries are reported as skipped cases
instead of guessed passes. LLM providers are disabled (``allow_external_llm``
is false and Ollama is blank), so extraction uses the deterministic rule
fallback.

Metrics per doc type and per document kind:
  * precision / recall / F1 over lab and medicine fields
  * field accuracy = TP / (TP + FP + FN)
  * exact case rate = cases where every expected field matched with no extras
  * needs_confirmation rate over evaluated cases
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import re
import shutil
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.agents.document_vision import DocumentVisionAgent  # noqa: E402
from app.agents.lab_expert import get_range_table  # noqa: E402
from app.config import Settings  # noqa: E402
from app.llm.router import LLMRouter  # noqa: E402
from app.services.ocr import OCRService  # noqa: E402

DEFAULT_MANIFEST = PROJECT_ROOT / "data" / "eval" / "manifest.json"
CASES_DIR = PROJECT_ROOT / "data" / "eval" / "cases"
PRINTED_KINDS = {"printed_pdf", "printed_prescription"}
TEXT_ONLY_KINDS = {"tamil_english_mixed"}
OCR_KINDS = {"scanned_pdf", "phone_photo", "handwritten_prescription"}


@dataclass
class Metrics:
    tp: int = 0
    fp: int = 0
    fn: int = 0
    cases: int = 0
    exact_cases: int = 0
    needs_confirmation: int = 0
    failures: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        precision = self.tp / (self.tp + self.fp) if (self.tp + self.fp) else 0.0
        recall = self.tp / (self.tp + self.fn) if (self.tp + self.fn) else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
        denominator = self.tp + self.fp + self.fn
        return {
            "cases": self.cases,
            "tp": self.tp,
            "fp": self.fp,
            "fn": self.fn,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "field_accuracy": round(self.tp / denominator, 4) if denominator else 0.0,
            "exact_case_rate": round(self.exact_cases / self.cases, 4) if self.cases else 0.0,
            "needs_confirmation_rate": (
                round(self.needs_confirmation / self.cases, 4) if self.cases else 0.0
            ),
        }


def _normalize(value: Any) -> str:
    text = str(value or "").lower()
    text = re.sub(r"\([^)]*\)", " ", text)
    text = re.sub(r"[^a-z0-9.%+]+", " ", text)
    return " ".join(text.split())


def _canonical_lab(name: Any, table: Any) -> str:
    test = table.match(str(name or ""))
    if test is not None:
        return test.key
    return _normalize(name)


def _number(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _make_text_pdf(lines: list[str], *, font_size: int = 8, leading: int = 11) -> bytes:
    """Create a one-page PDF with a real text layer (latin-1 only)."""

    def escape(text: str) -> str:
        return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    content_lines = ["BT", f"/F1 {font_size} Tf", "40 810 Td", f"{leading} TL"]
    for line in lines:
        safe = escape(line.encode("latin-1", errors="replace").decode("latin-1"))
        content_lines.append(f"({safe}) Tj T*")
    content_lines.append("ET")
    stream = "\n".join(content_lines).encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>"
        ),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length "
        + str(len(stream)).encode("ascii")
        + b" >>\nstream\n"
        + stream
        + b"\nendstream",
    ]
    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(output))
        output += f"{index} 0 obj\n".encode("ascii") + obj + b"\nendobj\n"
    xref_offset = len(output)
    output += f"xref\n0 {len(objects) + 1}\n".encode("ascii")
    output += b"0000000000 65535 f \n"
    for offset in offsets[1:]:
        output += f"{offset:010d} 00000 n \n".encode("ascii")
    output += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n"
    ).encode("ascii")
    return bytes(output)


def _render_text_image(lines: list[str], *, handwritten: bool = False) -> bytes:
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (1000, 1300), "white")
    draw = ImageDraw.Draw(image)
    y = 40
    for line in lines:
        if handwritten:
            draw.text((45, y), line.replace("0", "O"), fill="black")
            y += 34
        else:
            draw.text((40, y), line, fill="black")
            y += 28
    buffer = io.BytesIO()
    if handwritten:
        image.save(buffer, format="JPEG", quality=80)
    else:
        image.save(buffer, format="JPEG", quality=85)
    return buffer.getvalue()


def _image_to_image_pdf(image_bytes: bytes) -> bytes:
    from PIL import Image

    with Image.open(io.BytesIO(image_bytes)) as image:
        buffer = io.BytesIO()
        image.convert("RGB").save(buffer, format="PDF")
        return buffer.getvalue()


async def _extract_text(
    case: dict[str, Any],
    text: str,
    *,
    ocr_text: str,
    confidence: float,
    method: str,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    settings = Settings(
        _env_file=None,
        app_env="eval",
        log_level="ERROR",
        allow_external_llm=False,
        ollama_base_url="",
        ocr_languages="eng+tam",
    )
    agent = DocumentVisionAgent(router=LLMRouter(settings), settings=settings)
    result = await agent.extract(
        ocr_text=ocr_text,
        overall_ocr_confidence=confidence,
        doc_type=str(case.get("doc_type") or "other"),
        language="ta" if "[Tamil]" in text else "en",
        title=case["id"],
    )
    if result.output is None:
        return None, {
            "id": case["id"],
            "kind": case["kind"],
            "method": method,
            "reason": "degraded: " + "; ".join(result.errors[:2]),
        }
    return {
        "output": result.output,
        "method": method,
        "confidence": confidence,
        "status": result.output.status,
    }, None


async def evaluate_case(
    case: dict[str, Any],
    *,
    tesseract: bool,
    poppler: bool,
    table: Any,
    settings: Settings,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Return (evaluation, None) or (None, skipped_record)."""
    case_path = CASES_DIR / case["file"]
    text = case_path.read_text(encoding="utf-8")
    kind = case["kind"]
    doc_type = case["doc_type"]

    if kind in PRINTED_KINDS:
        lines = [line for line in text.splitlines()]
        pdf = _make_text_pdf(lines)
        ocr = OCRService(settings).extract(pdf, "application/pdf", f"{case['id']}.pdf")
        extracted, skipped = await _extract_text(
            case,
            text,
            ocr_text=ocr.text,
            confidence=ocr.confidence,
            method=f"pdfplumber:{ocr.method}",
        )
    elif kind in TEXT_ONLY_KINDS:
        # The local PDF helper cannot encode Tamil glyphs and Tesseract is not
        # available here, so mixed reports are evaluated at the extraction
        # stage on the stored synthetic text.
        extracted, skipped = await _extract_text(
            case,
            text,
            ocr_text=text,
            confidence=1.0,
            method="text_stage_only_no_tamil_ocr",
        )
    elif kind in OCR_KINDS:
        if not tesseract:
            return None, {
                "id": case["id"],
                "kind": kind,
                "doc_type": doc_type,
                "reason": "tesseract binary is not installed in this environment",
            }
        if kind == "scanned_pdf" and not poppler:
            return None, {
                "id": case["id"],
                "kind": kind,
                "doc_type": doc_type,
                "reason": "poppler (pdftoppm) is not installed in this environment",
            }
        image = _render_text_image(
            text.splitlines(), handwritten=kind == "handwritten_prescription"
        )
        if kind == "scanned_pdf":
            pdf = _image_to_image_pdf(image)
            ocr = OCRService(settings).extract(pdf, "application/pdf", f"{case['id']}.pdf")
            extracted, skipped = await _extract_text(
                case,
                text,
                ocr_text=ocr.text,
                confidence=ocr.confidence,
                method="tesseract_pdf",
            )
        else:
            ocr = OCRService(settings).extract(image, "image/jpeg", f"{case['id']}.jpg")
            extracted, skipped = await _extract_text(
                case,
                text,
                ocr_text=ocr.text,
                confidence=ocr.confidence,
                method="tesseract_image",
            )
    else:
        return None, {
            "id": case["id"],
            "kind": kind,
            "doc_type": doc_type,
            "reason": f"unknown case kind {kind!r}",
        }

    if skipped is not None:
        return None, skipped
    assert extracted is not None
    output = extracted["output"]

    expected_labs = case.get("expected_labs") or []
    expected_meds = case.get("expected_medicines") or []
    got_labs: list[tuple[str, float]] = []
    for lab in output.lab_values:
        value = _number(lab.value_numeric)
        if value is None:
            value = _number(lab.value_text)
        if value is None:
            continue
        got_labs.append((_canonical_lab(lab.test_name, table), value))
    got_meds: list[tuple[str, str]] = [
        (_normalize(medicine.name), _normalize(medicine.dosage)) for medicine in output.medicines
    ]

    expected_lab_fields = [
        (_canonical_lab(item.get("test_name"), table), _number(item.get("value_numeric")))
        for item in expected_labs
    ]
    expected_med_fields = [
        (_normalize(item.get("name")), _normalize(item.get("dosage"))) for item in expected_meds
    ]

    expected_fields: list[tuple[str, Any]] = [("lab", item) for item in expected_lab_fields] + [
        ("med", item) for item in expected_med_fields
    ]
    got_fields: list[tuple[str, Any]] = [("lab", item) for item in got_labs] + [
        ("med", item) for item in got_meds
    ]

    def matches(expected: tuple[str, Any], got: tuple[str, Any]) -> bool:
        if expected[0] != got[0]:
            return False
        if expected[0] == "lab":
            exp_key, exp_value = expected[1]
            got_key, got_value = got[1]
            if exp_key != got_key:
                return False
            if exp_value is None or got_value is None:
                return False
            return abs(exp_value - got_value) <= 1e-6 + 0.01 * abs(exp_value)
        exp_name, exp_dosage = expected[1]
        got_name, got_dosage = got[1]
        if exp_name != got_name:
            return False
        return not exp_dosage or exp_dosage == got_dosage

    unmatched_got = list(got_fields)
    tp = 0
    missing: list[dict[str, Any]] = []
    for expected in expected_fields:
        found_index = next(
            (idx for idx, got in enumerate(unmatched_got) if matches(expected, got)), None
        )
        if found_index is None:
            missing.append({"type": expected[0], "value": expected[1]})
        else:
            tp += 1
            unmatched_got.pop(found_index)
    fp = len(unmatched_got)
    fn = len(missing)
    extras = [{"type": item[0], "value": item[1]} for item in unmatched_got]
    # Cases with no expected fields (not present in this set) still count as exact.
    exact = not missing and not extras
    return {
        "id": case["id"],
        "doc_type": doc_type,
        "kind": kind,
        "method": extracted["method"],
        "status": extracted["status"],
        "needs_confirmation": extracted["status"] == "needs_confirmation",
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "exact": exact,
        "missing": missing,
        "extras": extras,
    }, None


def _add(metrics: Metrics, evaluation: dict[str, Any]) -> None:
    metrics.cases += 1
    metrics.tp += evaluation["tp"]
    metrics.fp += evaluation["fp"]
    metrics.fn += evaluation["fn"]
    if evaluation["exact"]:
        metrics.exact_cases += 1
    if evaluation["needs_confirmation"]:
        metrics.needs_confirmation += 1
    if evaluation["missing"] or evaluation["extras"]:
        metrics.failures.append(
            {
                "id": evaluation["id"],
                "kind": evaluation["kind"],
                "missing": evaluation["missing"],
                "extras": evaluation["extras"],
            }
        )


async def run_evaluation(manifest_path: Path = DEFAULT_MANIFEST) -> dict[str, Any]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    cases: list[dict[str, Any]] = list(manifest.get("cases") or [])
    tesseract = shutil.which("tesseract") is not None
    poppler = shutil.which("pdftoppm") is not None
    settings = Settings(
        _env_file=None,
        app_env="eval",
        log_level="ERROR",
        allow_external_llm=False,
        ollama_base_url="",
    )
    table = get_range_table()
    overall = Metrics()
    by_doc_type: dict[str, Metrics] = defaultdict(Metrics)
    by_kind: dict[str, Metrics] = defaultdict(Metrics)
    skipped: list[dict[str, Any]] = []
    evaluated: list[dict[str, Any]] = []

    for case in cases:
        evaluation, skip = await evaluate_case(
            case,
            tesseract=tesseract,
            poppler=poppler,
            table=table,
            settings=settings,
        )
        if evaluation is None:
            if skip is not None:
                skipped.append(skip)
            continue
        evaluated.append(evaluation)
        _add(overall, evaluation)
        _add(by_doc_type[evaluation["doc_type"]], evaluation)
        _add(by_kind[evaluation["kind"]], evaluation)

    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "manifest": str(manifest_path.relative_to(PROJECT_ROOT)),
        "set_version": manifest.get("version", 1),
        "total_cases": len(cases),
        "evaluated_cases": len(evaluated),
        "skipped_cases": len(skipped),
        "environment": {
            "tesseract_available": tesseract,
            "poppler_available": poppler,
            "llm_mode": "disabled_rule_fallback",
            "external_llm_allowed": False,
        },
        "metric_definitions": {
            "precision": "TP / (TP + FP)",
            "recall": "TP / (TP + FN)",
            "f1": "harmonic mean of precision and recall",
            "field_accuracy": "TP / (TP + FP + FN)",
            "exact_case_rate": "cases with all expected fields matched and no extra fields",
            "needs_confirmation_rate": "evaluated cases with status needs_confirmation",
        },
        "overall": overall.as_dict(),
        "by_doc_type": {key: value.as_dict() for key, value in sorted(by_doc_type.items())},
        "by_kind": {key: value.as_dict() for key, value in sorted(by_kind.items())},
        "failures": overall.failures,
        "skipped": skipped,
        "cases": evaluated,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate extraction on the synthetic eval set.")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)
    report = asyncio.run(run_evaluation(args.manifest))
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output is not None:
        args.output.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
