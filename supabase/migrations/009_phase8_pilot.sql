-- ============================================================================
-- Arogya Brain - 009_phase8_pilot.sql
-- Phase 8 pilot additions:
--   * plans and invite_codes for the closed pilot
--   * pilot_profiles: onboarding, plan status, GST invoice fields, quiet hours
--   * whatsapp_links (OTP linked phone numbers) and short_links
--   * feedback_events: correction feedback without user/patient identifiers
--   * reminder opt-out columns and reminder_deliveries log
--   * redeem_invite_code RPC with atomic max_uses and expiry checks
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1. Plans
-- ----------------------------------------------------------------------------
create table if not exists public.plans (
  code text primary key,
  name text not null,
  price_inr numeric(10, 2) not null default 0 check (price_inr >= 0),
  billing_period text not null default 'pilot'
    check (billing_period in ('pilot', 'monthly', 'yearly')),
  max_members integer not null default 5 check (max_members > 0),
  max_uploads_per_month integer not null default 20 check (max_uploads_per_month > 0),
  razorpay_plan_id text,
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

drop trigger if exists set_plans_updated_at on public.plans;
create trigger set_plans_updated_at
  before update on public.plans
  for each row execute function public.set_updated_at();

insert into public.plans
  (code, name, price_inr, billing_period, max_members, max_uploads_per_month, is_active)
values
  ('free_pilot', 'Free pilot', 0, 'pilot', 5, 20, true),
  ('family_monthly', 'Family monthly', 299, 'monthly', 10, 200, true),
  ('family_yearly', 'Family yearly', 2999, 'yearly', 10, 200, true)
on conflict (code) do nothing;

alter table public.plans enable row level security;

drop policy if exists plans_select_authenticated on public.plans;
create policy plans_select_authenticated on public.plans
  for select to authenticated
  using (is_active = true);

revoke all on table public.plans from public, anon, authenticated;
grant select on table public.plans to authenticated;
grant all on table public.plans to service_role;

-- ----------------------------------------------------------------------------
-- 2. Invite codes
-- ----------------------------------------------------------------------------
create table if not exists public.invite_codes (
  id uuid primary key default gen_random_uuid(),
  code text not null unique check (char_length(trim(code)) >= 3),
  max_uses integer not null check (max_uses > 0),
  uses integer not null default 0 check (uses >= 0),
  expires_at timestamptz,
  plan_code text not null default 'free_pilot' references public.plans(code),
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint invite_codes_uses_within_limit check (uses <= max_uses)
);

drop trigger if exists set_invite_codes_updated_at on public.invite_codes;
create trigger set_invite_codes_updated_at
  before update on public.invite_codes
  for each row execute function public.set_updated_at();

-- No direct table access for users. Redemption goes through the RPC below.
alter table public.invite_codes enable row level security;
revoke all on table public.invite_codes from public, anon, authenticated;
grant all on table public.invite_codes to service_role;

-- ----------------------------------------------------------------------------
-- 3. Pilot profiles
-- ----------------------------------------------------------------------------
create table if not exists public.pilot_profiles (
  user_id uuid primary key references auth.users(id) on delete cascade,
  email text,
  plan_code text not null default 'free_pilot' references public.plans(code),
  plan_status text not null default 'free_pilot'
    check (plan_status in
      ('free_pilot', 'pending_payment', 'active', 'paused', 'cancelled')),
  onboarding_step integer not null default 0 check (onboarding_step between 0 and 3),
  onboarding_complete boolean not null default false,
  quiet_hours_start text not null default '21:00',
  quiet_hours_end text not null default '08:00',
  email_opt_in boolean not null default true,
  whatsapp_opt_in boolean not null default false,
  gstin text,
  legal_name text,
  billing_address text,
  billing_state text,
  billing_postal_code text,
  razorpay_subscription_id text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint pilot_profiles_quiet_start_format
    check (quiet_hours_start ~ '^([01][0-9]|2[0-3]):[0-5][0-9]$'),
  constraint pilot_profiles_quiet_end_format
    check (quiet_hours_end ~ '^([01][0-9]|2[0-3]):[0-5][0-9]$')
);

create index if not exists pilot_profiles_razorpay_idx
  on public.pilot_profiles (razorpay_subscription_id);

drop trigger if exists set_pilot_profiles_updated_at on public.pilot_profiles;
create trigger set_pilot_profiles_updated_at
  before update on public.pilot_profiles
  for each row execute function public.set_updated_at();

alter table public.pilot_profiles enable row level security;
alter table public.pilot_profiles force row level security;

drop policy if exists pilot_profiles_select_own on public.pilot_profiles;
create policy pilot_profiles_select_own on public.pilot_profiles
  for select to authenticated
  using (user_id = auth.uid());

drop policy if exists pilot_profiles_insert_own on public.pilot_profiles;
create policy pilot_profiles_insert_own on public.pilot_profiles
  for insert to authenticated
  with check (user_id = auth.uid());

drop policy if exists pilot_profiles_update_own on public.pilot_profiles;
create policy pilot_profiles_update_own on public.pilot_profiles
  for update to authenticated
  using (user_id = auth.uid())
  with check (user_id = auth.uid());

-- Users may edit only their own onboarding, reminder and billing fields.
-- plan_code, plan_status and razorpay_subscription_id are written by the
-- server (service role) and are not in these column grants.
revoke all on table public.pilot_profiles from public, anon, authenticated;
grant select on table public.pilot_profiles to authenticated;
grant insert (
  user_id, email, onboarding_step, onboarding_complete,
  quiet_hours_start, quiet_hours_end, email_opt_in, whatsapp_opt_in,
  gstin, legal_name, billing_address, billing_state, billing_postal_code
) on table public.pilot_profiles to authenticated;
grant update (
  onboarding_step, onboarding_complete,
  quiet_hours_start, quiet_hours_end, email_opt_in, whatsapp_opt_in,
  gstin, legal_name, billing_address, billing_state, billing_postal_code
) on table public.pilot_profiles to authenticated;
grant all on table public.pilot_profiles to service_role;

-- ----------------------------------------------------------------------------
-- 4. Invite redemption RPC (atomic uses + expiry checks)
-- ----------------------------------------------------------------------------
create or replace function public.redeem_invite_code(p_code text)
returns jsonb
language plpgsql
security definer
set search_path = public, auth
as $$
declare
  v_user uuid := auth.uid();
  v_code text := upper(trim(coalesce(p_code, '')));
  v_invite public.invite_codes%rowtype;
  v_plan text;
  v_existing uuid;
begin
  if v_user is null then
    return jsonb_build_object(
      'ok', false, 'error', 'not_authenticated',
      'message', 'Sign in to use an invite code.'
    );
  end if;
  if v_code = '' then
    return jsonb_build_object(
      'ok', false, 'error', 'invite_invalid', 'message', 'Enter an invite code.'
    );
  end if;
  select user_id into v_existing from public.pilot_profiles where user_id = v_user;
  if v_existing is not null then
    return jsonb_build_object(
      'ok', false, 'error', 'already_enrolled',
      'message', 'This account already has a pilot plan.'
    );
  end if;
  select * into v_invite
  from public.invite_codes
  where code = v_code
  for update;
  if not found or not v_invite.is_active then
    return jsonb_build_object(
      'ok', false, 'error', 'invite_invalid', 'message', 'This invite code is not valid.'
    );
  end if;
  if v_invite.expires_at is not null and v_invite.expires_at < now() then
    return jsonb_build_object(
      'ok', false, 'error', 'invite_expired', 'message', 'This invite code has expired.'
    );
  end if;
  if v_invite.uses >= v_invite.max_uses then
    return jsonb_build_object(
      'ok', false, 'error', 'invite_used', 'message', 'This invite code has reached its limit.'
    );
  end if;
  v_plan := coalesce(v_invite.plan_code, 'free_pilot');
  update public.invite_codes
  set uses = uses + 1
  where id = v_invite.id;
  insert into public.pilot_profiles (user_id, email, plan_code, plan_status)
  values (
    v_user,
    (select email from auth.users where id = v_user),
    v_plan,
    case when v_plan = 'free_pilot' then 'free_pilot' else 'pending_payment' end
  );
  return jsonb_build_object('ok', true, 'plan_code', v_plan, 'invite_code', v_code);
end;
$$;

revoke all on function public.redeem_invite_code(text) from public, anon, authenticated;
grant execute on function public.redeem_invite_code(text) to authenticated, service_role;

-- ----------------------------------------------------------------------------
-- 5. WhatsApp links, short links and correction feedback
-- ----------------------------------------------------------------------------
create table if not exists public.whatsapp_links (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  family_id uuid not null references public.families(id) on delete cascade,
  member_id uuid not null references public.family_members(id) on delete cascade,
  phone text not null check (char_length(phone) between 8 and 16),
  otp_hash text,
  otp_expires_at timestamptz,
  otp_attempts integer not null default 0 check (otp_attempts >= 0),
  verified_at timestamptz,
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create unique index if not exists whatsapp_links_phone_unique
  on public.whatsapp_links (phone);

drop trigger if exists set_whatsapp_links_updated_at on public.whatsapp_links;
create trigger set_whatsapp_links_updated_at
  before update on public.whatsapp_links
  for each row execute function public.set_updated_at();

alter table public.whatsapp_links enable row level security;
alter table public.whatsapp_links force row level security;

drop policy if exists whatsapp_links_select_own on public.whatsapp_links;
create policy whatsapp_links_select_own on public.whatsapp_links
  for select to authenticated
  using (user_id = auth.uid());

drop policy if exists whatsapp_links_insert_own on public.whatsapp_links;
drop policy if exists whatsapp_links_update_own on public.whatsapp_links;

-- OTP rows are created and verified by the API with the service role, so
-- users cannot set verified_at directly. Users may list and delete (unlink)
-- only their own links.
drop policy if exists whatsapp_links_delete_own on public.whatsapp_links;
create policy whatsapp_links_delete_own on public.whatsapp_links
  for delete to authenticated
  using (user_id = auth.uid());

revoke all on table public.whatsapp_links from public, anon, authenticated;
grant select, delete on table public.whatsapp_links to authenticated;
grant all on table public.whatsapp_links to service_role;

create table if not exists public.short_links (
  code text primary key check (char_length(code) between 4 and 32),
  target_url text not null,
  expires_at timestamptz,
  created_at timestamptz not null default now()
);

create index if not exists short_links_expires_idx on public.short_links (expires_at);

alter table public.short_links enable row level security;
revoke all on table public.short_links from public, anon, authenticated;
grant all on table public.short_links to service_role;

create table if not exists public.feedback_events (
  id uuid primary key default gen_random_uuid(),
  target_type text not null check (target_type in
    ('lab_value', 'lab_flag', 'medicine', 'finding')),
  field text not null default 'value' check (field in
    ('value', 'flag', 'name', 'dosage', 'frequency')),
  is_correct boolean not null,
  corrected_value text check (char_length(corrected_value) <= 200),
  created_at timestamptz not null default now()
);

comment on table public.feedback_events is
  'Correction feedback only. Deliberately has no user, family, member or document ids.';
comment on column public.feedback_events.corrected_value is
  'The user-supplied correction text. Do not add personal identifiers here.';

alter table public.feedback_events enable row level security;
alter table public.feedback_events force row level security;

drop policy if exists feedback_events_insert_authenticated on public.feedback_events;
create policy feedback_events_insert_authenticated on public.feedback_events
  for insert to authenticated
  with check (true);

revoke all on table public.feedback_events from public, anon, authenticated;
grant insert on table public.feedback_events to authenticated;
grant all on table public.feedback_events to service_role;

-- ----------------------------------------------------------------------------
-- 6. Reminder opt-out and delivery log
-- ----------------------------------------------------------------------------
alter table public.reminders
  add column if not exists opted_out boolean not null default false;
alter table public.reminders
  add column if not exists last_delivered_at timestamptz;

create table if not exists public.reminder_deliveries (
  id uuid primary key default gen_random_uuid(),
  reminder_id uuid references public.reminders(id) on delete cascade,
  family_id uuid references public.families(id) on delete cascade,
  member_id uuid,
  channel text not null check (channel in ('email', 'whatsapp')),
  status text not null check (status in ('sent', 'failed')),
  sent_at timestamptz not null default now(),
  created_at timestamptz not null default now()
);

create index if not exists reminder_deliveries_reminder_idx
  on public.reminder_deliveries (reminder_id, sent_at desc);

alter table public.reminder_deliveries enable row level security;

drop policy if exists reminder_deliveries_select_family on public.reminder_deliveries;
create policy reminder_deliveries_select_family on public.reminder_deliveries
  for select to authenticated
  using (family_id is not null and public.is_family_member(family_id));

revoke all on table public.reminder_deliveries from public, anon, authenticated;
grant select on table public.reminder_deliveries to authenticated;
grant all on table public.reminder_deliveries to service_role;
