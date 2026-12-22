# Arogya Brain — Progress

Last updated: 2026-12-22

## Important note on the specification source

The original `knowledge.md` Sections 4–13 never reached this workspace. Only
Sections 1–3.1 were available (vision, free stack, and `ArogyaGraphState`).
The user approved building from that partial text plus standard best practice.

**The Section 4 table design and the Section 11 phase plan below are therefore
design decisions made here, not the original document's content.** If the full
`knowledge.md` is provided later, compare it with this file and reconcile any
differences.

---

## Architecture (from Sections 1–3.1)

- Multi-agent family health guardian with one Health Digital Twin per member.
- Python 3.11 + FastAPI + LangGraph supervisor with typed shared state.
- Zero-cost LLM fallback chain: Gemini free tier → Groq free tier → Ollama.
- Local embeddings (sentence-transformers `all-MiniLM-L6-v2`, 384-dim) in
  Supabase Postgres with `pgvector`; Tesseract OCR for reports.
- Strict safety: never diagnose, prescribe, or change doses. Every output has a
  confidence score (0–100), a disclaimer, and `doctor_review_required = true`.
- Node.js + TypeScript notifier for Telegram and Gmail SMTP alerts.

---

## Phase 1 — Foundation (COMPLETE)

- [x] Root Git repository inside `arogya-brain/`.
- [x] Monorepo folders: `services/ai-engine`, `services/notifier`, `apps/web`,
      `supabase/`, `samples/`.
- [x] `services/ai-engine`: FastAPI app, Pydantic `ArogyaGraphState`, LangGraph
      supervisor skeleton, LLM fallback chain, `requirements.txt`, `Dockerfile`.
- [x] `services/notifier`: Express + TypeScript service with `/health`,
      `/api/v1/channels`, `/api/v1/notify` (Telegram and Gmail SMTP).
- [x] `apps/web`: React 18 + Vite + TypeScript + Tailwind dashboard shell
      showing the demo family and live service health.
- [x] `supabase/migrations/001_init.sql`: 11 tables, `pgvector`, helper
      functions, updated_at triggers, strict RLS, grants, `match_memory` RPC.
- [x] `supabase/seed.sql`: synthetic Tamil Nadu family (Appa, Amma, Paatti,
      Arjun) with documents, results, vitals, medicines, reminders,
      notifications, chat, one agent run and memory rows.
- [x] `samples/`: 3 synthetic reports.
- [x] Root `docker-compose.yml`, `.env.example`, `.gitignore`.
- [x] `PROGRESS.md`.

---

## Phase 2 — API Core (COMPLETE, per supplied Phase 2 spec)

Status: the user supplied a detailed Phase 2 "API Core" specification for
`apps/api`. Rechecking the repository showed that only the earlier AI engine
core existed; `apps/api` did not exist. The API Core is now built, migrated and
tested. The earlier AI engine core is kept below and still passes its own
115-check harness.

### Completed tasks

- [x] `apps/api/pyproject.toml`: FastAPI, uvicorn, Pydantic v2,
      pydantic-settings, PyJWT, pytesseract, pdfplumber, pdf2image,
      Pillow, python-multipart, slowapi, httpx, plus ruff, black and pytest for
      development. Ruff and black settings are in the same file. The supabase
      SDK was removed because the API calls Supabase over plain `httpx`.
- [x] `apps/api/Dockerfile`: Python 3.12 image with Tesseract English + Tamil
      packs, poppler-utils, non-root user, port 8001.
- [x] `apps/api/app/config.py`: pydantic-settings reading `.env`; no secret has
      a real default; placeholder values mean "not configured".
- [x] `apps/api/app/errors.py`: `AppError` and subclasses (`ValidationAppError`,
      `OCRError`, `StorageError`, `AuthError`, plus
      `ForbiddenError`, `NotFoundError`, `DuplicateDocumentError`,
      `FileTooLargeError`, `UnsupportedFileError`, `DatabaseError`,
      `SupabaseNotConfiguredError`) and global handlers for FastAPI validation,
      HTTP errors, slowapi rate limits and unexpected errors.
- [x] `apps/api/app/logging.py`: JSON log formatter and `RequestIDMiddleware`
      (`X-Request-ID` echo or generated id, request completion log with method,
      path, status and duration).
- [x] `apps/api/app/deps.py`: Supabase JWT verification (HS256 with
      `SUPABASE_JWT_SECRET`, or RS256/ES256 through the project JWKS endpoint),
      current-user dependency, user-token Supabase gateway dependency, family
      role lookup and write/owner guards.
- [x] `apps/api/app/supabase.py`: async PostgREST and Storage client that sends
      the signed-in user's JWT on every call so RLS applies. No service role key
      is used by request handlers. It accepts an optional `httpx` transport so
      tests can exercise the real client over `httpx.MockTransport`.
- [x] `apps/api/app/routers/families.py`: list, create, read, update and delete
      families. Update and delete are owner-only.
- [x] `apps/api/app/routers/members.py`: member list, create, read, update and
      delete. Viewers get read-only access (403 on writes).
- [x] `apps/api/app/routers/documents.py`: `POST /api/v1/documents/upload` with
      multipart form data, 10 MB size limit, PDF/JPG/JPEG/PNG/WEBP type check,
      SHA-256 duplicate check per member, Storage upload to
      `documents/{family_id}/{member_id}/{uuid}.{ext}`, document row with status
      `processing`, and background OCR. Also `GET /api/v1/documents/{id}/signed-url`.
- [x] `apps/api/app/services/storage.py`: upload to the private `documents`
      bucket, signed URL creation and best-effort cleanup on failed inserts.
- [x] `apps/api/app/services/ocr.py`: pdfplumber for digital PDFs, pdf2image +
      Tesseract (`eng+tam`) for scans and images, mean word-confidence score
      (0.0–1.0). Digital PDF text layers get confidence 1.0.
- [x] `apps/api/app/services/documents.py`: upload type validation and the
      background OCR task. It saves `ocr_text`, `ocr_confidence` and status
      `uploaded` when confidence >= 0.6, otherwise `needs_confirmation`. OCR
      failures also mark the row `needs_confirmation` with confidence 0.0.
- [x] `apps/api/app/rate_limit.py`: slowapi limiter, keyed by verified user id
      (fallback: client IP), `20/hour` on uploads by default. The limit comes
      from `UPLOAD_RATE_LIMIT`.
- [x] `apps/api/app/main.py`: app factory, `/api/health`, CORS, request-id
      middleware, exception handlers and routers under `/api/v1`.
- [x] `supabase/migrations/003_api_core.sql`: adds document `file_hash`,
      `file_name`, `mime_type`, `file_size_bytes`, `ocr_text`, `ocr_confidence`;
      adds status `needs_confirmation`; unique index on
      `(member_id, file_hash)`; creates `family_users` with roles
      `owner` / `editor` / `viewer`, RLS and backfill; updates the RLS helpers
      to include `family_users`; creates the private `documents` Storage bucket
      and family-scoped Storage policies when the Storage schema exists.
- [x] `supabase/seed.sql`: adds the demo user as owner in `family_users` when
      that table exists.
- [x] `.env.example` and `docker-compose.yml`: new API settings, JWT secret,
      bucket, OCR settings and an `api` service on port 8001.
- [x] Tests: `tests/conftest.py` (mocked Supabase gateway and signed JWT
      fixtures), `test_errors.py`, `test_upload.py`, `test_ocr.py`,
      `test_families.py`, `test_supabase_gateway.py` (real gateway over
      `httpx.MockTransport`: PostgREST filters, insert/update/delete, Storage
      upload/delete, signed URL parsing, 401/403/409 and network errors, plus
      upload/signed-url/duplicate flows through the API routes).

### Error envelope

