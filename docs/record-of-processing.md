# Record of Processing of Personal Data

Version: 2026-12-22  
Applies to: Arogya Brain family health dashboard (API, web app, Supabase project, optional Redis rate-limit store). This is a working record for the controller; fill the bracketed contact fields before launch and review it at least yearly or on any material change.

## 1. Controller and contact

| Item | Detail |
|------|--------|
| Product | Arogya Brain (family health records and guidance) |
| Controller / operating entity | [Legal entity name and address] |
| Data Protection / Grievance Officer | [Name, email, phone, postal address] |
| Hosting region | Supabase project region: [e.g. `ap-south-1` Mumbai]; backup region per Supabase |
| Record owner | [Name / role] |
| Last review | 2026-12-22 |

## 2. Purposes and lawful basis

| Purpose | Data used | Basis under DPDP Act 2023 |
|---------|-----------|---------------------------|
| Account access and family membership | Email, Auth user id, family role, member profile links | Consent; performance of the requested service |
| Storing and reading uploaded reports | PDF/image files, OCR text, file metadata, sha-256 hash | Consent (health data) |
| Extracting lab values and medicines; trend and range comparison | Extracted lab results, reference ranges, medicines, confirmation flags | Consent (health data) |
| Medicine safety notes and generic cost comparison | Active medicines, member age, conditions, recorded allergies, knowledge base notes | Consent (health data) |
| Care plans, follow-up suggestions, reminders | Lab values, medicines, member preferences, language, reminder schedule | Consent (health data) |
| Emergency QR summary (owner-created) | Member name, age, blood group, allergies, conditions, active medicines, emergency contact | Consent; explicit owner action per link, revocable/expiring |
| Consent records and withdrawal | User id, notice version, purpose, grant/withdrawal timestamps | Legal record of consent |
| Security, rate limits, incident response | Request id, IP/user key for rate limit, status logs, emergency access log (IP, user agent, time) | Legitimate use for security / legal obligation |
| Product quality evaluation | Synthetic non-personal reports only (no real user data) | Not personal data |

Arogya Brain does not sell personal data, does not use it for advertising, and
does not make automated decisions with legal effect. Outputs are guidance for
discussion with a doctor, not diagnosis or prescription.

## 3. Categories of data principals and personal data

| Data principal | Data categories |
|----------------|-----------------|
| Registered users | Email, Auth user id, session token (browser session only), family memberships, consent rows |
| Family members (may include children/older adults) | Display name, nickname, relation, date of birth/age, gender, blood group, height/weight, conditions, allergies, family history, preferred language, emergency contact, linked user id |
| Family health record | Uploaded files, OCR text, document metadata, lab results, medicines, vitals, reminders, memory embeddings and text chunks, agent runs, notifications/chat messages, emergency share links and access logs |
| Emergency link viewers | IP address and user-agent recorded on each emergency link access (no login) |

## 4. Recipients and processors

| Recipient / processor | Role | Data | Location / safeguards |
|----------------------|------|------|-----------------------|
| Supabase (database, Storage, Auth) | Hosting processor | All stored health data, Auth identities, files in private `documents` bucket | Project region [fill]; RLS on all family tables; private bucket; signed URLs <= 300 seconds; service-role key server-only |
| Redis (staging/production rate-limit store) | Infrastructure processor | Rate-limit counters keyed by user id or IP; no clinical data | Private network; no public port |
| External LLM provider (Gemini / Groq) | Optional processor, **disabled by default** (`ALLOW_EXTERNAL_LLM=false`) | If enabled: OCR text or prompt context sent for extraction/explanation | Must not be enabled without a signed DPA, consent/notice update, and an assessment; local Ollama is the only default-capable provider |
| Notifier (Telegram / Gmail SMTP, optional legacy service) | Optional processor if configured | Reminder/alert content | [Configure only with approved channels] |
| Hosting / reverse proxy / log drain | Infrastructure processor | JSON request logs (no OCR text, lab values, names, tokens or emergency tokens) | Access-controlled; retention [fill] |
| Clinicians / family members | Users of the service | Data visible to family members per role; clinician review uses synthetic/de-identified KB, not live records | Role model: owner/editor/viewer |

