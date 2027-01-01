# Deployment and Operations Guide

Version: 2026-12-22  
Covers: API (`apps/api`), web (`apps/web`), staging Compose, production Supabase, CI, backups, monitoring.

## 1. Environments and Supabase projects

Use **separate Supabase projects** for staging and production. Never point staging at the production project.

| Item | Staging | Production |
|------|---------|------------|
| Supabase project | `arogya-staging` (dedicated) | `arogya-production` (dedicated) |
| Region | `ap-south-1` (Mumbai) where available | `ap-south-1` (Mumbai); choose the nearest approved region if unavailable and record it in `docs/record-of-processing.md` |
| Data | Synthetic sample only; `supabase/seed.sql` allowed | No seed data; create the real first owner through Supabase Auth and a guarded bootstrap step |
| Migrations | Apply all migrations on every deploy | Apply migrations after review and a backup |
| Storage | Private `documents` bucket (created by migration 003) | Private `documents` bucket; verify "Public bucket" is OFF |
| Auth | Email/password; redirect URLs for staging web | Email/password with email confirmation; redirect URLs for production web only; enable leaked-password protection |
| Secrets | Separate staging keys | Production keys only; rotate on suspicion |
| LLM | `ALLOW_EXTERNAL_LLM=false` | `ALLOW_EXTERNAL_LLM=false` unless a signed DPA + notice update + privacy assessment exist |
| Backups | Optional | Required (see below) |

Steps per project:

1. Create the project in the chosen region and save the project URL, anon key, service-role key, and JWT secret (or use JWKS verification with the legacy secret empty).
2. Apply migrations in order with the Supabase CLI or SQL editor:
   `001_init.sql` through `010_signup_otp.sql`. Check each file's statement count / parse before running. Migration 009 seeds the pilot plans and creates pilot profiles, WhatsApp links, short links, feedback events and reminder delivery tables. Migration 010 creates the sign-up OTP table.
3. Confirm RLS is enabled and forced on every family table, `knowledge_chunks` and `consents`. Confirm `emergency_share_links` has owner-only insert/update and no delete grant to authenticated.
4. Confirm the `documents` bucket exists and is private.
5. In staging only, run `supabase/seed.sql`; create the demo user in Auth if you need the full demo family.
6. Run `python scripts/ingest_kb.py` from `apps/api` with `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` in the server environment only (it re-ingests `data/kb` and stores `reviewed_by/reviewed_at`).
7. Set Auth redirect URLs to the staging/production web origin. Add the web origin to `CORS_ORIGINS` on the API.

## 2. Secrets and environment

All secrets are environment variables only. No secret is ever committed; `.env*` is git-ignored except `.env.example` (placeholders only). Use a secret manager or host secret store in production.

Required API variables (see `.env.example` for the full list):

