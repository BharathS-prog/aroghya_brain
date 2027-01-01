-- ============================================================================
-- Arogya Brain - 010_signup_otp.sql
-- Sign-up verification for email and mobile number.
--
-- One row holds one short-lived sign-up attempt. The API writes and reads
-- these rows with the service role only. The email code is stored as a hash,
-- never in clear text. The mobile code is checked by Twilio Verify.
-- ============================================================================

create table if not exists public.signup_verifications (
  id uuid primary key default gen_random_uuid(),
  email text not null check (char_length(email) between 3 and 254),
  phone text not null check (char_length(phone) between 8 and 16),
  email_otp_hash text,
  email_otp_expires_at timestamptz not null,
  email_otp_attempts integer not null default 0 check (email_otp_attempts >= 0),
  phone_otp_attempts integer not null default 0 check (phone_otp_attempts >= 0),
  phone_verified_at timestamptz,
  consumed_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists signup_verifications_email_idx
  on public.signup_verifications (email, created_at desc);

create index if not exists signup_verifications_phone_idx
  on public.signup_verifications (phone, created_at desc);

drop trigger if exists set_signup_verifications_updated_at
  on public.signup_verifications;
create trigger set_signup_verifications_updated_at
  before update on public.signup_verifications
  for each row execute function public.set_updated_at();

-- Only the API service role may touch sign-up attempts. No user token is
-- signed in yet, and the rows contain pending verification data.
alter table public.signup_verifications enable row level security;
alter table public.signup_verifications force row level security;

revoke all on table public.signup_verifications from public, anon, authenticated;
grant all on table public.signup_verifications to service_role;

comment on table public.signup_verifications is
  'Short-lived sign-up OTP attempts. Access is limited to the API service role.';