The original `knowledge.md` Section 6.2 was not available in this workspace.
The envelope used by every error path is therefore a design choice:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Request validation failed.",
    "details": []
  },
  "request_id": "..."
}
```

`request_id` matches the `X-Request-ID` response header and the JSON request
log. Common codes: `VALIDATION_ERROR` (422), `AUTH_ERROR` (401), `FORBIDDEN`
(403), `NOT_FOUND` (404), `DUPLICATE_DOCUMENT` (409), `FILE_TOO_LARGE` (413),
`UNSUPPORTED_FILE` (415), `RATE_LIMITED` (429), `OCR_ERROR` (500),
`STORAGE_ERROR` (502), `DATABASE_ERROR` (502), `AGENT_DEGRADED` (503),
`INTERNAL_ERROR` (500).

### Role model

- `owner`: full access, including family update/delete.
- `editor`: read family/members and read/write members and documents.
- `viewer`: read-only. Any write route returns 403 `FORBIDDEN`.
- Users with no membership get 404 for family resources.

### API Core validation (2026-12-20)

| Check | Result |
|-------|--------|
| `ruff check .` in `apps/api` | Pass |
| `black --check .` in `apps/api` | Pass |
| `pytest -q` in `apps/api` | Pass: 67 tests |
| Real `SupabaseGateway` over `httpx.MockTransport` | Pass: filters, headers, body, Storage paths, signed URL shapes, 401/403/409/500/network mapping, API upload + duplicate + cleanup flows |
| Digital PDF OCR with the Appa and Amma samples (pdfplumber) | Pass: text present, confidence 1.0 |
| Image OCR and scanned PDF fallback (mocked Tesseract confidence data) | Pass: text, grouping, `eng+tam`, mean confidence |
| Sample PDF upload through `POST /api/v1/documents/upload` | Pass: 202, row saved, background OCR stores `ocr_text`, confidence 1.0, status `uploaded`, Storage path correct |
| Duplicate upload for same member | Pass: 409 `DUPLICATE_DOCUMENT` with existing document |
| Upload size, type, viewer and member-scope checks | Pass: 413, 415, 403, 404 envelopes |
| Low confidence / OCR failure | Pass: `needs_confirmation` with confidence 0.42 / 0.0 |
| Upload rate limit | Pass: 20 uploads accepted, 21st returns 429 `RATE_LIMITED` |
| Family and member CRUD, viewer read-only, owner-only family writes | Pass |
| JWT checks: missing, invalid, expired, non-user token | Pass: 401 `AUTH_ERROR` envelope |
| Request id echo and JSON log record | Pass |
| `pglast` on `003_api_core.sql` and updated seed | Pass: 37 + 14 statements |
| Existing AI engine Phase 2 harness | Pass: 115 checks, 0 fail |
| `docker compose config -q` | Pass |

API Core cleanup (review before Phase 3):

- Removed the unused `supabase` SDK dependency from `apps/api/pyproject.toml`.
- Removed the unused `SUPABASE_SERVICE_ROLE_KEY` setting from the API config
  and the API Compose service (the AI engine still uses it server-side).
- Removed the unused `LLMError` and `AgentError` classes from the API error
  module; add them in Phase 3 if the agent routes need them.
- Kept the user-token gateway, role guards, OCR service and error envelope as
  they are needed by the supplied Phase 2 spec.

Bugs found and fixed in the API Core (gateway tests):

1. `_pg_value` only quoted filter values that had a comma, bracket, quote or
   space. A value with a backslash was sent unquoted and unescaped. Backslashes
   now trigger quoting and escaping.
2. A non-JSON Storage response (for example an HTML error page with status 200)
   raised `DatabaseError` instead of `StorageError`. `_json` now takes the
   error class of the caller, and signed URL parsing uses `StorageError`.

Not checked here:

- Live Supabase JWT verification, PostgREST calls and Storage upload/signed URL
  calls (tests use a mocked gateway or `httpx.MockTransport` and locally signed
  JWTs).
- Execution of migration 003 on PostgreSQL/Supabase; only `pglast` parsing was
  available (no PostgreSQL or Docker daemon in this VM).
- Real Tesseract OCR of a scanned PDF or image (no Tesseract binary in this
  VM); the pdfplumber digital-PDF path ran for real, and Tesseract calls were
  mocked for image/scanned paths.
- Docker image build for `apps/api`.

---

## Phase 3 — LLM layer and first agents (COMPLETE, per supplied Phase 3 spec)

Status: the first Phase 3 slice is built in `apps/api`. A stored report (OCR
text) becomes a structured `ExtractedDocument`, its lab values are classified
deterministically and saved to `lab_results` with `confirmed_by_user=false`,
and its medicines are saved to `medications`. The remaining Phase 3 scope
(medication, vitals, nutrition and mental health agents, causal analysis) has
not started.

### Completed tasks

- [x] `apps/api/app/llm/base.py`: `LLMProvider` protocol with
      `async complete(prompt, schema, temperature, timeout) -> BaseModel`,
      provider errors, `LLMInvalidJSONError`, and strict JSON extraction and
      Pydantic validation (`parse_json_output`).
- [x] `apps/api/app/llm/gemini.py`: Gemini free tier with
      `responseMimeType: application/json` and schema in the prompt.
- [x] `apps/api/app/llm/groq.py`: Groq free tier with
      `response_format: {"type": "json_object"}`.
- [x] `apps/api/app/llm/ollama.py`: local Ollama with JSON-schema `format`.
- [x] `apps/api/app/llm/router.py`: reads `LLM_PROVIDER` from settings/.env
      and tries the primary, then Groq, then Ollama (duplicates skipped).
      Every provider call has a 30 s timeout and transient failures retry with
      backoff 1 s, 2 s, 4 s. Invalid JSON gets up to 2 repair prompts
      (`app/agents/prompts/repair.txt`). After all provider attempts the
      rule-based fallback runs; if it fails or returns nothing, the result is
      `degraded` and the agent is marked DEGRADED.
- [x] `apps/api/app/agents/state.py`: `ExtractedDocument`, `LabValue`,
      `Medicine`, `Finding`, `AgentResult[T]` (status `ok` / `degraded`),
      `LabExplanations`, `LabExpertOutput`, `SaveResult`, `ExtractionResponse`
      and `AgentState` with the Section 3.1 fields.
- [x] `apps/api/app/agents/prompts/`: `document_vision.txt`,
      `lab_expert.txt`, `repair.txt` and a `string.Template` renderer.
- [x] `apps/api/app/services/injection_filter.py`: strips instruction-like
      sentences (for example "ignore all previous instructions", role changes,
      system prompt requests) from document text and returns the removed
      pieces. Medical text before the phrase is kept.
- [x] `apps/api/app/agents/document_vision.py`: filters injection text first,
      tells the model the OCR text is untrusted data and not instructions,
      calls the router with `ExtractedDocument` schema, applies the OCR
      confidence (`< 0.6` -> `needs_confirmation`, otherwise `extracted`), and
      has a deterministic rule fallback.
- [x] `apps/api/app/agents/rule_parser.py`: deterministic fallback for printed
      lab rows (both spaced and single-space PDF text), wrapped two-line rows,
      patient details, report date and numbered medicine lines. Used only
      when the LLM chain and repair fail.
- [x] `apps/api/data/lab_ranges.json`: age and gender ranges for HbA1c, FBS,
      TSH, creatinine, LDL, vitamin D and Hb (hemoglobin). Boundary rules:
      HbA1c 5.6 normal, 5.7-6.4 borderline, 6.5+ high, 9.0+ critical.
- [x] `apps/api/app/agents/lab_expert.py`: deterministic classification
      (`low`, `normal`, `borderline`, `high`, `critical`, `unknown`) against
      `lab_ranges.json`; the LLM schema only contains explanation text, so a
      model answer can never change a classification. Rule-based explanation
      text is used when the LLM fails. Empty explanation plus DEGRADED when even
      the rule explanations fail.
- [x] `apps/api/app/services/extraction_store.py`: saves lab values
      (`confirmed_by_user=false`) and medicines through one PostgREST RPC call,
      `save_document_extraction`, so both inserts are in one transaction.
- [x] `apps/api/app/services/extraction.py`: Document Vision -> age from date
      of birth/member gender -> Lab Expert -> save -> document status update.
- [x] `apps/api/app/routers/documents.py`: `POST
      /api/v1/documents/{document_id}/extract`. Requires write role (viewer
      gets 403), returns the `ExtractedDocument` and save counts, and marks the
      document row `extracted` or `needs_confirmation`. Degraded Vision/Lab
      Expert returns 503 `AGENT_DEGRADED`.
- [x] `apps/api/app/supabase.py`: `rpc()` PostgREST function call helper.
- [x] `supabase/migrations/004_phase3_extraction.sql`: adds
      `lab_results.confirmed_by_user`, allows `borderline` and `critical` in
      `lab_results.flag`, and creates the transactional
      `save_document_extraction(uuid, uuid, uuid, jsonb, jsonb)` function
      (SECURITY INVOKER, execute granted to authenticated and service_role).
- [x] `.env.example`, `apps/api/app/config.py`, `docker-compose.yml`: added
      `LLM_PROVIDER`, API LLM provider settings, 30 s timeout and
      `LLM_MAX_REPAIRS`. `GEMINI_API_KEY`, `GROQ_API_KEY` and
      `OLLAMA_BASE_URL` were already in `.env.example`; the API now reads them.
- [x] `apps/api/Dockerfile`: copies `data/` so `lab_ranges.json` is in the
      image.
- [x] Tests: `test_llm_router.py`, `test_document_vision.py`,
      `test_lab_expert.py`, `test_extraction.py`, plus an RPC test in
      `test_supabase_gateway.py` and the fake gateway RPC handler in
      `conftest.py`.

### Design decisions for Phase 3

- **Table name:** the Phase 3 text said "medicines"; the existing schema
  table is `medications`. Extraction writes to `medications` and no duplicate
  table was added.
- **One transaction:** Supabase REST has no multi-table transaction, so the
  save step calls one Postgres function that inserts `lab_results` and
  `medications` together. A failed row constraint rolls back both inserts.
- **Classification cannot be changed by the LLM:** the Lab Expert prompt
  receives pre-classified values and asks only for explanation text. The
  response schema has only `test_name` and `explanation`.
- **Unknown age:** ranges use the adult window (age 30) and exact gender first,
  then shared "any" ranges. A value with no matching range is `unknown`.
- **LLM failures are visible:** failed provider names are returned in
  `degraded_agents` and `errors`. A rule-based fallback keeps the result usable
  without calling it a normal LLM answer.
- **Extraction status:** `needs_confirmation` when OCR confidence is under
  `OCR_CONFIRMATION_THRESHOLD` (0.6), otherwise `extracted`.

### Phase 3 validation (2026-12-20)

| Check | Result |
|-------|--------|
| `ruff check .` in `apps/api` | Pass |
| `black --check .` in `apps/api` | Pass |
| `pytest -q` in `apps/api` | Pass: 115 tests (67 previous + 48 new) |
| Router: primary fails, Groq answers | Pass: retries 4 times with sleep 1/2/4 s, provider `groq` |
| Router: Groq also fails, Ollama answers | Pass: sleeps 1/2/4 twice, provider `ollama` |
| Router: 30 s timeout applied to provider calls | Pass |
| Router: invalid JSON repaired on first retry | Pass: 1 repair, repaired model returned |
| Router: invalid JSON after 2 repairs, no rule fallback | Pass: `degraded`, agent marked DEGRADED |
| Router: rule fallback succeeds / fails | Pass: `rule_fallback` / `degraded` |
| Provider JSON-mode requests (MockTransport) | Pass: Gemini `responseMimeType`, Groq `json_object`, Ollama schema `format` |
| Lab Expert HbA1c boundaries | Pass: 5.6 normal, 5.7 borderline, 6.4 borderline, 6.5 high; 2.9 critical, 8.9 high, 9.0 critical |
| Lab Expert age and gender ranges | Pass: Hb, creatinine, TSH by age; unknown test -> `unknown` |
| LLM cannot change classification | Pass: schema takes explanation only; 7.8 stays `high` |
| Injection text in report | Pass: filtered from prompt; rule fallback output identical with/without injection |
| Low OCR confidence | Pass: `needs_confirmation` at 0.42; `extracted` at 0.6 |
| End-to-end Appa sample via upload + extract | Pass: `ExtractedDocument`, 5 classified `lab_results` rows (`confirmed_by_user=false`), 1 medicine row, one RPC call |
| End-to-end rule fallback (LLM down) | Pass: Appa 12 parsed values; HbA1c/FBS/LDL `high`, Hb/creatinine `normal`; rows saved; rule explanations |
| End-to-end Paatti prescription rule fallback | Pass: 3 medicines saved, 0 lab values |
| Viewer extract / missing document / no OCR text | Pass: 403 / 404 / 422 |
| Failed save validation leaves no partial rows | Pass |
| `pglast` on `004_phase3_extraction.sql` | Pass: 6 statements |
| `docker compose config -q` | Pass |

Not checked here:

- Live calls to Gemini, Groq and Ollama. Provider request shapes and JSON-mode
  settings were tested over `httpx.MockTransport`; the chain and repair logic
  were tested with mocked providers.
- Execution of migration 004 on PostgreSQL/Supabase; only `pglast` parsing was
  available in this VM.
- Docker image build for `apps/api` (no Docker daemon here).
- Real OCR of scanned images/PDFs (no Tesseract binary here); the digital-PDF
  path was exercised with the sample PDFs and mocked Tesseract for scans.

---

## Phase 3 fresh-eyes review (applied in the Phase 4 commit)

The router, agents and save flow were reviewed again. These clean fixes were
made:

- `injection_filter.py`: tightened instruction patterns so normal medical prose
  is kept (for example "may act as a vasodilator" and "do not disregard safety
  rules"). Negated phrases and role words are handled more carefully.
- `lab_expert.py`: removed unused logging code and a redundant mode expression.
- `llm/router.py`: removed the unused `DEFAULT_TIMEOUT` constant.
- `document_vision.py` and `extraction.py`: confidence clamping now rejects
  NaN and infinite values and returns 0.0.
- Extraction save is now idempotent: `save_document_extraction` deletes earlier
  `lab_results` and `medications` rows for the same document in the same
  transaction before inserting the new rows. Migration 005 replaces the
  function, and the fake gateway mirrors this behavior.
- Added regression tests in `tests/test_phase3_review.py`.

---

## Phase 4 — RAG and medicine agents (COMPLETE, per supplied Phase 4 spec)

Note: this Phase 4 slice is the user-supplied RAG and medicine agent scope.
The earlier substitute phase plan below lists debate council as phase 4; that
broader work is still not started.

### Completed tasks

- [x] `apps/api/app/services/embeddings.py`: lazy local
      `intfloat/multilingual-e5-small` model, 384-dim normalized vectors,
      `passage: ` prefix for stored chunks and `query: ` prefix for searches,
      dimension and finite-value checks, and pgvector literal packing.
- [x] `apps/api/app/services/rag.py`: embeds the query, calls
      `match_knowledge` with top-k = 5, filters similarity >= 0.75, returns
      `Citation(chunk_id, source, title, snippet)` items. When nothing passes,
      it returns message `no reliable reference found` instead of guessing.
- [x] `apps/api/data/kb/*.md`: 11 short reference notes in our own words with
      `title`, `category` and `source` front-matter. They cover metformin with
      contrast dye and alcohol, amlodipine with grapefruit, levothyroxine with
      calcium and iron, NSAIDs with blood-pressure medicines and CKD in older
      adults, elder medicine cautions, HbA1c and TSH lab notes, Indian food and
      nutrition notes, and generic medicines with Jan Aushadhi.
- [x] `apps/api/scripts/ingest_kb.py`: parses front-matter, chunks at about
      500 word-tokens with 50 overlap, adds the passage prefix through
      `LocalEmbeddings`, embeds, upserts on `chunk_id` (no duplicates on re-run)
      and prunes chunks no longer present. Uses the service role key from the
      server environment only. CLI: `python scripts/ingest_kb.py` from
      `apps/api`.
- [x] `apps/api/data/interactions.json`: deterministic drug-pair rules with
      pair, severity, mechanism, `when_to_ask_doctor` and RAG query. Also holds
      data-driven elder cautions (NSAID + CKD at age 60+, NSAIDs at age 65+)
      and allergy groups (penicillin, sulfa, NSAIDs).
- [x] `apps/api/data/generics.json`: brand to salt to generic entries with
      approximate prices, Jan Aushadhi flag and approximate Jan Aushadhi
      price, plus salt aliases and combination generics.
- [x] `apps/api/app/services/drug_names.py`: normalization maps brand names,
      salts, strengths and combinations to canonical ingredient keys. Example:
      `Glycomet 500` and `Metformin 500 mg` both map to `metformin`.
- [x] `apps/api/app/agents/medicine_safety.py`: family-wide agent. Pulls active
      medicines for all members, then checks drug-drug interactions (rules
      first, then RAG for explanation and citations), duplicate salts across
      the family, elder-risk cautions from age and conditions, and allergy
      conflicts. It emits `Finding` objects with severity, confidence,
      `citation_chunk_ids` and full citations. Wording is guidance only. If RAG
      fails, deterministic findings still return, descriptions say "no reliable
      reference found", and `rag` is marked degraded.
- [x] `apps/api/app/agents/cost_saver.py`: looks up same-salt generics and
      labels every price approximate (`*_approx_inr`, `price_label`,
      `prices_approximate`, `price_note`).
- [x] `apps/api/app/routers/medicine_safety.py`: `GET
      /api/v1/families/{family_id}/medicine-safety`. Returns findings, the
      member x medicine matrix with severity and citations, and cost-saving
      suggestions. Requires family membership; viewers can read; a user from
      another family gets 404.
- [x] `apps/api/app/agents/state.py`: added `Citation`, extended `Finding`
      (title, confidence, citations, member and medicine links), plus matrix,
      cost-saver and endpoint response models.
- [x] `supabase/migrations/005_phase4_knowledge.sql`: creates
      `knowledge_chunks` with RLS (read-only for authenticated users, writes
      for service_role), HNSW cosine index, `match_knowledge(p_query_embedding,
      p_match_count)` RPC, and replaces `save_document_extraction` with
      delete-then-insert for idempotent extraction.
- [x] `supabase/seed.sql`: added `ckd_stage_3` to Paatti's conditions and an
      as-needed Ibuprofen 400 mg medicine row, so the seed family check flags
      the NSAID + CKD pair with high severity and lists generic alternatives.
- [x] `apps/api/app/config.py`, `.env.example`, `docker-compose.yml`,
      `apps/api/Dockerfile`, `apps/api/pyproject.toml`: added RAG/embedding
      settings, `sentence-transformers` dependency, pre-download of the e5
      model in the image, scripts copied into the image, and the service role
      key passed to the API container for the ingestion script (still never
      used by request handlers).
- [x] Tests: `test_embeddings.py`, `test_rag.py`, `test_kb_ingestion.py`,
      `test_drug_names.py`, `test_medicine_safety.py`,
      `test_medicine_safety_api.py`, `test_phase3_review.py`; fake gateway now
      supports `match_knowledge` and idempotent extraction save.

### Phase 4 validation (2026-12-20)

| Check | Result |
|-------|--------|
| `ruff check .` in `apps/api` | Pass |
| `black --check .` in `apps/api` | Pass |
| `pytest -q` in `apps/api` | Pass: 165 tests (115 previous + 50 new) |
| Normalization | Pass: brand and salt names map to the same ingredient; combo brands and salts map to combination generics |
| Seed grandmother CKD + NSAID | Pass: Paatti age 76 with `ckd_stage_3` and Ibuprofen flagged `high`; rule interaction with amlodipine flagged `moderate` |
| Cross-member duplicate salt | Pass: Appa `Dolo 650` + Amma `Paracetamol 650 mg` detected as duplicate salt across members |
| Low-similarity query | Pass: RAG returns `no reliable reference found`; agent findings carry no citation and keep the phrase |
| Knowledge-based citations | Pass: every `drug_interaction` and `elder_caution` finding has at least one citation when RAG returns results |
| RLS / access on endpoint | Pass: outsider from another family gets 404 `NOT_FOUND`; viewer gets 200; unauthenticated gets 401 |
| Ingestion idempotency | Pass: two runs produce the same chunk set and count; removed notes are pruned; upsert uses `on_conflict=chunk_id` |
| Embeddings | Pass with fake model: model name `intfloat/multilingual-e5-small`, `passage: ` and `query: ` prefixes, 384 dims, wrong dims rejected |
| RAG | Pass with fake gateway: top-k passed to SQL, threshold 0.75 inclusive, citations have all fields, low scores filtered |
| Cost Saver | Pass: Glycomet -> Metformin with approximate brand/generic/Jan Aushadhi prices; all prices labelled approximate |
| `pglast` on `005_phase4_knowledge.sql` and updated seed | Pass: 20 + 14 statements |
| JSON rule files | Pass: `interactions.json` and `generics.json` parse cleanly |
| `docker compose config -q` | Pass |

Not checked here:

- Real loading of `intfloat/multilingual-e5-small` and real embedding
  similarity scores (no sentence-transformers/torch in this VM). Embedding and
  RAG tests use a fake embedder and fake gateway.
- Execution of migration 005 and the ingestion script against live Supabase /
  PostgreSQL (no database or Docker daemon here).
- Running `scripts/ingest_kb.py` against real Supabase credentials; only request
  shapes were checked with `httpx.MockTransport` and a fake store.
- Live seed-family check through the running API with real embedded KB chunks;
  the endpoint flow was tested with mocked gateway tables and a fake embedder.
- Docker image build for `apps/api` with the new e5 model download.

---

## Phase 5 — Trend, Risk and Care Action (COMPLETE, code + local checks; live check pending)

Note: this Phase 5 slice is the user-supplied trend, risk and care action scope.
It was built without live Supabase verification because no Supabase secrets are
saved in this workspace yet. Migration 006 was parsed with `pglast`, and all
tests use the mocked gateway or `httpx` request shapes.

### Fixes first

- [x] Extraction save deletes only rows where `confirmed_by_user = false`.
      `supabase/migrations/006_phase5_trends.sql` adds
      `medications.confirmed_by_user` and replaces
      `save_document_extraction` so user-confirmed lab results and medicines
      survive a later re-extraction. The fake gateway in `tests/conftest.py`
      mirrors this rule.
- [x] Extraction save stays atomic: `lab_results` and `medications` still save
      through one `save_document_extraction` RPC call in one transaction; no
      separate REST writes were added.
- [x] RAG similarity threshold calibrated with real sample queries (below) and
      changed from 0.75 to 0.84 in `app/config.py` and `.env.example`.

### RAG threshold calibration (2026-12-21)

Script: `apps/api/scripts/calibrate_rag_threshold.py` (run from `apps/api`:
`python scripts/calibrate_rag_threshold.py`). It needs no Supabase connection:
it embeds the 11 Markdown KB notes (11 chunks) and the sample queries with the
real local `intfloat/multilingual-e5-small` model, then sweeps thresholds.

| Item | Value |
|------|-------|
| Queries | 28 total: 20 relevant, 8 not covered / irrelevant (`out_of_scope` and `irrelevant`) |
| Relevant top-1 similarity | 0.7593 to 0.9270 |
| Other top-1 similarity | 0.7250 to 0.8390 |
| Threshold sweep | 0.50 to 0.95 in steps of 0.01 |
| **Chosen threshold** | **0.84** |
| Result at 0.84 | TP 18, FP 0, FN 2, TN 8; precision 1.00, recall 0.90, accuracy 0.9286 |

Why 0.84:
- The old 0.75 threshold let 6 of the 8 non-relevant queries through.
- 0.84 lets no non-relevant query through on this set. The two relevant
  queries below 0.84 ("What is Jan Aushadhi?" at 0.7593 and "Are millets good
  for blood sugar?" at 0.8285) return `no reliable reference found` and the
  care plan labels them "general information" instead of guessing.

### Completed tasks

- [x] `apps/api/app/agents/guidance.py`: shared wording guard
      (`FORBIDDEN_MEDICAL_PHRASES`, `is_safe_guidance_text`), guidance lines in
      English and Tamil, and shared date/age/condition helpers.
- [x] `apps/api/app/agents/trend_risk.py`: per member per test, reads numeric
      `lab_results` over time (confirmed and unconfirmed points are labelled
      on every point with separate counts). Direction (`rising`, `falling`,
      `stable`), total change and monthly rate come from plain Python
      (least-squares slope). Fewer than 3 points returns `not_enough_history`
      and the text "not enough history". Ranges come from
      `apps/api/data/lab_ranges.json` with age and gender selection. Flags:
      `moving_toward_borderline_high`, `moving_toward_high`,
      `already_high_and_rising`, `moving_toward_borderline_low`,
      `moving_toward_low`, `already_low_and_falling`, `none`. The LLM only
      writes explanations (`prompts/trend_risk.txt`); unsafe or diagnostic
      text is replaced by the deterministic explanation. All explanations say
      "worth discussing with your doctor".
- [x] `apps/api/data/follow_ups.json`: 9 bilingual follow-up rules (HbA1c,
      fasting sugar, thyroid, anemia, kidney panel, creatinine/eGFR, lipids,
      vitamin D, NSAID + CKD).
- [x] `apps/api/app/agents/care_action.py`: English or Tamil care plan from
      the member's `preferred_language` or the request `language`. Outputs
      simple explanation, rule-based suggested tests, 5 to 7 doctor questions,
      and medicine reminder schedule. Every statement and suggested test
      carries citation chunk IDs when RAG returns a chunk, otherwise
      `label = "general information"`. Statement text never uses diagnostic or
      prescription wording.
- [x] `apps/api/app/services/reminders.py`: maps frequency words to times and
      cron, builds reminders from active medicines, creates reminder rows once
      per member and medicine (idempotent), and has a background scheduler
      stub (`ReminderSchedulerStub`) that finds due rows and sends nothing (no
      SMS or WhatsApp yet).
- [x] `apps/api/app/services/emergency_summary.py`: one-page summary (name,
      age, blood group, allergies, conditions, active medicines, emergency
      contact), random token stored only as SHA-256 hash, default 24 h expiry,
      PNG QR data URL (`qrcode` library), owner revoke, public read-only JSON
      or 1-page HTML (`Accept: text/html`) with escaped values and no external
      assets.
- [x] `apps/api/app/routers/care.py`:
      `GET /api/v1/families/{id}/members/{mid}/trends`,
      `POST /api/v1/families/{id}/members/{mid}/care-plan` (writes reminder
      rows; viewers get 403),
      `POST /api/v1/families/{id}/members/{mid}/emergency-summary` (write role),
      `DELETE /api/v1/families/{id}/members/{mid}/emergency-summary` (owner
      only), and `GET /api/v1/public/emergency/{token}` (anon gateway).
      Outsiders from another family get 404.
- [x] `supabase/migrations/006_phase5_trends.sql`: `medications.confirmed_by_user`,
      emergency contact columns, conditional-delete save RPC,
      `emergency_share_links`, `emergency_access_logs`, and
      `get_emergency_summary()` (SECURITY DEFINER, granted to anon, returns
      only the summary fields and logs every access including expired or
      revoked links).
- [x] `supabase/seed.sql`: 3 older confirmed HbA1c results for Appa
      (5.9, 6.4, 6.9) plus the existing 7.8 unconfirmed result, giving a rising
      4-point HbA1c trend; synthetic emergency contacts for all 4 members.
- [x] `apps/api/app/config.py`, `.env.example`, `pyproject.toml`: added the
      `qrcode` dependency, `EMERGENCY_LINK_TTL_HOURS=24`, `PUBLIC_BASE_URL`,
      calibrated threshold 0.84.
- [x] Tests: `test_phase5_fixes.py`, `test_trend_risk.py`, `test_care_plan.py`,
      `test_emergency_summary.py`, `test_reminders.py`,
      `test_rag_calibration.py`; fake gateway updated for confirmed-row
      deletes and `get_emergency_summary`.

### Phase 5 validation (2026-12-21)

| Check | Result |
|-------|--------|
| `ruff check .` in `apps/api` | Pass |
| `black --check .` in `apps/api` | Pass: 72 files unchanged |
| `pytest -q` in `apps/api` | Pass: 201 tests (165 previous + 36 new) |
| Trend direction | Pass: HbA1c 5.6, 5.9, 6.2 rising; 7.8, 7.1, 6.4 falling; 5.6, 5.6, 5.6 stable |
| Fewer than 3 points | Pass: `not_enough_history`, text "not enough history" |
| Moving toward borderline/high | Pass: 5.6 → 5.9 → 6.2 flags `moving_toward_borderline_high` |
| Age/gender ranges | Pass: hemoglobin normal low 12.0 for female and 13.0 for male |
| LLM wording guard | Pass: "You have diabetes..." replaced; safe LLM text accepted; numbers and flags stay deterministic |
| Care plan wording | Pass: no forbidden diagnostic/prescription phrase in English or Tamil output |
| Tamil output | Pass: `language=ta` and profile default give Tamil statements, questions, reminders and disclaimer |
| Citations | Pass: every statement or suggested test has citation chunk IDs or `label = "general information"` |
| Reminders | Pass: times/cron per frequency, as-needed skipped from timed slots, created once per member + medicine, stub sends nothing |
| Emergency summary | Pass: QR PNG data URL, link valid 24 h, summary fields correct, active medicines only |
| Public link | Pass: read-only JSON/HTML, no IDs or token, access logged; expired and revoked links return 404 and are logged |
| Access control | Pass: outsider 404, viewer care-plan/emergency POST 403, editor revoke 403, owner revoke 200, unauth 401 |
| Extraction save fix | Pass: confirmed lab and medicine rows survive re-extraction; only unconfirmed rows are replaced |
| RAG threshold calibration | Pass: 28 real queries, chosen 0.84 (precision 1.00, recall 0.90) |
| `pglast` on `006_phase5_trends.sql` and seed | Pass: 33 + 17 statements |
| Seed changes | Pass: HbA1c history rows and emergency contacts present in `seed.sql` |
| `follow_ups.json` JSON | Pass |

Not checked here:

- Live Supabase execution of migration 006 and the updated seed.
- Live seed-family calls for `trends`, `care-plan`, `emergency-summary` and
  the public QR link. Endpoint tests use the fake gateway, mocked embeddings
  and `httpx.MockTransport`; the RAG calibration ran with the real local e5
  model.
- Real QR scan on a phone and the one-page HTML on a device.
- Docker image build with the new `qrcode` dependency.

Next live checks (when Supabase secrets are saved):

1. Apply `supabase/migrations/006_phase5_trends.sql`, then re-run `supabase/seed.sql`.
2. Call `GET /api/v1/families/f0000000-0000-4000-8000-000000000001/members/a0000000-0000-4000-8000-000000000001/trends`
   and expect the 4-point HbA1c trend with flag `already_high_and_rising`.
3. Call `POST .../care-plan` with `{"language": "ta"}` and open the emergency
   summary link.

---

## Phase 6 — Family dashboard (COMPLETE, code + local checks; live check pending)

Note: this Phase 6 slice is the user-supplied family dashboard scope. It was
built without live Supabase verification because no Supabase secrets are saved
in this workspace yet. Live login, the seed-family flow in a real browser and
the live migration runs are still pending (see the end of this section).

### Backend changes for Phase 6

- [x] Emergency-link RLS tightened in `supabase/migrations/006_phase5_trends.sql`
      (edited in place): insert needs `is_family_owner(family_id)` and
      `created_by = auth.uid()`, update needs the owner, no delete policy, and
      the old member-level create policies are dropped. The API endpoint
      `POST .../emergency-summary` now requires the owner; editors get 403.
- [x] Member API schemas gain `emergency_contact_name` and
      `emergency_contact_phone`.
- [x] `supabase/migrations/007_phase6_review.sql`: `review_document_extraction`
      RPC (`SECURITY INVOKER`) validates that every row belongs to the document,
      family and member, rejects a `family_users` viewer with 42501, applies
      edits, and when `p_confirm` is true sets `confirmed_by_user = true` on all
      rows of the document and the document status to `reviewed`. Granted to
      `authenticated` and `service_role`.
- [x] New endpoints: `GET /api/v1/documents/{id}`,
      `GET /api/v1/documents/{id}/extraction`,
      `PATCH /api/v1/documents/{id}/extraction` (edit and confirm through the
      RPC; flags are recomputed from `lab_ranges.json` for age and gender and
      cannot be set by the client),
      `GET /api/v1/families/{fid}/members/{mid}/documents`,
      `GET /api/v1/families/{fid}/members/{mid}/reminders`,
      `GET /api/v1/me/export`, and `DELETE /api/v1/me`.
- [x] `DELETE /api/v1/me` removes owned families (and their stored files),
      other memberships and `family_members.user_id` links, then deletes the
      Auth user with the service-role admin API. It returns 503
      `SUPABASE_NOT_CONFIGURED` when `SUPABASE_SERVICE_ROLE_KEY` is missing on
      the API server, and 403 before the Auth delete when a family is not owned
      by the caller as creator.

### Frontend completed tasks (`apps/web`)

- [x] Stack: React 18, TypeScript, Vite, Tailwind CSS, React Router, TanStack
      Query, Recharts, Supabase JS (auth only) and i18next (English and Tamil).
- [x] i18n: `src/i18n/en.ts`, `src/i18n/ta.ts`, `src/i18n/index.ts`. Noto Sans
      Tamil is bundled from `@fontsource/noto-sans-tamil`; no external fonts or
      analytics. Only the language choice is kept in `localStorage`
      (`arogya.lang`).
- [x] Auth: Supabase session stays in `sessionStorage` (never `localStorage`),
      consent flag and selected family ID are in `sessionStorage`, API token
      comes from the current session. API error envelope messages are shown to
      the user. Every flag shows a citation and the line "This is guidance, not
      a diagnosis. Please talk to your doctor."
- [x] Pages: Login and Signup with a consent screen (purpose, data stored,
      delete account); Family home with member cards (age, conditions, latest
      flags, EN/TA toggle); Upload (drag-drop or camera, type and size checks,
      progress, statuses, `DUPLICATE_DOCUMENT` link to the existing report);
      Review beside the original file (low confidence highlighted, edit and
      confirm sets `confirmed_by_user=true`); Trends (one Recharts line chart
      per test, shaded normal range, direction badge, "not enough history");
      Medicine safety (severity matrix with colour plus text and symbol,
      citation popover, cost-saving labelled "approximate"); Care plan
      (explanation, copy and print questions, reminders); Emergency summary
      (generate, revoke, QR, expiry; owner only); Settings (language, export
      data, delete data).
- [x] Shared UI includes loading, empty and error states, keyboard focus
      styles, and a mobile-first layout.
- [x] Tests: Vitest + React Testing Library in `src/pages/*.test.tsx` and
      `src/lib/api.test.ts` (upload states, unsupported type, duplicate
      handling, confirm flow, trend empty state, medicine safety labels and
      guidance line, API error envelope). Playwright smoke test in
      `e2e/phase6-smoke.spec.ts` at 390x844: login, consent, upload a sample,
      review and confirm, view trend with chart and guidance line.
- [x] Config: `eslint.config.js`, `vitest.config.ts`, `playwright.config.ts`,
      `package.json` scripts (`typecheck`, `lint`, `test`, `test:e2e`),
      `.env.example`, `docker-compose.yml` web environment, and the API
      `RAG_SIMILARITY_THRESHOLD` default in `docker-compose.yml` now matches
      0.84.

### Phase 6 review fixes (2026-12-22)

- [x] Review endpoint: an edit that changes the test name or value but matches
      no range rule now clears the stale flag to `unknown`; inverted reference
      ranges (`reference_low > reference_high`) return 422.
- [x] `DELETE /api/v1/me` deletes stored files for owned families before the
      family rows, and refuses to delete a family when the caller is not its
      creator (so the Auth user is not deleted while data remains).
- [x] `review_document_extraction` rejects `family_users` viewers so a direct
      RPC call cannot bypass the API write check; `006` no longer grants
      `delete` on `emergency_share_links`.
- [x] Web: sign-out and account deletion clear the Query cache, so cached
      health data cannot show to the next user in the same tab; sign-out still
      clears the local session when the server call fails.
- [x] Web: upload lets the user pick the report type (was fixed to
      `lab_report`), mirrors the API file-type check, resets the file input so
      the same file can be picked again, and stops status polling on error.
- [x] Web: member relations are translated, the consent page waits for auth
      loading, and the emergency page shows owner-only actions only to the
      owner (with a revoke option on reload).

### Phase 6 validation (2026-12-21)

| Check | Result |
|-------|--------|
| `black --check .` in `apps/api` | Pass: 74 files unchanged |
| `ruff check .` in `apps/api` | Pass |
| `pytest -q` in `apps/api` | Pass: 215 tests (201 previous + 14 new in `tests/test_phase6_backend.py`) |
| `pglast` parse | Pass: `006` 35 statements, `007` 3 statements, seed 17 statements |
| Emergency link access | Pass: owner create/revoke allowed; editor create/revoke 403 |
| Extraction review | Pass: edits saved, confirm sets all rows `confirmed_by_user=true` and status `reviewed`; bad rows and duplicate ids 422; outsider 404 |
| Account export and delete | Pass: export returns own data; delete removes families, memberships and user links and calls Auth admin delete; missing service-role key gives 503 |
| `npm run typecheck` in `apps/web` | Pass |
| `npm run build` in `apps/web` | Pass (Vite build; chunk size warning only) |
| `npm run lint` in `apps/web` | Pass: 0 errors, 5 `react-refresh/only-export-components` warnings |
| `npm test` in `apps/web` | Pass: 14 tests in 5 files |
| `npm run test:e2e` in `apps/web` | Pass: 1 test, Chromium phone profile 390x844, mocked Auth and API |

Not checked here:

- Live Supabase run of migrations `006` and `007` and the seed. `006` was
  edited in place, so an existing database needs the changed policies re-applied
  (or a fresh migration run).
- Real sign-in with Supabase Auth and the seed-family flow in a browser on a
  phone-size screen. The Playwright test mocks Supabase Auth and the API.
- Live `DELETE /api/v1/me` against Supabase Auth with a real
  `SUPABASE_SERVICE_ROLE_KEY`.
- Visual review of Tamil text, 360px layout and chart rendering. The only
  layout check is an automated no-horizontal-overflow check at 390px in the
  smoke test.
- Docker build of the web image with the new dependencies.

Note on the Playwright run in this VM: Chromium needed system libraries that
were not installed (`libglib-2.0.so.0` and others) and root was not available,
so the libraries were extracted to a temporary folder and passed through
`LD_LIBRARY_PATH` for the test run only. Nothing outside the repo is needed on
a normal machine after `npx playwright install --with-deps chromium`.

Next live checks (when Supabase secrets are saved):

1. Apply migrations `006` and `007`, then re-run `supabase/seed.sql`.
2. Set `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` and `VITE_API_URL` for
   `apps/web`, then start the web and API servers.
3. Sign in as `demo@arogyabrain.local`, accept consent, check the family home,
   upload a sample report, review and confirm values, and open Trends.
4. Generate and revoke an emergency link as the owner; confirm an editor gets
   403. Try export and delete account on a test account.

---

## Phase 7 — Hardening, Privacy and Deployment (COMPLETE for local checks; live/Docker checks pending)

Status: the user-supplied Phase 7 scope is built in code, tests, docs and
deployment files. All backend and web checks pass locally. Live Supabase,
Docker builds/staging Compose runtime, gitleaks and full OCR evaluation could
not run in this VM (see below).

### Security hardening

- [x] Upload hardening: allowed types re-checked by magic bytes (PDF `%PDF-`,
      JPEG/PNG/WEBP), executables/ZIP/scripts rejected, image pixel limit
      (`MAX_IMAGE_PIXELS=25,000,000`), PDF page limit (`MAX_PDF_PAGES=20`),
      images re-encoded to strip EXIF/GPS metadata before Storage upload.
- [x] Signed URLs clamped to `<= 300` seconds in config/service; private
      `documents` bucket unchanged.
- [x] Rate limits added for care plan (`30/hour`), emergency link create
      (`10/hour`), public emergency reads (`60/minute`) and existing upload
      (`20/hour`); optional Redis storage via `RATE_LIMIT_STORAGE_URI` for
      multiple workers (`/api/health` reports `rate_limit_storage`).
- [x] Emergency public links: noindex/cache headers on JSON, HTML and 404,
      existing expiry/revoke/access-log/rate limit kept.
- [x] Log redaction: bearer/JWT tokens, query secrets and emergency link tokens
      are masked; safe paths only; no OCR text, lab values or names logged.
- [x] `ALLOW_EXTERNAL_LLM=false` default; Gemini/Groq providers are not built
      unless explicitly enabled; `/api/health` shows `external_llm_allowed`.
- [x] Security matrix tests: every family/member/document/care/emergency/
      medicine-safety route checked for no-token 401, outsider 404 and viewer
      403 on writes (20 routes + upload); public link read-only.
- [x] Secrets only in env; gitleaks pre-commit config + allowlist + CI job;
      `.env.example` updated; no secrets committed.
- [x] Dependency audit: `npm audit --audit-level=high` reports 0 vulnerabilities.
      `pip-audit --skip-editable --ignore-vuln CVE-2026-137940` passes; Pillow
      13.0.0 is the latest release and that CVE has no fix yet. Dev deps were
      moved to patched lines (Pillow `>=13.0.0,<14`, black `>=26.10.1,<27`,
      pytest `>=9.0.3,<10`) and the tests pass with them.

### Privacy (DPDP)

- [x] `supabase/migrations/008_phase7_privacy.sql`: `consents` table with
      own-row RLS/grants, `families.delete_raw_uploads_after_ocr`, KB review
      columns (`reviewed_by`, `reviewed_at`).
- [x] `GET/POST/DELETE /api/v1/me/consents`: versioned consent grant (version
      checked, 422 with current version), supersede old active grants, withdraw
      with timestamp; `CONSENT_NOTICE_VERSION=2026-12-22`.
- [x] Account export includes consents, vitals and memories (without embedding
      vectors); account delete removes rows, stored files, embeddings and
      consent rows (tests assert nothing remains).
- [x] Retention choice: owner can set `delete_raw_uploads_after_ocr` on a
      family; after OCR the stored raw file is deleted and
      `source_file_path` cleared, extracted text/values kept.
- [x] Standalone consent notice (`docs/consent-notice.md`, English + Tamil),
      record of processing (`docs/record-of-processing.md`), breach response
      plan with 72-hour Board/user notification, contacts, containment and
      checklist (`docs/breach-response.md`).
- [x] Web: consent page records versioned consent through the API and can
      withdraw; Settings has consent card/withdraw and owner retention toggle;
      API URL/notice fields typed and i18n added in English and Tamil.

### Extraction evaluation

- [x] 30 synthetic anonymized reports in `apps/api/data/eval/` (printed labs
      and prescriptions, Tamil/English mix, scanned PDFs, phone photos,
      handwritten prescriptions) with manifest of expected fields.
- [x] `scripts/eval_extraction.py` measures field precision/recall/F1, field
      accuracy, exact case rate, needs-confirmation rate overall and per doc
      type/kind; skipped cases are reported separately.
- [x] `docs/eval-results.md` records the real run: 15 evaluated, 15 skipped
      (no Tesseract/poppler here). Before the parser fix: overall F1 0.6296,
      field accuracy 0.4595, exact 0.60 (prescriptions 0.0 because the rule
      parser put frequency into `dosage` on single-line rows). After the
      Phase 7 review fix (rerun): 27 TP, 0 FP, 0 FN, all metrics 1.0 on the
      15 text-layer/text-stage cases; 15 OCR cases still skipped. Numbers
      were not tuned; the earlier failure and the limits are documented.

### Medical safety

- [x] `docs/clinical-review.md` lists all 11 KB notes, 10 interaction rules,
      2 elder cautions, 3 allergy groups, 7 lab range tests, 9 follow-up rules
      and 75 Tamil template strings, each with blank reviewer/date columns and
      sign-off block.
- [x] Blank `reviewed_by`/`reviewed_at` added to KB front matter and JSON rule/
      range files; loaders and KB ingestion carry the fields; new
      `app/agents/clinical_review.py` computes unreviewed items.
- [x] Care plan/trends and medicine-safety responses include
      `unreviewed_items` and `review_notice`; web shows an amber notice on
      care plan, medicine safety and trends screens while items are unreviewed.
- [x] Tests check that guidance output contains no diagnostic/prescription
      wording and that unreviewed metadata produces the notice.

### Deployment and operations

- [x] `apps/api/Dockerfile`: pinned `python:3.12.8-slim`, non-root user,
      Tesseract English+Tamil, poppler, e5 model baked, container healthcheck.
- [x] `apps/web/Dockerfile`: dev stage for Compose, production multi-stage
      Node build -> `nginxinc/nginx-unprivileged` non-root on 8080 with
      `apps/web/nginx.conf` (security headers, SPA fallback, `/healthz`, asset
      caching, no server tokens).
- [x] `docker-compose.staging.yml`: API (2 workers, Redis limiter, tmpfs,
      non-root image, loopback ports), web production image, private Redis with
      healthcheck; no source bind mounts.
- [x] `.github/workflows/ci.yml`: API (ruff, black, pytest, pip-audit), web
      (npm audit, typecheck, lint, test, build), gitleaks secret scan;
      `.pre-commit-config.yaml` + `.gitleaks.toml`; `.env.example` and dev
      `docker-compose.yml` updated.
- [x] `docs/deploy.md`: separate staging/production Supabase projects,
      `ap-south-1` region guidance, migrations, private bucket, secrets,
      backups/PITR and restore drills, rollback, structured logs, error alerts,
      uptime checks on `/api/health` and web `/healthz`, CI and post-deploy
      checklist.

### Phase 7 validation (2026-12-22)

| Check | Result |
|-------|--------|
| `black --check .` in `apps/api` | Pass: 77 files unchanged (black 26.12.0) |
| `ruff check .` in `apps/api` | Pass |
| `pytest -q` in `apps/api` | Pass: 260 tests (215 previous + 45 new in `tests/test_phase7_backend.py`, including review-fix tests) |
| `pglast` parse of `008_phase7_privacy.sql` | Pass: 22 statements |
| YAML parse of CI, Compose files and pre-commit config | Pass (PyYAML) |
| Eval script run (30 cases) | Exit 0; 15 evaluated, 15 skipped; rerun after parser fix: 27 TP, 0 FP, 0 FN, all metrics 1.0 on evaluated cases; results in `docs/eval-results.md` |
| `npm run typecheck` in `apps/web` | Pass |
| `npm run build` in `apps/web` | Pass (Vite build; chunk size warning only) |
| `npm run lint` in `apps/web` | Pass: 0 errors, 5 `react-refresh/only-export-components` warnings |
| `npm test` in `apps/web` | Pass: 15 tests in 5 files (new unreviewed-notice test) |
| `npm audit --audit-level=high` in `apps/web` | Pass: 0 vulnerabilities |
| `pip-audit --skip-editable --ignore-vuln CVE-2026-137940` | Pass after upgrading Pillow/black/pytest; one unfixable Pillow CVE ignored and documented |

Not checked here:

- Docker image builds for API and web and running `docker-compose.staging.yml`
  (no Docker daemon in this VM). YAML syntax only.
- Live Supabase run of migration `008`, the new consent/export/delete flows,
  Redis rate-limit storage and private bucket/signed URL behaviour (tests use
  the mocked gateway).
- gitleaks binary is not installed; only config syntax and the CI job are in
  place. CI has not run on GitHub yet.
- Tesseract/poppler OCR evaluation: 15 of 30 cases skipped here; the Docker
  image installs both, so rerun `python scripts/eval_extraction.py` there for
  full numbers.
- Visual review of the new consent/settings/notice screens in a browser; web
  unit tests cover the trends notice only. Consent and settings screens were
  typechecked and built, not clicked through.
- Full `pip-audit` against the heavy ML dependency set (torch/
  sentence-transformers not installed in this VM); CI will install and audit
  the full project environment.

### Phase 7 fresh-eyes review fixes (2026-12-22)

- [x] Rule parser: single-line prescriptions like
      `1. Tab. Metformin 500 mg - Twice daily after food` now store dose and
      frequency in separate fields; strength continuations (`500 mg + Vitamin
      D3 250 IU`) stay in `dosage` and two-line prescriptions still work.
- [x] Family delete and account delete now remove stored files first and stop
      with 502 `STORAGE_ERROR` before changing rows if a file cannot be
      removed. Missing objects count as already deleted, so a retry is safe.
      Account delete checks the family-creator rule before any deletion, so a
      refusal never leaves data half removed.
- [x] Upload rejects Pillow decompression-bomb images with 422 instead of 500.
- [x] 500 error logs no longer include `AppError` message text (upstream error
      text can contain health data); only code, error type, method and safe
      path are logged.
- [x] Regression tests added (parser, image bomb, family file delete, creator
      check, storage failure abort).

Next live checks (when secrets and Docker are available):

1. Build both images; run `docker compose -f docker-compose.staging.yml
   --env-file .env.staging up -d`; confirm `/api/health` shows
   `rate_limit_storage: "redis"` and `external_llm_allowed: false`; confirm web
   `/healthz` and security headers.
2. Apply migration `008` to the staging Supabase project, enable the private
   bucket checks, and run ingest with review metadata.
3. Run the eval script inside the API image for all 30 OCR cases and update
   `docs/eval-results.md` with the real numbers.
4. Click through consent grant/withdraw, owner retention toggle, export and
   delete in a real browser on mobile; confirm the unreviewed notice clears
   after review metadata is filled.

---

## Phase 8 — Pilot-ready Product (COMPLETE for local checks; live pilot checks pending)

Status: pilot features, tests and docs are built locally. GitHub CI, staging and
live third-party accounts are not available in this workspace, so every live
integration is listed below as untested.

### Completed tasks

- [x] Onboarding: invite-code sign-up (`POST /api/v1/pilot/invite-codes/redeem`,
      atomic max uses/expiry/inactive checks in migration 009 RPC), 3-step
      onboarding page/store, sample demo family page (`/demo`).
- [x] Upload: mobile camera capture with auto-crop, rotate and blur warning
      (`lib/imagePrep.ts`), multi-page report upload
      (`POST /api/v1/documents/upload-multipage`, combines page images into one
      PDF), plus optional WhatsApp Business Cloud API upload behind
      `WHATSAPP_UPLOAD_ENABLED=false`: signature check, OTP phone linking,
      same document OCR pipeline and short-link reply. Short links use
      `/api/v1/public/s/{code}` with 302 redirect and `X-Robots-Tag: noindex`.
- [x] Plans and payments: seeded plans `free_pilot`, `family_monthly`,
      `family_yearly` with member/monthly-upload limits enforced in API and
      shown on the plan page; Razorpay subscriptions test mode only (live mode
      blocked with 503), signed webhook, plan status on profile, GST invoice
      fields stored, no card data accepted. UI at `/plans`.
- [x] Reminders: email + WhatsApp template delivery with feature flag,
      per-reminder opt-out (care plan checkbox), profile-level channel opt-in
      and quiet hours (Settings page). Delivery attempts logged in
      `reminder_deliveries`.
- [x] Feedback: “Was this correct?” on each lab value/flag and medicines.
      Only correction feedback is stored in `feedback_events`, with no user,
      family, member, document or patient identifier. Admin-only metrics page
      (`/admin/metrics`, API requires `ADMIN_EMAILS`/`ADMIN_USER_IDS`) shows
      correction rate, needs_confirmation rate, flag helpfulness and
      normalized error counts per endpoint; no health content and no
      third-party trackers.
- [x] Support and safety: visible disclaimer, Contact support and Report a
      wrong result buttons in the footer/review/support pages (`/support`),
      critical-value banner on review when a flag is critical with the exact
      text “Please contact a doctor or emergency services.”, public status page
      `/status`, and `docs/runbook.md`.
- [x] Schema/ops: `supabase/migrations/009_phase8_pilot.sql` (76 statements),
      `.env.example`, Compose support email pass-through, `docs/deploy.md` and
      `docs/runbook.md` updated.

### Phase 8 validation (2026-12-22)

| Check | Result |
|-------|--------|
| API `black --check .` and `ruff check .` | Pass |
| API `pytest -q` (full suite, including 15 new Phase 8 tests) | Pass: 275 passed, 1 warning |
| Phase 8 backend tests (invite limits/expiry, plan limits, Razorpay/WhatsApp bad signatures, live payment blocked, OTP flow, short link, feedback no personal data, admin metrics no health content, opt-out + quiet hours, reminder opt-out endpoint, multi-page PDF, support info) | Pass: 15 passed |
| Web `npm run typecheck`, `npm run lint` | Pass (0 errors; 6 `react-refresh` warnings) |
| Web `npm test` (ReviewPage now covers critical banner and feedback request) | Pass: 16 passed in 5 files |
| Web `npm run build` | Pass (Vite production build) |
| `pglast` parse of `009_phase8_pilot.sql` | Pass: 76 statements |
| Docker Compose config, Docker builds, gitleaks, pip-audit, npm audit | Not run here (no Docker/gitleaks; CI is not live) |

### Not tested live (kept clearly listed)

- Migration 009 was parsed with `pglast` but not executed on PostgreSQL/Supabase
  here. The RPC under concurrent redeems and RLS grants still need a staging
  database check.
- Real Razorpay test-mode subscription creation and webhook delivery (tests use
  `httpx.MockTransport` and HMAC fixtures). The Razorpay plan IDs and webhook
  endpoint are not configured yet.
- Real WhatsApp Business Cloud API: media download, text/template sends,
  webhook delivery from Meta, and OTP delivery on a phone. Both WhatsApp flags
  stay off by default and the `medicine_reminder` template is not approved.
- Real SMTP reminder delivery to a mailbox; tests use fake email/WhatsApp
  senders. Quiet hours skip delivery instead of queueing for later.
- Browser visual/mobile check of sign-up with invite code, onboarding, demo
  page, camera auto-crop/rotate/blur warning, multi-page upload, plans/GST
  form, reminder preferences, feedback buttons, admin metrics, support and
  status pages. These were typechecked, unit-tested where noted, and built,
  but not clicked through in a browser.
- Live admin metrics across multiple API workers: error counts are per-process
  in memory and reset on restart.
- GitHub Actions CI, staging deploy, Docker image builds, gitleaks and full
  dependency audit remain unverified until CI/staging are live.

Next live checks:

1. Apply migration 009 to staging; create pilot invite codes and set
   `ADMIN_EMAILS`; confirm `/admin/metrics` returns 403 for non-admins.
2. Configure Razorpay test keys/plan IDs and webhook; check a test subscription
   and re-deliver a signed webhook; confirm a bad signature is rejected.
3. With WhatsApp flags still off, confirm webhook returns 404; then enable in
   staging with a test number, verify OTP linking, image upload and short link
   reply, and confirm `medicine_reminder` template delivery.
4. Configure SMTP; verify email reminder delivery, per-reminder opt-out and
   quiet-hours skip, and inspect `reminder_deliveries`.
5. Click through the new screens on a phone browser, including camera capture
   and multi-page upload, and check the critical-value banner on a critical
   report.

---

## Earlier Phase 2 build — AI engine core (COMPLETE, kept)

Status: OCR ingestion, local embeddings, Supabase persistence and memory
write/search are built and validated against mocked Supabase HTTP responses.
Phase 3 has not started.

### Completed tasks

- [x] `app/ocr.py`: text extraction for plain text, PDF (text layer with
      `pypdf`, then Tesseract OCR of pages rendered with `pypdfium2`) and
      images (PNG/JPEG/TIFF/BMP/WEBP) using Tesseract English + Tamil. Optional
      libraries load lazily; missing Tesseract returns a clear error.
- [x] `app/lab_parser.py`: deterministic parser for 35 common lab tests
      (single-line rows and wrapped two-line rows), explicit flags HIGH / LOW /
      NORMAL, fallback flag from the printed reference range, and report-date
      detection. No LLM, no invented values.
- [x] `app/text_utils.py`: text cleanup and overlapping chunking.
- [x] `app/embeddings.py`: lazy local `all-MiniLM-L6-v2` model, normalised
      384-dim vectors, dimension check, pgvector literal packing.
- [x] `app/store.py`: PostgREST client over `httpx` with the service role key
      (`documents`, `lab_results`, `memory_embeddings`, `agent_runs`,
      `match_memory` RPC). Placeholder credentials mean "not configured".
- [x] `app/memory.py`: memory write (one row per chunk with embedding) and
      vector search through `match_memory`.
- [x] `app/ingest.py`: full ingestion flow: text or file → OCR → lab parser →
      English and Tamil summaries → `documents` row (`processing` →
      `extracted`, or `failed` on a write error) → `lab_results` rows → memory
      header chunk plus text chunks.
- [x] `app/main.py`: new endpoints:
      - `POST /api/v1/documents/ingest` (text or base64 file, max 10 MB)
      - `POST /api/v1/memory` (write a memory row, HTTP 201)
      - `POST /api/v1/memory/search` (vector search)
      - `POST /api/v1/runs` now also saves `agent_runs` and the final plan to
        memory when Supabase is configured; response adds `persisted` and
        `memory_chunks_written`
      - `GET /health` reports `supabase_configured`, embedding model and which
        optional libraries are present.
- [x] `supabase/migrations/002_match_memory_service_role.sql`: fixes
      `match_memory()` for the backend. It is `SECURITY INVOKER` and called
      `is_family_member()` (which reads `auth.uid()`), so the service role
      always got zero rows. The function now also allows
      `current_user in ('service_role', 'postgres')` while keeping the
      membership check for signed-in users and RLS for every other role.
- [x] `app/config.py`, `.env.example`, `docker-compose.yml`: new settings
      (`SUPABASE_TIMEOUT_SECONDS`, `EMBEDDING_DEVICE`, `OCR_LANGUAGES`,
      `MAX_UPLOAD_BYTES`, `MEMORY_CHUNK_CHARS`, `MEMORY_CHUNK_OVERLAP`,
      `MAX_MEMORY_CHUNKS_PER_DOCUMENT`).
- [x] `Dockerfile`: pre-downloads `all-MiniLM-L6-v2` into `HF_HOME` so the
      container works offline; Tesseract with `eng` + `tam` packs.
- [x] `requirements.txt`: added `pypdf`, `pypdfium2`; removed the unused
      `supabase` SDK (the engine uses plain `httpx` REST calls).
- [x] Version bumped to `0.2.0`.

### Folder layout (AI engine)

```
services/ai-engine/
├── app/
│   ├── __init__.py        version 0.2.0
│   ├── config.py          settings (env vars, no real secret defaults)
│   ├── state.py           ArogyaGraphState
│   ├── graph.py           LangGraph supervisor (Phase 1 safety path)
│   ├── llm.py             Gemini → Groq → Ollama fallback chain
│   ├── main.py            FastAPI app and endpoints
│   ├── ocr.py             text / PDF / image extraction
│   ├── lab_parser.py      deterministic lab value parser
│   ├── text_utils.py      clean_text, collapse_whitespace, chunk_text
│   ├── embeddings.py      local sentence-transformers embeddings
│   ├── store.py           Supabase PostgREST client
│   ├── memory.py          memory write and vector search
│   └── ingest.py          document ingestion orchestration
├── requirements.txt
└── Dockerfile
supabase/migrations/
├── 001_init.sql
└── 002_match_memory_service_role.sql
```

### Behaviour when something is missing

| Situation | Result |
|-----------|--------|
| Supabase not configured (empty or placeholder values) | Ingestion still returns extracted labs and summaries with `persisted=false` and warning `supabase_not_configured`. Memory write/search return 503 `supabase_not_configured`. Runs still work with `persisted=false`. |
| Embedding model or library missing | Ingestion saves the document and labs, skips memory, adds `memory_skipped:embeddings_unavailable`. Memory write/search return 503 `embeddings_unavailable`. Runs are saved and add `memory:embeddings_unavailable` to `degraded_agents`. |
| Supabase write fails during ingestion | HTTP 502 `supabase_write_failed`; a document row already created is marked `failed`. A memory write failure after saving the document only adds warning `memory_write_failed`. |
| Supabase fails during a run | The run response is still returned with `persisted=false` and `supabase_persistence` in `degraded_agents`. |
| Unsupported file, empty text, bad base64, both/neither source | HTTP 422. |
| Tesseract missing on the host | HTTP 503 `ocr_unavailable` (only for PDFs without a text layer and for images). |
| File larger than `MAX_UPLOAD_BYTES` | HTTP 413. |

### Safety notes for Phase 2

- Summaries are generated by fixed templates, not by an LLM. They list the
  extracted values, mark high/low by the report's own flag (or the printed
  reference range), and always say the result is not a diagnosis. Every
  ingestion summary carries a "show this to your doctor" line.
- The lab parser reads only printed values for a known test list. It never
  guesses a value, and a missing reference range gives flag `unknown`.
- Memory search returns only rows of the requested `family_id`; the AI engine
  uses the service role key on the server side only. The key never goes to the
  browser.

---

## Design decisions

### 1. Database schema (substitute for Section 4)

| # | Table | Purpose |
|---|-------|---------|
| 1 | `families` | Family group; creator and language. |
| 2 | `family_members` | Person + Digital Twin identity; links `auth.users`. |
| 3 | `documents` | Uploaded reports/prescriptions; raw text, EN/TA summaries. |
| 4 | `lab_results` | Values extracted from documents with reference range and flag. |
| 5 | `vitals` | Manual, wearable and device readings; unique external id. |
| 6 | `medications` | Active and past medicines (no dose changes by the app). |
| 7 | `reminders` | Cron-style reminder definitions for the notifier. |
| 8 | `notifications` | Outbound Telegram/email/in-app alerts and delivery status. |
| 9 | `chat_messages` | Tamil/English/Tanglish conversation with safety flags. |
| 10 | `agent_runs` | One row per LangGraph run (input, state, plan, confidence). |
| 11 | `memory_embeddings` | 384-dim memory chunks with HNSW cosine index. |

RLS rules:

- All 11 tables have RLS enabled and forced. `anon` has no table grants.
- Access is scoped by `family_id` through `public.is_family_member()`,
  `public.is_family_owner()` and `public.current_family_ids()` (all
  `SECURITY DEFINER`, `search_path` pinned).
- Child tables use a composite FK `(member_id, family_id)` so a row can never
  point at a member of another family.
- `authenticated` gets select/insert/update/delete; RLS decides the rows.
- `service_role` keeps `BYPASSRLS` for backend jobs (notifier, ai-engine).
- `match_memory()` is `SECURITY INVOKER`, checks membership for signed-in
  users, and (since migration 002) allows the service role and `postgres`.

### 2. Phase plan (substitute for Section 11)

| Phase | Scope | Status |
|-------|-------|--------|
| 1 | Foundation, monorepo scaffold, Supabase schema with RLS and seed data | Done |
| 2 | API Core (`apps/api`: JWT auth, error envelope, logging, family/member CRUD, idempotent upload + OCR) and earlier AI engine core (`services/ai-engine`) | Done |
| 3 | Specialist agents (lab, medication, vitals, nutrition, mental health) and causal analysis | In progress: LLM layer, Document Vision, Lab Expert and save step done; remaining agents and causal analysis not started |
| 4 | Debate council, adversarial rounds, mandatory safety critic, confidence scoring | Not started |
| 5 | Foresight what-if simulator and Digital Twin snapshot API | Not started |
| 6 | Notifier: reminder scheduler, Telegram/email delivery, wearable webhooks | Not started |
| 7 | Web dashboard: auth, real family data, upload, trend views with Recharts | Done as the supplied Phase 6 scope (login, family home, upload, review, trends, medicine safety, care plan, emergency summary, settings); agent debate viewer and voice not started |
| 8 | Live agent debate viewer (SSE), Tamil/English voice in and out | Not started |
| 9 | End-to-end demo with the seed family and the three sample reports | Not started |
| 10 | Hardening: tests, rate limits, observability, deployment guide | Not started |

### 3. Other decisions

- **Auth in the database:** helpers live in `public` and are defined after the
  tables, because `LANGUAGE sql` validates its body at creation time.
- **LLM calls:** plain `httpx` REST calls (no vendor SDKs) to keep the image
  small and the fallback chain easy to test.
- **Supabase calls:** also plain `httpx` REST calls (PostgREST) with the
  service role key. No Supabase SDK dependency.
- **No LLM configured:** the graph still returns a safe, disclaimer-carrying
  plan, marks `health_summary_llm` as degraded, and lowers confidence.
- **Emergency guard:** deterministic red-flag patterns (chest pain, breathing
  difficulty, stroke signs, self-harm, seizures, heavy bleeding, loss of
  consciousness) bypass the LLM and return a 108/112 emergency message with
  confidence 95. Confidence for normal answers is capped at 85.
- **Seed embeddings:** `memory_embeddings.embedding` is left `NULL` on purpose
  in the seed; real 384-dim vectors are written at runtime (Phase 2).
- **Embedding model:** loaded lazily on the first memory call and cached in
  process memory. The Docker image pre-downloads it at build time; a local
  non-Docker run downloads ~90 MB on first use.
- **Ingestion input:** JSON with either `text` or `file_base64` (data: URL
  prefix accepted). No multipart dependency is needed.
- **Tamil summary:** a fixed Tamil template that reports counts and test names
  high/low plus the doctor-review line. It is not machine translation.
- **Document status flow:** `processing` on insert, then `extracted` with
  summaries after labs are saved; `failed` if a write fails mid-way.
- **Memory chunking:** one header chunk (title, doc type, date, English
  summary) plus overlapping text chunks (900 chars, 120 overlap), capped at 20
  chunks per document (`memory_chunks_truncated` warning when cut).
- **Demo login:** seed creates `demo@arogyabrain.local` with password
  `ChangeMe-Demo1!` only when the Supabase `auth` schema exists. This is a
  synthetic demo credential and must be changed or removed before any real
  deployment.
- **Web container:** Phase 1 runs the Vite dev server in the `web` container for
  local development; a static production build can replace it in Phase 10.
- **API error envelope:** Section 6.2 was not provided, so the API Core uses
  `{"error": {"code", "message", "details"}, "request_id"}` for every error.
- **API Supabase access:** request handlers use the caller's JWT with a thin
  `httpx` PostgREST/Storage client, so RLS and Storage policies apply. The AI
  engine keeps using the service role key for server-side batch work.
- **API roles:** `family_users.role` is `owner`, `editor` or `viewer`. Viewers
  are read-only; only owners update or delete a family.
- **API duplicate check:** SHA-256 hash of the file bytes, unique per
  `member_id` (pre-check plus unique index
  `documents_member_file_hash_unique`).
- **API Storage path:** bucket `documents`, object key
  `{family_id}/{member_id}/{uuid}.{ext}`; the database stores the bucket-
  qualified `source_file_path` `documents/{family_id}/{member_id}/{uuid}.{ext}`.
- **API OCR confirmation:** status is `uploaded` when the mean word-confidence
  score is at least 0.6, otherwise `needs_confirmation`. A low-confidence custom
  `OCR_CONFIRMATION_THRESHOLD` can change the cut-off.

---

## Assumptions

- Supabase provides the `anon`, `authenticated`, `service_role` roles and the
  `auth` schema with `auth.uid()`; `extensions` schema holds `pgvector` and
  `pgcrypto`. PostgREST runs as `service_role` when called with the service
  role key, so `current_user = 'service_role'` inside `match_memory()`.
- The three sample reports are plain text (matching `samples/*.txt`). PDF and
  image OCR paths are implemented but not exercised in this environment (no
  Tesseract binary here).
- The demo family members use the nicknames Appa (father), Amma (mother),
  Paatti (grandmother) and Arjun (son).
- Ports: api 8001, ai-engine 8000, notifier 4000, web 5173.
- Migration 003 expects the Supabase `storage.buckets` and `storage.objects`
  tables for the private bucket and policies; without them it skips only that
  Storage section. It expects the `auth` schema like migration 001.
- `knowledge.md` Section 6.2 (exact error envelope) was never received; the
  envelope above is the documented substitute and can be reconciled later.

---

## Validation performed

### Phase 1 (2026-12-19)

| Check | Result |
|-------|--------|
| `pglast` (real PostgreSQL parser) on migration and seed | Pass: 144 + 14 statements |
| Migration + seed executed on embedded PostgreSQL 19 | Pass |
| RLS tests: own-family access, other-family hidden, update/delete/insert blocked, anon denied, service_role bypass, composite FK, trigger | Pass (26 checks) |
| Seed idempotency (seed run twice) | Pass: row counts unchanged |
| `docker compose config -q` (Docker Compose v5.8.1) | Pass |
| AI engine tests via FastAPI TestClient: health, normal run, emergency run, validation error | Pass |
| `notifier`: `tsc` typecheck + build, runtime `/health`, 503 when channel not configured, 400 on bad body | Pass |
| `web`: `tsc --noEmit` + `vite build` | Pass |

Bugs found and fixed in Phase 1:

1. Emergency inputs skipped the node that builds the emergency plan. Routing
   now sends emergency cases to `safety_critic`.
2. RLS helper functions were defined before `family_members` existed. They now
   come after the tables.
3. `supabase_service_role_key` setting name did not match the env var name in
   `.env.example` and `docker-compose.yml`. Fixed.

### Earlier Phase 2 — AI engine core (2026-12-20)

| Check | Result |
|-------|--------|
| `pglast` on 001, 002 and seed | Pass: 144 + 3 + 14 statements |
| Lab parser on `samples/appa_blood_report.txt` | Pass: all 12 values with unit, range and flag match the seed data |
| Lab parser on `samples/amma_thyroid_report.txt` | Pass: all 5 values match the seed data; two-line TSH row parsed |
| Lab parser on `samples/paatti_prescription.txt` | Pass: 0 lab values (correct) |
| Report dates from the 3 samples | Pass: 2026-11-18, 2026-11-20, 2026-11-22 |
| Flag derivation without a printed flag | Pass: low, unknown, normal |
| Chunking: size bound and overlap | Pass |
| Embeddings: fake model path, 384-dim check, pgvector literal, dimension mismatch, missing library | Pass |
| Supabase store over `httpx.MockTransport`: headers, `return=representation`, error mapping, placeholder detection | Pass |
| API with mocked Supabase + fake embedder (TestClient) | Pass: ingest order and payloads, lab linkage, memory vector literals, base64 file upload, prescription path, memory write/search RPC body, run persistence and memory write, emergency run, validation errors |
| API without Supabase | Pass: ingest degrades with `persisted=false`, memory endpoints 503, runs still work |
| API with Supabase failing | Pass: ingest 502, search 502, run degrades with `supabase_persistence` |
| API with embeddings unavailable | Pass: search/write 503 `embeddings_unavailable`, ingest saves and skips memory |
| `docker compose config -q` (Docker Compose v5.8.1) | Pass |
| Run with store OK and embeddings unavailable: response degraded and `agent_runs` row patched | Pass |
| Total harness checks | 115 pass, 0 fail |

Bugs found and fixed in the earlier Phase 2 AI engine build:

1. `Fasting Blood Sugar (FBS)  142 ...`: a short form in brackets between the
   test name and the value stopped the parser. The parser now skips an
   optional trailing `(ABC)` alias before the value.
2. `match_memory()` returned zero rows for the AI engine, because the service
   role has no `auth.uid()` and the membership check failed. Fixed by
   migration 002.
3. On a run, `degraded_agents` gained a memory entry in the response but the
   saved `agent_runs` row was not updated. The row is now patched after the
   run when the list changed.

Not checked here (no Docker daemon, no Tesseract binary, no live Supabase, no
sentence-transformers install in this VM):

- Docker image builds for the services (api, ai-engine, notifier, web,
  including the model pre-download step for ai-engine).
- Full `pip install -r requirements.txt` (torch / sentence-transformers not
  installed here; the API was tested with the core packages plus
  `pypdf`/`pypdfium2`/`pytesseract`/`Pillow`).
- Real OCR of PDF and image files, and the real embedding model output.
- Execution of migration 002 on PostgreSQL (only `pglast` parse here; the
  embedded Postgres harness from Phase 1 was in `/tmp` and the VM was reset).
- Live calls to Supabase, Gemini, Groq, Ollama, Telegram and Gmail.

Review note: the `code-reviewer` subagent is not available in this
environment. A manual review of the Phase 1 and Phase 2 files was done instead.

---

## Next steps (waiting for approval before the rest of Phase 3)

1. On a machine with Docker: `docker compose up --build`, then apply
   `supabase/migrations/001_init.sql`, `002_match_memory_service_role.sql`,
   `003_api_core.sql`, `004_phase3_extraction.sql` and `supabase/seed.sql` to
   a Supabase project.
2. Try the API Core and Phase 3 with the sample PDFs:
   `POST /api/v1/documents/upload` with a Supabase access token, then
   `POST /api/v1/documents/{id}/extract`. Check the structured document,
   classified `lab_results` rows (`confirmed_by_user=false`), medicine rows
   and the document status (`extracted` or `needs_confirmation`).
3. Try the AI engine endpoints with the sample reports:
   `POST /api/v1/documents/ingest` (text or base64 file), then
   `POST /api/v1/memory/search`, and `POST /api/v1/runs`.
4. Remaining Phase 3 work: medication, vitals, nutrition and mental health
   agents, causal analysis, and live LLM verification.