- `APP_ENV=production`, `LOG_LEVEL=INFO`
- `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_JWT_SECRET` (or leave empty for JWKS), `SUPABASE_JWT_AUDIENCE=authenticated`
- `SUPABASE_SERVICE_ROLE_KEY` (server only; needed for account deletion and KB ingestion; never sent to the browser)
- `DOCUMENTS_BUCKET=documents`, `SIGNED_URL_TTL_SECONDS=300` (capped at 300 in code)
- `MAX_UPLOAD_BYTES=10000000`, `MAX_IMAGE_PIXELS=25000000`, `MAX_PDF_PAGES=20`
- `UPLOAD_RATE_LIMIT=20/hour`, `CARE_PLAN_RATE_LIMIT=30/hour`, `EMERGENCY_RATE_LIMIT=10/hour`, `EMERGENCY_PUBLIC_RATE_LIMIT=60/minute`
- `RATE_LIMIT_STORAGE_URI=redis://redis:6379/0` when running more than one API worker
- `ALLOW_EXTERNAL_LLM=false`
- `CONSENT_NOTICE_VERSION=2026-12-22`
- `CORS_ORIGINS=https://your-web-origin`, `PUBLIC_BASE_URL=https://api.your-domain`, `WEB_APP_BASE_URL=https://your-web-origin`
- Phase 8 pilot: `SUPPORT_EMAIL`, `ADMIN_EMAILS` / `ADMIN_USER_IDS` (admin metrics and reminder run only)
- Phase 8 payments (test mode only): `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `RAZORPAY_TEST_MODE=true`, `RAZORPAY_MONTHLY_PLAN_ID`, `RAZORPAY_YEARLY_PLAN_ID` (or set `razorpay_plan_id` on the `plans` rows). Live mode is blocked with 503.
- Phase 8 WhatsApp (optional, default off): `WHATSAPP_UPLOAD_ENABLED=false`, `WHATSAPP_REMINDERS_ENABLED=false`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET`, `WHATSAPP_WEBHOOK_VERIFY_TOKEN`, `WHATSAPP_API_BASE`
- Phase 8 reminder email: `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `SMTP_FROM`
- Sign-up OTP (permanent): `BREVO_API_KEY`, `BREVO_SENDER_EMAIL` (Brevo free plan, 300 emails/day with no end date). SMS is optional and off by default (`SMS_OTP_REQUIRED=false`); set `SMS_OTP_REQUIRED=true` and add `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_VERIFY_SERVICE_SID` (Twilio Verify; trial for testing, paid account for permanent use) to also send and check the SMS code. Optional `BREVO_SENDER_NAME`, `SIGNUP_OTP_TTL_MINUTES`, `SIGNUP_OTP_RESEND_SECONDS`, `SIGNUP_OTP_MAX_ATTEMPTS`. Exact steps to create each key are in `docs/runbook.md` section 2.1.
- Phase 8 reminder quiet hours: `REMINDER_TIMEZONE` (IANA name, default `Asia/Kolkata`)
- See `docs/runbook.md` for pilot setup, sign-up OTP setup, webhook setup, quiet hours and support steps.

Web build variables (baked at build time by Vite; anon key only, never the service-role key):

- `VITE_API_URL`
- `VITE_SUPABASE_URL`
- `VITE_SUPABASE_ANON_KEY`
- `VITE_SUPPORT_EMAIL` (shown on the support page; defaults to `support@arogyabrain.local`)

Keep `.env.staging` / `.env.production` on the deploy host only. Run `pre-commit install` so `gitleaks` scans staged changes before every commit; CI runs the same scan.

## 3. Containers and staging Compose

- `apps/api/Dockerfile`: `python:3.12-slim` with Tesseract English+Tamil and poppler, non-root user `arogya`, e5 embedding model pre-downloaded during build, healthcheck on `/api/health`.
- `apps/web/Dockerfile`: multi-stage (Node build -> `nginxinc/nginx-unprivileged` non-root on port 8080). The `dev` stage keeps the old Vite dev server for `docker-compose.yml`. Production nginx config adds security headers, SPA fallback, `/healthz` and long-lived caching for hashed assets.
- `docker-compose.staging.yml`: API (2 workers, non-root, Redis storage, no source bind mounts), web (production nginx), Redis (private network only, no external port). Staging is a single-host Compose deployment behind a TLS reverse proxy/load balancer.

Deploy staging:

```bash
cp .env.example .env.staging   # fill real staging values on the host
docker compose -f docker-compose.staging.yml --env-file .env.staging build
docker compose -f docker-compose.staging.yml --env-file .env.staging up -d
curl -fsS http://127.0.0.1:8001/api/health
curl -fsS http://127.0.0.1:8080/healthz
```

The health check verifies the API event loop and reports `supabase_configured`, `external_llm_allowed`, `rate_limit_storage` and `llm_chain` (should not contain `gemini`/`groq` when external LLM is off).

For production beyond a single host, run the same pinned images on a managed container service; terminate TLS at the load balancer and set `CORS_ORIGINS` and `PUBLIC_BASE_URL` to HTTPS origins.

## 4. Backups, restore and rollback

- Enable **daily automatic backups** and **Point-in-Time Recovery (PITR)** on the production Supabase project (paid plan feature); record the backup region and retention period in `docs/record-of-processing.md`.
- Before every production migration, take a manual backup or confirm a recent PITR restore point.
- Test a restore into a separate scratch project at least once per quarter; record date, backup used, RTO/RPO and result. Staging restore drills use synthetic data only.
- Storage objects are covered by Supabase Storage backups/versioning if enabled; otherwise keep a scheduled copy of the private bucket in an access-controlled bucket with encryption and retention. Do not copy production health files to a developer machine.
- Rollback: deploy the previous pinned image tags; for database changes prefer forward-fix migrations (avoid destructive down-migrations). Never re-run seed files in production.
- Log and metric data retention: set log drain retention (for example 30-90 days); logs contain request IDs and status codes, never OCR text, lab values, names, tokens or emergency tokens.

## 5. Monitoring and alerts

1. **Structured logs**: the API writes single-line JSON to stdout with `timestamp`, `level`, `logger`, `message`, `request_id`, `method`, `path` (emergency tokens masked), `status_code`, `duration_ms`. Ship to the host log drain. Request IDs match `X-Request-ID` and error `request_id`.
2. **Error alerts**: alert when 5xx responses exceed a small threshold in 5 minutes, when `level=ERROR` or `CRITICAL` appears, when the API container restarts repeatedly, or when Redis rate-limit storage is unavailable (API falls back to memory and logs a warning; multi-worker deployments should treat this as degraded).
3. **Uptime check**: external synthetic monitor every 60 seconds:
   - `GET https://api.<domain>/api/health` expecting HTTP 200 and `"status":"ok"`; alert after 2 consecutive failures.
   - `GET https://<web-domain>/healthz` expecting HTTP 200.
   - Optionally a low-rate synthetic emergency-link smoke test in staging only (never log the link token).
