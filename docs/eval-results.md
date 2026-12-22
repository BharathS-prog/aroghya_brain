# Extraction Evaluation Results

Date: 2026-12-22  
Evaluation set: `apps/api/data/eval/manifest.json` (30 synthetic anonymized reports, v1)  
Script: `apps/api/scripts/eval_extraction.py`  
Command (from `apps/api`): `python scripts/eval_extraction.py`

These are real numbers from this workspace, not target values. The set has
30 reports; **15 were evaluated and 15 were skipped** because this VM has no
Tesseract or poppler binaries (see Limitations). Nothing in the test suite was
changed to force a pass.

## Setup

- Synthetic cases: 30 `.txt` report sources (no real people, placeholders like
  `Patient P01`) in `apps/api/data/eval/cases/`.
- Mix: 6 printed lab PDFs, 4 printed prescriptions, 5 Tamil/English mixed
  reports, 5 scanned PDFs, 5 phone-photo reports and 5 handwritten
  prescriptions.
- Extraction path: real `pdfplumber` text-layer OCR for printed PDFs, then
  `DocumentVisionAgent` with the deterministic rule fallback. LLM providers
  were disabled (`ALLOW_EXTERNAL_LLM=false`, Ollama blank); no external calls
  were made.
- Tamil/English mixed reports were evaluated at the extraction stage on their
  synthetic text (not OCR), because the local minimal PDF writer cannot embed
  Tamil glyphs and Tesseract Tamil OCR is not installed here.
- Metrics:
  - precision = TP / (TP + FP)
  - recall = TP / (TP + FN)
  - F1 = harmonic mean of precision and recall
  - field accuracy = TP / (TP + FP + FN)
  - exact case rate = cases with all expected fields matched and no extra
    extracted fields
  - needs_confirmation rate = evaluated cases with status `needs_confirmation`

## Overall (15 evaluated / 30 total)

| Metric | Value |
|--------|-------|
| Evaluated cases | 15 |
| Skipped cases | 15 |
| True positives (fields) | 17 |
| False positives | 10 |
| False negatives | 10 |
| Precision | 0.6296 |
| Recall | 0.6296 |
| F1 | 0.6296 |
| Field accuracy | 0.4595 |
| Exact case rate | 0.6000 |
| Needs-confirmation rate | 0.0000 |

## By document type (evaluated cases only)

| Doc type | Cases | TP | FP | FN | Precision | Recall | F1 | Field accuracy | Exact case rate | Needs confirmation rate |
|----------|-------|----|----|----|-----------|--------|----|----------------|-----------------|-------------------------|
| lab_report | 9 | 17 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.0000 |
| prescription | 6 | 0 | 10 | 10 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |

## By report kind

| Kind | Cases | TP | FP | FN | Precision | Recall | F1 | Field accuracy | Exact case rate | Needs confirmation rate |
|------|-------|----|----|----|-----------|--------|----|----------------|-----------------|-------------------------|
| printed_pdf | 6 | 14 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.0000 |
| printed_prescription | 4 | 0 | 7 | 7 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| tamil_english_mixed | 5 | 3 | 3 | 3 | 0.5000 | 0.5000 | 0.5000 | 0.3333 | 0.6000 | 0.0000 |
| scanned_pdf | 0 | 0 | 0 | 0 | — | — | — | — | — | — |
| phone_photo | 0 | 0 | 0 | 0 | — | — | — | — | — | — |
| handwritten_prescription | 0 | 0 | 0 | 0 | — | — | — | — | — | — |

## What failed

All 6 failures are prescriptions on one-line rows such as
`1. Tab. Metformin 500 mg - Twice daily after food`. The rule parser read the
name and dose correctly, but put the dose and the frequency together in the
`dosage` field (`500 mg twice daily after food`), so the expected
`dosage = 500 mg` field did not match. Examples:

| Case | Missing expected medicine | Extra extracted dosage |
|------|---------------------------|------------------------|
| printed_rx_01 | metformin / 500 mg | metformin / 500 mg twice daily after food |
| printed_rx_02 | amlodipine / 5 mg; paracetamol / 650 mg | dose + frequency in `dosage` |
| printed_rx_03 | thyronorm / 50 mcg; calcium carbonate + vitamin d3 / 500 mg | dose + frequency in `dosage` |
| printed_rx_04 | atorvastatin / 10 mg; ibuprofen / 400 mg | dose + frequency in `dosage` |
| tamil_mix_04 | metformin / 500 mg | dose + frequency in `dosage` |
| tamil_mix_05 | amlodipine / 5 mg; paracetamol / 650 mg | dose + frequency in `dosage` |

This is a real parser limitation for compact single-line prescriptions (the
sample prescription format puts the frequency on a second line). It is left
visible here rather than hidden by changing the evaluation data.

The 3 Tamil/English lab reports extracted correctly (3/3); the 2 mixed
prescriptions show the same single-line dosage issue. Printed lab PDFs were
17/17 fields with exact case matches.

## Skipped cases (15)

Skipped cases are not counted as passes or failures:

| Kind | Cases skipped | Reason |
|------|---------------|--------|
| scanned_pdf | 5 | `tesseract` and `pdftoppm` binaries not installed in this environment |
| phone_photo | 5 | `tesseract` binary not installed in this environment |
| handwritten_prescription | 5 | `tesseract` binary not installed in this environment |

## Limitations and next run

- No Tesseract (`eng`/`tam`) or poppler in this VM, so scanned PDFs, phone
  photos and handwritten prescriptions have no OCR accuracy numbers yet. The
  script renders synthetic images and uses `OCRService` automatically when
  those binaries exist; run it in the API Docker image (which installs them)
  to complete all 30 cases.
- Needs-confirmation rate is 0% for the 15 evaluated cases because they use a
  digital text layer (confidence 1.0) or text-stage evaluation. OCR confidence
  thresholds are not exercised until the OCR cases run.
- No LLM provider was called; these numbers measure OCR text layer plus rule
  parsing, not LLM extraction.
- Handwritten prescriptions are expected to score low with real OCR; the set
  includes them so the gap is measured rather than assumed.
