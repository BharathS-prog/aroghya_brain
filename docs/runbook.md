# Pilot Operations Runbook (Phase 8)

Version: 2026-12-22
Scope: invite-code pilot onboarding, plans and Razorpay test-mode payments, WhatsApp Business Cloud API (flagged), email/WhatsApp reminders, feedback and admin metrics, support and safety, status page.

## 1. Status page and health

- Public status page: web route `/status`. It reads `GET /api/health` every 30 seconds and shows operational or unavailable. It shows only configuration booleans and version, never secrets or health data.
- Health endpoint: `GET /api/health`. Expect HTTP 200 and `"status":"ok"`.
- Alert on 2 consecutive health failures, repeated container restarts, or 5xx spikes.
- Emergency numbers shown on the page and in the UI footer: 108 or 112 in India.

## 2. First pilot setup

1. Apply migrations `001_init.sql` through `009_phase8_pilot.sql` in order. Migration 009 seeds the three plans: `free_pilot` (free, 5 members, 20 uploads per month), `family_monthly` (₹299, 10 members, 200 uploads per month), `family_yearly` (₹2999, same limits).
2. Set server environment variables (never commit secrets):
   - `SUPPORT_EMAIL`, `ADMIN_EMAILS` (comma-separated emails allowed to read `/api/v1/admin/metrics` and run reminders) and optional `ADMIN_USER_IDS`.
   - `PUBLIC_BASE_URL` and `WEB_APP_BASE_URL` (used for WhatsApp short links and emergency links).
   - Razorpay test mode only: `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `RAZORPAY_TEST_MODE=true`, `RAZORPAY_MONTHLY_PLAN_ID`, `RAZORPAY_YEARLY_PLAN_ID`. Set `RAZORPAY_TEST_MODE=false` blocks all payment creation with 503.
   - WhatsApp (optional, default off): `WHATSAPP_UPLOAD_ENABLED=false`, `WHATSAPP_REMINDERS_ENABLED=false`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET`, `WHATSAPP_WEBHOOK_VERIFY_TOKEN`.
   - SMTP for reminder email: `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `SMTP_FROM`.
   - Web build: `VITE_SUPPORT_EMAIL` (defaults to `support@arogyabrain.local`).
3. Create invite codes in Supabase (service role or SQL editor):

   ```sql
   insert into public.invite_codes (code, max_uses, expires_at, plan_code)
   values ('PILOT-APPAA', 10, now() + interval '30 days', 'free_pilot');
   ```

   Codes are case-insensitive. Usage increments atomically in the `redeem_invite_code` RPC. Expired, inactive, used-up or already-enrolled accounts get a 422 with a reason.
4. Share the web URL and invite code. Sign-up requires the invite code. A user with email confirmation enabled gets the code applied on first sign-in from the same browser tab.

## 3. Plans and payments (Razorpay test mode)

- Plans endpoint: `GET /api/v1/plans`; profile: `GET /api/v1/me/profile` (shows current plan, status, usage).
- Member limit is enforced on `POST /api/v1/families/{id}/members`; monthly upload limit is enforced on upload and multi-page upload. Both return 403 `PLAN_LIMIT_REACHED` with a `limit` field.
- Before enabling paid plans, set `razorpay_plan_id` on the `plans` rows or set the plan ID env vars, create a Razorpay subscription via `POST /api/v1/me/subscription` (test mode only), and point the Razorpay test webhook to `POST /api/v1/webhooks/razorpay` with events `subscription.activated`, `subscription.charged`, `subscription.cancelled`, `subscription.paused`, `subscription.resumed`, `subscription.halted`.
- Webhook signature is HMAC-SHA256 of the raw body with `RAZORPAY_WEBHOOK_SECRET` in `X-Razorpay-Signature`. A bad or missing signature returns 401 `INVALID_SIGNATURE` and never changes the plan.
- GST fields (GSTIN, legal name, billing address, state, postal code) are stored on `pilot_profiles` via `PATCH /api/v1/me/billing`; no card data is accepted or stored. Extra card fields return 422.
- Paid plan limits apply only while `plan_status` is `active`. A `pending_payment` subscription keeps the free pilot limits. Users cannot write `plan_code` or `plan_status` directly; the API uses the service role for those fields.
- If a plan status looks wrong, check `pilot_profiles.plan_status` and the Razorpay webhook delivery log. Re-deliver the test webhook; do not edit status by hand without a note.

## 4. WhatsApp Cloud API (flag off by default)

- Keep `WHATSAPP_UPLOAD_ENABLED=false` and `WHATSAPP_REMINDERS_ENABLED=false` until Meta business verification, templates (`medicine_reminder`) and a real test number are ready.
- Webhook: `GET /api/v1/webhooks/whatsapp` verifies `hub.verify_token`; `POST` needs `X-Hub-Signature-256: sha256=<hmac>` with `WHATSAPP_APP_SECRET`. Bad signature returns 401. With the flag off, webhooks return 404.
- Number linking: user calls `POST /api/v1/me/whatsapp/otp` with phone and member; a hashed 6-digit OTP is stored for 10 minutes and sent by WhatsApp text. `POST /api/v1/me/whatsapp/verify` checks it; `GET /api/v1/me/whatsapp` lists links; `DELETE /api/v1/me/whatsapp/{id}` unlinks. The OTP hash is never returned.
- Incoming report image: the webhook finds the verified phone link, stores the image in the private `documents` bucket, creates a document for the linked family/member, runs the same OCR/extraction pipeline, creates a short link, and replies with `PUBLIC_BASE_URL/api/v1/public/s/<code>`. The short link is a 302 redirect to the review page with `X-Robots-Tag: noindex`.
- If uploads fail: check the link is verified and active, the media download succeeded, file type/size validation passed, and the user is under the plan upload limit.

## 5. Reminders

- Email delivery uses SMTP; WhatsApp delivery uses template `medicine_reminder` when `WHATSAPP_REMINDERS_ENABLED=true`. Each channel skips users who opted in as disabled at profile level.
- Per-reminder opt-out: checkbox on the care plan page, or `PATCH /api/v1/families/{family}/members/{member}/reminders/{id}` with `{"opted_out": true}`. Opted-out reminders stay in `reminders` and are skipped by delivery; they are not deleted.
- Quiet hours default 21:00–08:00 from the profile (`PATCH /api/v1/me/profile`), checked in `REMINDER_TIMEZONE` (default `Asia/Kolkata`). Delivery during quiet hours is skipped and not queued for later.
- Manual delivery for operations: `POST /api/v1/admin/reminders/run` (admin only) calls the same delivery service; every attempt writes to `reminder_deliveries`.
- If emails do not arrive: verify SMTP credentials and `SMTP_FROM`, and check `reminder_deliveries.status`.

## 6. Feedback, metrics and privacy

- “Was this correct?” buttons on each lab value and flag, plus medicines, post to `POST /api/v1/feedback/correctness`. Only `target_type`, `field`, `is_correct`, `corrected_value`, timestamps and a random row id are stored. There is no user, family, member, document or patient identifier in `feedback_events`. A correction is required when `is_correct=false`.
- Admin metrics page: web route `/admin/metrics`, API `GET /api/v1/admin/metrics` (requires `ADMIN_EMAILS` or `ADMIN_USER_IDS`; others get 403). It returns extraction correction rate, needs_confirmation rate, flag helpfulness, and in-memory error counts per normalized endpoint and status code. It never returns report text, test names, values, names, phone numbers or corrected text.
- Error counts live in API process memory and reset on restart; for multi-worker staging, read metrics per worker log or restart before comparing.
- No third-party analytics or trackers are added to the web app.

## 7. Support and safety

- Every screen footer shows the disclaimer and links to Contact support and Report a wrong result (`/support`). The support page shows the disclaimer and a support email from `VITE_SUPPORT_EMAIL`; report links open the same page with `?report=wrong`.
- Review page has a “Report a wrong result” link and per-value feedback controls.
- Critical lab flags (`critical`, `critical_low`, `critical_high`) show a red banner on the review page with the exact text: “Please contact a doctor or emergency services.” The banner also tells users to call 108 or 112 in an emergency. Do not replace this text with softer wording.
- For a suspected wrong result report: ask for the document id and test name only (not full health details) by email, reproduce in staging with synthetic data, check extraction/flag rules and feedback counts, and record the fix.
- Safety incidents or data exposure: follow `docs/breach-response.md`.

## 8. Validation commands

```bash
# API
cd apps/api
/tmp/ai-venv/bin/black --check . && /tmp/ai-venv/bin/ruff check . && /tmp/ai-venv/bin/pytest -q

# Web
cd apps/web
npm run typecheck && npm run lint && npm test && npm run build
```

Live checks that still need real accounts, Docker or network access are listed in `PROGRESS.md` under Phase 8.