4. **Supabase alerts**: project health, database CPU/connections/disk, Storage usage, Auth error spikes, RLS/API errors, paused project, backup failures.
5. **Security alerts**: CI gitleaks failure, `pip-audit` / `npm audit` high/critical findings, unusual 401/403/429 spikes, public emergency link access spikes (rate limit 60/minute by default).
6. **Container health**: Compose/Docker healthchecks for API (`/api/health`), web (`/healthz`) and Redis (`redis-cli ping`); restart policy `unless-stopped`.
7. **Runbooks**: on-call follows `docs/breach-response.md` for suspected data exposure. Health check must not expose secrets: it lists configuration booleans only.

## 6. CI/CD

Workflow: `.github/workflows/ci.yml`

- **api**: Python 3.12; install project with dev tools; `black --check .`, `ruff check .`, `pytest -q`; `pip-audit` on the installed environment (fails on known vulnerabilities). One advisory is currently ignored because no patched release exists: `CVE-2026-137940` (Pillow 13.0.0 is the latest release as of 2026-12-22). Remove the ignore as soon as a fix ships.
- **web**: Node 20; `npm ci`; `npm audit --audit-level=high`; `npm run typecheck`; `npm run lint`; `npm test`; `npm run build`.
- **security**: `gitleaks` full-history scan using `.gitleaks.toml`; the same hook runs locally via `.pre-commit-config.yaml`.

CI cannot deploy Supabase migrations without secrets; apply migrations from a controlled operator step or add a protected deploy job with repository secrets (`SUPABASE_ACCESS_TOKEN`, `SUPABASE_DB_PASSWORD`, `SUPABASE_PROJECT_ID`). Never place secrets in workflow files, commit messages or logs.

Pin base images, actions, and dev tool versions when updating; `apps/web/package-lock.json` pins the web dependency tree. Python direct dependencies have bounded ranges in `apps/api/pyproject.toml`; regenerate and commit a lockfile if you add one.

## 7. Post-deploy checklist

- [ ] Separate Supabase project confirmed; migrations 001-010 applied; RLS verified
- [ ] Pilot plans seeded; Brevo keys set and `/api/health` shows `signup_otp_configured: true`; if `SMS_OTP_REQUIRED=true`, Twilio Verify keys are set, the account is upgraded (or trial test numbers are verified) for permanent mobile OTP, and `/api/health` shows `sms_otp_required: true`; admin emails/user ids set
- [ ] Razorpay test-mode plan ids and webhook configured (`/api/v1/webhooks/razorpay`); test webhook accepted and bad signature rejected
- [ ] WhatsApp flags intentionally off or configured with verified templates and webhook signature secret
- [ ] SMTP reminder sender configured; `REMINDER_TIMEZONE` set; quiet hours and per-reminder opt-out checked
- [ ] Support email set; `/support` and `/status` pages reachable; `/admin/metrics` shows 403 for non-admins and no health content
- [ ] `documents` bucket private; signed URL TTL test returns 300 seconds
- [ ] `ALLOW_EXTERNAL_LLM=false`; `/api/health` shows `external_llm_allowed: false` and `rate_limit_storage: "redis"` (multi-worker)
- [ ] `RATE_LIMIT_STORAGE_URI` set and Redis not publicly exposed
- [ ] `CONSENT_NOTICE_VERSION` matches `docs/consent-notice.md`
- [ ] KB ingested; `docs/clinical-review.md` approvals tracked; unreviewed notice visible until reviewed
- [ ] Staging verified: login, consent grant/withdraw, upload, review, trends, care plan, medicine safety, emergency link headers (`X-Robots-Tag: noindex`), export, delete account
- [ ] Production backups + PITR enabled and a restore drill is scheduled
- [ ] Uptime monitor on `/api/health` and web `/healthz`; error alerts configured
- [ ] Logs checked for absence of OCR text, lab values, names, tokens and emergency tokens
- [ ] Breach response contacts filled in `docs/breach-response.md`; record of processing updated
