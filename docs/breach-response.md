# Personal Data Breach Response Plan

Version: 2026-12-22  
Applies to: Arogya Brain API, web app, Supabase project (database, Storage, Auth), Redis rate-limit store, and any enabled LLM provider.

This plan follows the Digital Personal Data Protection Act, 2023 and the DPDP Rules (2025) breach duties. **Any suspected breach of personal data must be assessed immediately and, where a breach is confirmed, the Data Protection Board of India and each affected user must be notified without delay and within 72 hours of becoming aware of the breach**, together with the required description, likely impact, mitigation, and contact details.

## 1. Roles and contacts

Fill these before go-live. Keep the list offline and in the on-call runbook.

| Role | Responsibility | Name | Primary contact | Backup contact |
|------|----------------|------|-----------------|----------------|
| Incident lead | Declares incident, runs response, owns the 72-hour clock | | | |
| Data Protection / Grievance Officer | Board notification, user notice, complaint handling | | | |
| Engineering on-call | Technical containment and evidence | | | |
| Supabase owner | Project access, database/Storage logs, backups | | | |
| Clinical safety lead | Assesses risk to health guidance or records | | | |
| Communications / legal | Reviews notification text and regulator contact | | | |

External reporting channel: Data Protection Board of India portal (check the current URL at `https://www.dpb.gov.in` before use). Do not delay notification to wait for legal review if the 72-hour deadline is close; send facts known at that time and update later.

## 2. Detect

Signals to watch:

- Uptime monitor alert on `GET /api/health` or web `/healthz`.
- Alert on a spike in HTTP 5xx responses, 401/403/429 responses, or unexpected
  `slowapi` storage failures in the JSON logs (fields: `request_id`, `level`,
  `status_code`, `duration_ms`, `logger`).
- Supabase alerts: unusual database or Storage reads/writes, failed RLS
  checks, Auth sign-in anomalies, service-role key use, project paused.
- User, clinician, or researcher report of seeing another family's data.
- Secret scanner (`gitleaks`) finding or reports of a leaked key.
- Lost device/session token, or unauthorized change to a family membership.
- Dependency advisory that affects a deployed package.

Triage within 30 minutes of alert: confirm whether personal data (health
records, names, contact numbers, uploads, tokens) was accessed, altered,
disclosed, or lost. Assign an incident ID and start an incident log with UTC
timestamps and the time the organisation became aware.

## 3. Contain

1. **Stop the exposure**
   - Suspected credential leak: rotate `SUPABASE_SERVICE_ROLE_KEY`,
     `SUPABASE_JWT_SECRET`, LLM API keys, Redis password, and any SMTP/Telegram
     tokens; revoke active Supabase sessions; redeploy with new secrets.
   - Misconfigured access/RLS: disable the affected route or deployment, apply a
     hotfix migration, verify with cross-family 401/403/404 tests, then reopen.
   - Malicious uploaded file or injection report: remove the document row and
     stored object, block the uploader's account, keep a forensic copy only in
     an access-controlled incident folder.
   - Public emergency link leak: revoke the member's links
     (`DELETE .../emergency-summary`), shorten TTL, check
     `emergency_access_logs`, notify the family owner.
   - Compromised host: isolate the container/host, snapshot logs, rebuild from
     the pinned image, rotate all secrets and Supabase credentials.
2. **Preserve evidence**: export JSON logs, Supabase audit/backup metadata,
   access logs, relevant database rows, and the change/incident timeline.
   Never copy health data into chat, tickets, or commit messages.
3. **Protect users**: if a family's data is at risk, have the owner revoke
   emergency links and change passwords; consider temporary suspension of
   affected accounts.
4. **Close the hole**: fix root cause, add a regression test, and redeploy
   through the normal CI gate.

## 4. Assess

Record in the incident log:

- Data categories involved: account email, family/member profiles, uploaded
  reports, extracted lab values, medicines, reminders, emergency summaries and
  access logs, embeddings, consent records.
- Number of users/families and whether children's data may be involved.
- Cause and duration, whether encryption/access controls limited the exposure,
  and likelihood of harm (identity, privacy, health, financial, discrimination).
- Whether external LLM providers were enabled (`ALLOW_EXTERNAL_LLM` should be
  false in production; if true, include the provider in the assessment).
- Whether the incident is notifiable to the Board and affected users. When in
  doubt, notify.

## 5. Notify

### 5.1 Data Protection Board of India

Notify without delay and **no later than 72 hours** from becoming aware of a
confirmed breach (unless the incident is assessed as not likely to cause harm,
record the reasoning and decision-maker). The notice must include, as known:

- Nature, cause, and extent of the breach, and the time it occurred/was detected.
- Categories and approximate number of data principals and records affected.
- Likely consequences and risk of harm.
- Measures taken or proposed to mitigate the breach and prevent recurrence.
- Name, designation, and contact details of the Data Protection Officer /
  Grievance Officer and the incident contact.
- Whether any other regulator, CERT-In, or law-enforcement authority was
  notified and whether CERT-In's 6-hour cyber-incident reporting applies
  (`incident@cert-in.org.in`).

If information is still missing at 72 hours, send an initial notification with
what is known and state that a follow-up will follow. Keep proof of submission.

### 5.2 Affected users

Notify each affected user (email and/or in-app when the service is available)
without delay and within the same 72-hour window where practicable. Use plain
English and Tamil, and include:

- What happened and when.
- What personal data was involved (specific categories, no other users'
  information).
- Likely consequences and what the user should do (for example change
  password, revoke emergency links, watch for fraud).
- What Arogya Brain has done and is doing, including remediation.
- Contact details for the Grievance Officer and how to lodge a complaint with
  the Data Protection Board of India.
- A reminder that Arogya Brain is guidance only and not an emergency service;
  in a medical emergency call 108 or 112.

A template is kept in the incident folder. Do not include third-party personal
data or clinical details beyond the affected user's own record.

### 5.3 Other notifications

- CERT-In (if a cyber incident applies) within 6 hours of noticing.
- Supabase support if the incident involves the platform.
- Enabled LLM provider(s) if health text may have been exposed at the provider.
- Insurer/legal counsel as required.
- If there is a risk to life or immediate safety, advise affected users to
  call emergency services (108/112) and consult their doctor.

## 6. Recover and learn

- Restore from clean backups if data was corrupted or deleted; verify RLS,
  private Storage bucket, signed URL TTL (<= 300 seconds), and the cross-family
  access tests before reopening.
- Confirm containment with logs and metrics; keep elevated monitoring for 14
  days.
- Post-incident review within 5 working days: timeline, root cause, what
  worked, what failed, owner and due date for each action.
- Update this plan, risk register, and `docs/record-of-processing.md`; record
  the incident (affected records, notification evidence, decision) in the
  breach register. Retain records for the period required by law.

## 7. Quick checklist

- [ ] Incident ID and UTC awareness time recorded
- [ ] Containment actions started; secrets rotated if relevant
- [ ] Evidence preserved in access-controlled location
- [ ] Extent and affected users identified
- [ ] 72-hour deadline assigned to incident lead
- [ ] Board notification sent / scheduled before 72 h
- [ ] Affected users notified before 72 h
- [ ] CERT-In / Supabase / provider notifications assessed
- [ ] Root cause fixed and regression test added
- [ ] Post-incident review and record update completed