No cross-border transfer occurs outside the chosen Supabase/Redis/hosting
regions except where an external LLM provider is deliberately enabled. Assess
and record any transfer restrictions before enabling one.

## 5. Retention and deletion

| Data | Retention rule |
|------|----------------|
| Account, family profile, records, lab results, medicines, reminders, memories/embeddings | Until the user deletes their account, or the family owner deletes the family; deletion removes rows, stored files and embeddings |
| Raw uploaded files | Kept until deletion by default. A family owner can set `delete_raw_uploads_after_ocr = true`; the API then deletes the stored file after OCR and keeps extracted text/values (`source_file_path = null`) |
| Documents' OCR text and extracted data | Kept with the family record until account/family deletion |
| Emergency summary links | Expire after configured TTL (default 24 hours, max 720 hours); owner can revoke at any time; expired/revoked links return 404 |
| Emergency access logs | Kept with the family record until account/family deletion (needed for access accountability) |
| Consent records | Kept while the account exists; deleted with the account; withdrawal timestamp is kept on the row until deletion |
| Logs | No health data/tokens; operational retention [fill, e.g. 30-90 days] |
| Backups | Supabase backup retention [fill]; backups expire on their schedule; restore tests recorded |

Deletion (DPDP erasure): the API's `DELETE /api/v1/me` removes owned families
and all cascade rows (documents, lab results, medications, reminders, vitals,
notifications, chat messages, agent runs, memory embeddings, emergency links
and access logs), deletes stored files first, deletes the user's consent rows,
removes other-family memberships and member links, then deletes the Supabase
Auth user. The test suite checks that nothing remains for the deleted user and
owned family.

## 6. Security measures

- Supabase Auth JWT verification (HS256 secret or JWKS RS256/ES256); role
  checks on every family route (owner/editor/viewer) with cross-family 401/404
  tests.
- Row Level Security on all family tables and `knowledge_chunks`; private
  `documents` Storage bucket with family-scoped policies; signed URL TTL capped
  at 300 seconds.
- Upload validation: allowed extensions and MIME, real magic-byte check,
  executable signature rejection, image pixel limit, PDF page limit, EXIF/GPS
  metadata stripped by re-encoding images, 10 MB size limit.
- Rate limits on upload, care plan, emergency link creation and public
  emergency reads; Redis storage supported for multiple workers.
- Structured JSON logs with redaction of bearer/JWT tokens, emergency link
  tokens and request paths; no OCR text, lab values or names in logs.
- Secrets only in environment variables; `.env` ignored; gitleaks pre-commit
  and CI scan; `ALLOW_EXTERNAL_LLM=false` by default.
- Emergency links: hashed token storage, expiry, owner revoke, access log,
  rate limit, `X-Robots-Tag: noindex`, `Cache-Control: no-store`,
  `Referrer-Policy: no-referrer`.
- Clinical review register with visible unreviewed notice; diagnostic wording
  guard tests.

## 7. Data principal rights and how they are served

| Right | How |
|-------|-----|
| Notice and consent | Standalone notice `docs/consent-notice.md`; web consent screen; versioned `consents` rows; `GET/POST/DELETE /api/v1/me/consents` |
| Withdraw consent | Settings (and consent screen) withdraw action, or `DELETE /api/v1/me/consents`; stops further app use and signs out; data remains until deletion |
| Access / portability | `GET /api/v1/me/export` downloads JSON of families, records, consents and memories; Settings "Export my data" |
| Correction | Family owners/editors edit member profiles, review and confirm extracted labs/medicines (`PATCH /api/v1/documents/{id}/extraction`), update medicines/reminders; contact Grievance Officer for other corrections |
| Erasure | `DELETE /api/v1/me` / Settings "Delete my account and data"; full row/file/embedding removal |
| Grievance redressal | Contact the Grievance Officer above; escalation to the Data Protection Board of India |

## 8. Breach and review

- Breach response: `docs/breach-response.md` (72-hour Board and user
  notification, contacts, containment, incident register).
- Clinical review: `docs/clinical-review.md`.
- Extraction evaluation: `docs/eval-results.md`.
- Review this record before enabling any new processor, external LLM, region
  change, or feature that processes new data categories.
