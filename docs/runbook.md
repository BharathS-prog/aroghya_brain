# Pilot Operations Runbook (Phase 8)

Version: 2026-12-22
Scope: OTP sign-up onboarding, plans and Razorpay test-mode payments, WhatsApp Business Cloud API (flagged), email/WhatsApp reminders, feedback and admin metrics, support and safety, status page.

## 1. Status page and health

- Public status page: web route `/status`. It reads `GET /api/health` every 30 seconds and shows operational or unavailable. It shows only configuration booleans and version, never secrets or health data.
- Health endpoint: `GET /api/health`. Expect HTTP 200 and `"status":"ok"`.
- Alert on 2 consecutive health failures, repeated container restarts, or 5xx spikes.
- Emergency numbers shown on the page and in the UI footer: 108 or 112 in India.

## 2. First pilot setup

1. Apply migrations `001_init.sql` through `010_signup_otp.sql` in order. Migration 009 seeds the three plans: `free_pilot` (free, 5 members, 20 uploads per month), `family_monthly` (₹299, 10 members, 200 uploads per month), `family_yearly` (₹2999, same limits). Migration 010 creates the sign-up OTP table.
2. Set server environment variables (never commit secrets):
   - `SUPPORT_EMAIL`, `ADMIN_EMAILS` (comma-separated emails allowed to read `/api/v1/admin/metrics` and run reminders) and optional `ADMIN_USER_IDS`.
   - `PUBLIC_BASE_URL` and `WEB_APP_BASE_URL` (used for WhatsApp short links and emergency links).
   - Razorpay test mode only: `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `RAZORPAY_TEST_MODE=true`, `RAZORPAY_MONTHLY_PLAN_ID`, `RAZORPAY_YEARLY_PLAN_ID`. Set `RAZORPAY_TEST_MODE=false` blocks all payment creation with 503.
   - WhatsApp (optional, default off): `WHATSAPP_UPLOAD_ENABLED=false`, `WHATSAPP_REMINDERS_ENABLED=false`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET`, `WHATSAPP_WEBHOOK_VERIFY_TOKEN`.
   - SMTP for reminder email: `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `SMTP_FROM`.
   - Sign-up OTP: `BREVO_API_KEY`, `BREVO_SENDER_EMAIL` (Brevo free plan, 300 emails/day with no end date). SMS is off by default (`SMS_OTP_REQUIRED=false`), so Twilio keys are optional. Set `SMS_OTP_REQUIRED=true` and add `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_VERIFY_SERVICE_SID` (Twilio Verify trial for testing, paid account for permanent use) to also send and check the SMS code. Optional: `BREVO_SENDER_NAME`, `SIGNUP_OTP_TTL_MINUTES`, `SIGNUP_OTP_RESEND_SECONDS`, `SIGNUP_OTP_MAX_ATTEMPTS`. See section 2.1 for exact steps and where to save each key.
   - Web build: `VITE_SUPPORT_EMAIL` (defaults to `support@arogyabrain.local`).
3. Sign-up flow: the user enters email, mobile number and a password, then receives a 6-digit code by email. By default the API sends and checks only this email code, and saves the mobile number on the account. With `SMS_OTP_REQUIRED=true`, the API also sends and checks a second code by SMS. New accounts start on the free pilot plan. Old invite-code redemption stays in the API for existing pilot accounts, but the sign-up page does not ask for a code.
4. Twilio Verify trial sends SMS only to verified recipient numbers (up to 5 on the trial account) and expires after 30 days. Add a paid Twilio account or an Indian SMS provider before opening sign-up to all users.

### 2.1 Sign-up OTP provider setup (email and mobile)

Keys needed: `BREVO_API_KEY`, `BREVO_SENDER_EMAIL`. For SMS only (`SMS_OTP_REQUIRED=true`): `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_VERIFY_SERVICE_SID`. Optional: `BREVO_SENDER_NAME` (default `Arogya Brain`).

Save the keys in Freebuff: open **Settings → Project settings → Secrets**, and add each name and value. For a local API, put the same names in `apps/api/.env`. For Render, add them in the API service under **Environment**, then redeploy. Never paste a key in a chat, a file in git or a commit.

**Brevo email OTP (free plan, no end date, 300 emails/day):**

1. Create a free account at `https://www.brevo.com` and confirm the sign-up email.
2. Open **Senders, Domains & Dedicated IPs → Senders** and click **Add a Sender**. Use name `Arogya Brain` and an email you control. For testing you can use `vells0659@gmail.com`. Confirm the verification code sent to that sender address. For better delivery, authenticate your own domain under **Domains**.
3. Open `https://app.brevo.com/settings/keys/api`, click **Generate a new API key**, name it `Arogya Brain API`, and copy it once. This value is `BREVO_API_KEY`.
4. Set `BREVO_SENDER_EMAIL` to the verified sender address. It must match the verified sender.

**Twilio Verify mobile OTP (trial for testing, paid for permanent use):**

1. Create an account at `https://www.twilio.com/try-twilio` and confirm your email and phone.
2. In the Twilio Console, open **Account → API keys & tokens** and copy **Account SID** (`AC...`) and **Auth Token**. These are `TWILIO_ACCOUNT_SID` and `TWILIO_AUTH_TOKEN`.
3. Open `https://console.twilio.com/us1/develop/verify/services`, click **Create new**, name it `Arogya Brain`, keep SMS code length 6, and save. Copy the **Service SID** (`VA...`). This is `TWILIO_VERIFY_SERVICE_SID`.
4. On a trial account, open **Verify → Try out Verify** and add the test recipient number `+916379639596`. Enter the code sent to that phone. A trial account allows 5 verified numbers, 40 verification checks, and ends after 30 days.
5. To make mobile verification permanent, upgrade the Twilio account to paid (add a billing card). The same three Twilio values keep working and the 30-day limit and 5-number limit stop. The international route to India needs no DLT registration. Twilio charges about $0.05 per successful verification plus about $0.0832 per SMS to India (about ₹12 per verification at current rates).
6. A lower-cost Indian route needs DLT registration (about ₹5,900 per year) and an Indian SMS provider such as Fast2SMS (about ₹0.25 per SMS). That needs a new sender in the API and is not part of this code yet.

By default, `GET /api/health` shows `signup_otp_configured: true` and `sms_otp_required: false` with the two Brevo keys and the Supabase service role key. The sign-up code step asks for the email code only. With `SMS_OTP_REQUIRED=true` and all five keys set, `sms_otp_required` is true, the code step asks for the email code and the SMS code, and it shows both targets. The resend button stays disabled for 60 seconds after each send.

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
