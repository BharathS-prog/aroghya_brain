# Arogya Brain — Progress

Last updated: 2026-12-19

## Important note on the specification source

The original `knowledge.md` Sections 4–13 never reached this workspace. Only
Sections 1–3.1 were available (vision, free stack, and `ArogyaGraphState`).
The user approved building Phase 1 from that partial text plus standard best
practice.

**The Section 4 table design and the Section 11 phase plan below are therefore
design decisions made here, not the original document's content.** If the full
`knowledge.md` is provided later, compare it with this file and reconcile any
differences before Phase 2.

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

Status: all deliverables built and validated. Phase 2 has not started.

### Completed tasks

- [x] Root Git repository inside `arogya-brain/`.
- [x] Monorepo folders: `services/ai-engine`, `services/notifier`, `apps/web`,
      `supabase/`, `samples/`.
- [x] `services/ai-engine`: FastAPI app, Pydantic `ArogyaGraphState`, LangGraph
      supervisor skeleton, LLM fallback chain, `requirements.txt`, `Dockerfile`.
- [x] `services/notifier`: Express + TypeScript service with `/health`,
      `/api/v1/channels`, `/api/v1/notify` (Telegram and Gmail SMTP),
      `package.json`, `package-lock.json`, `Dockerfile`.
- [x] `apps/web`: React 18 + Vite + TypeScript + Tailwind CSS dashboard shell
      showing the demo family and live service health, `Dockerfile`.
- [x] `supabase/migrations/001_init.sql`: 11 tables, `pgvector`, helper
      functions, updated_at triggers, strict RLS, grants, `match_memory` RPC.
- [x] `supabase/seed.sql`: synthetic Tamil Nadu family (Appa, Amma, Paatti,
      Arjun) with documents, results, vitals, medicines, reminders,
      notifications, chat, one agent run and memory rows.
- [x] `samples/`: 3 synthetic reports (`appa_blood_report.txt`,
      `amma_thyroid_report.txt`, `paatti_prescription.txt`).
- [x] Root `docker-compose.yml`, `.env.example`, `.gitignore`.
- [x] `PROGRESS.md`.

### Folder layout

```
arogya-brain/
├── .env.example
├── .gitignore
├── docker-compose.yml
├── PROGRESS.md
├── samples/
│   ├── appa_blood_report.txt
│   ├── amma_thyroid_report.txt
│   └── paatti_prescription.txt
├── supabase/
│   ├── migrations/001_init.sql
│   └── seed.sql
├── services/
│   ├── ai-engine/     (app/, requirements.txt, Dockerfile)
│   └── notifier/      (src/, package.json, tsconfig.json, Dockerfile)
└── apps/
    └── web/           (src/, index.html, vite/tailwind config, Dockerfile)
```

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
- `match_memory()` is `SECURITY INVOKER` and also checks membership.

### 2. Phase plan (substitute for Section 11)

| Phase | Scope | Status |
|-------|-------|--------|
| 1 | Foundation, monorepo scaffold, Supabase schema with RLS and seed data | Done |
| 2 | AI engine core: OCR ingestion, local embeddings, Supabase persistence, memory write/search | Not started |
| 3 | Specialist agents (lab, medication, vitals, nutrition, mental health) and causal analysis | Not started |
| 4 | Debate council, adversarial rounds, mandatory safety critic, confidence scoring | Not started |
| 5 | Foresight what-if simulator and Digital Twin snapshot API | Not started |
| 6 | Notifier: reminder scheduler, Telegram/email delivery, wearable webhooks | Not started |
| 7 | Web dashboard: auth, real family data, upload, twin views with Recharts | Not started |
| 8 | Live agent debate viewer (SSE), Tamil/English voice in and out | Not started |
| 9 | End-to-end demo with the seed family and the three sample reports | Not started |
| 10 | Hardening: tests, rate limits, observability, deployment guide | Not started |

### 3. Other decisions

- **Auth in the database:** helpers live in `public` and are defined after the
  tables, because `LANGUAGE sql` validates its body at creation time.
- **LLM calls:** plain `httpx` REST calls (no vendor SDKs) to keep the image
  small and the fallback chain easy to test.
- **No LLM configured:** the graph still returns a safe, disclaimer-carrying
  plan, marks `health_summary_llm` as degraded, and lowers confidence.
- **Emergency guard:** deterministic red-flag patterns (chest pain, breathing
  difficulty, stroke signs, self-harm, seizures, heavy bleeding, loss of
  consciousness) bypass the LLM and return a 108/112 emergency message with
  confidence 95. Confidence for normal answers is capped at 85.
- **Seed embeddings:** `memory_embeddings.embedding` is left `NULL` on purpose;
  real 384-dim vectors are written at runtime in Phase 2.
- **Demo login:** seed creates `demo@arogyabrain.local` with password
  `ChangeMe-Demo1!` only when the Supabase `auth` schema exists. This is a
  synthetic demo credential and must be changed or removed before any real
  deployment.
- **Web container:** Phase 1 runs the Vite dev server in the `web` container for
  local development; a static production build can replace it in Phase 10.

---

## Assumptions

- Supabase provides the `anon`, `authenticated`, `service_role` roles and the
  `auth` schema with `auth.uid()`; `extensions` schema holds `pgvector` and
  `pgcrypto`.
- The three sample reports are plain text (matching `samples/*.txt`); PDF/image
  OCR is Phase 2.
- The demo family members use the nicknames Appa (father), Amma (mother),
  Paatti (grandmother) and Arjun (son).
- Ports: ai-engine 8000, notifier 4000, web 5173.

---

## Validation performed (2026-12-19)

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

Bugs found and fixed during validation:

1. Emergency inputs skipped the node that builds the emergency plan. Routing
   now sends emergency cases to `safety_critic`.
2. RLS helper functions were defined before `family_members` existed. They now
   come after the tables.
3. `supabase_service_role_key` setting name did not match the env var name in
   `.env.example` and `docker-compose.yml`. Fixed.

Not checked here (no Docker daemon in this environment):

- Docker image builds for the three services.
- Full `pip install -r requirements.txt` (heavy ML packages such as
  `sentence-transformers`/torch were not installed; the API and graph were
  tested with the core runtime packages).
- Live calls to Supabase, Gemini, Groq, Ollama, Telegram and Gmail.

Review note: the `code-reviewer` subagent is not available in this
environment. A manual review of all Phase 1 files was done instead.

---

## Next steps (waiting for approval before Phase 2)

1. Run `docker compose up --build` on a machine with Docker to confirm the three
   images build and start.
2. Apply `supabase/migrations/001_init.sql` and `supabase/seed.sql` to a
   Supabase project and sign in as the demo user.
3. Phase 2: OCR ingestion, embedding generation, Supabase persistence in the
   AI engine, and memory write/search endpoints.
