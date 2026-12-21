-- ============================================================================
-- Arogya Brain - 006_phase5_trends.sql
-- Phase 5 additions:
--   * medications.confirmed_by_user (agent extractions start unconfirmed);
--   * save_document_extraction deletes only rows where confirmed_by_user = false,
--     so user-confirmed rows survive a later re-extraction;
--   * family_members emergency contact columns;
--   * emergency_share_links (hashed, expiring, revocable links) and
--     emergency_access_logs;
--   * get_emergency_summary(): public read-only RPC that logs every access.
-- ============================================================================

alter table public.medications
  add column if not exists confirmed_by_user boolean not null default false;

alter table public.family_members
  add column if not exists emergency_contact_name text;
alter table public.family_members
  add column if not exists emergency_contact_phone text;

-- ----------------------------------------------------------------------------
-- 1. Idempotent extraction save. Only unconfirmed rows for this document are
--    replaced; rows the user already confirmed (confirmed_by_user = true)
--    are kept. Lab results and medicines still save in one transaction.
-- ----------------------------------------------------------------------------
create or replace function public.save_document_extraction(
  p_family_id uuid,
  p_member_id uuid,
  p_document_id uuid,
  p_lab_results jsonb default '[]'::jsonb,
  p_medications jsonb default '[]'::jsonb
)
returns jsonb
language plpgsql
security invoker
set search_path = public, pg_temp
as $$
declare
  v_lab_count int := 0;
  v_med_count int := 0;
begin
  if not exists (
    select 1
    from public.documents d
    where d.id = p_document_id
      and d.family_id = p_family_id
      and d.member_id = p_member_id
  ) then
    raise exception 'document_not_found' using errcode = 'P0002';
  end if;

  delete from public.lab_results
   where document_id = p_document_id
     and family_id = p_family_id
     and member_id = p_member_id
     and confirmed_by_user = false;

  delete from public.medications
   where document_id = p_document_id
     and family_id = p_family_id
     and member_id = p_member_id
     and confirmed_by_user = false;

  insert into public.lab_results (
    family_id, member_id, document_id, test_name, test_code,
    value_numeric, value_text, unit, reference_low, reference_high,
    reference_text, flag, measured_at, confirmed_by_user
  )
  select
    p_family_id, p_member_id, p_document_id,
    item.test_name, item.test_code,
    item.value_numeric, item.value_text, item.unit, item.reference_low,
    item.reference_high, item.reference_text, coalesce(item.flag, 'unknown'),
    item.measured_at, false
  from jsonb_to_recordset(coalesce(p_lab_results, '[]'::jsonb)) as item(
    test_name text,
    test_code text,
    value_numeric numeric,
    value_text text,
    unit text,
    reference_low numeric,
    reference_high numeric,
    reference_text text,
    flag text,
    measured_at date
  );
  get diagnostics v_lab_count = row_count;

  insert into public.medications (
    family_id, member_id, document_id, name, dosage, frequency,
    route, purpose, prescriber, start_date, end_date, is_active,
    confirmed_by_user
  )
  select
    p_family_id, p_member_id, p_document_id,
    item.name, item.dosage, item.frequency,
    coalesce(item.route, 'oral'), item.purpose, item.prescriber,
    item.start_date, item.end_date, coalesce(item.is_active, true),
    false
  from jsonb_to_recordset(coalesce(p_medications, '[]'::jsonb)) as item(
    name text,
    dosage text,
    frequency text,
    route text,
    purpose text,
    prescriber text,
    start_date date,
    end_date date,
    is_active boolean
  );
  get diagnostics v_med_count = row_count;

  return jsonb_build_object(
    'lab_results', v_lab_count,
    'medications', v_med_count
  );
end;
$$;

revoke all on function public.save_document_extraction(uuid, uuid, uuid, jsonb, jsonb)
  from public, anon;
grant execute on function public.save_document_extraction(uuid, uuid, uuid, jsonb, jsonb)
  to authenticated, service_role;

-- ----------------------------------------------------------------------------
-- 2. Emergency summary share links. Only the SHA-256 hash of the token is
--    stored. The link expires and the owner can revoke it (revoked_at).
--    RLS: family members may read link metadata; only a family owner can
--    create or revoke (update) a link.
-- ----------------------------------------------------------------------------
create table if not exists public.emergency_share_links (
  id uuid primary key default gen_random_uuid(),
  family_id uuid not null references public.families(id) on delete cascade,
  member_id uuid not null,
  created_by uuid references auth.users(id) on delete set null,
  token_hash text not null unique,
  expires_at timestamptz not null,
  revoked_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint emergency_share_links_member_family_fk foreign key (member_id, family_id)
    references public.family_members (id, family_id) on delete cascade,
  constraint emergency_share_links_token_hash_not_empty
    check (char_length(trim(token_hash)) > 0)
);

create index if not exists emergency_share_links_member_idx
  on public.emergency_share_links (family_id, member_id, expires_at desc);

drop trigger if exists set_emergency_share_links_updated_at on public.emergency_share_links;
create trigger set_emergency_share_links_updated_at
  before update on public.emergency_share_links
  for each row execute function public.set_updated_at();

alter table public.emergency_share_links enable row level security;
alter table public.emergency_share_links force row level security;

drop policy if exists emergency_share_links_select_member on public.emergency_share_links;
create policy emergency_share_links_select_member on public.emergency_share_links
  for select to authenticated
  using (public.is_family_member(family_id));

-- Owner-only create. The creator must be the signed-in owner.
drop policy if exists emergency_share_links_insert_member on public.emergency_share_links;
drop policy if exists emergency_share_links_insert_owner on public.emergency_share_links;
create policy emergency_share_links_insert_owner on public.emergency_share_links
  for insert to authenticated
  with check (
    public.is_family_owner(family_id)
    and created_by = auth.uid()
  );

-- Owner-only update (used to set revoked_at). No delete policy exists, so a
-- link is revoked by update and never hard-deleted by a client.
drop policy if exists emergency_share_links_update_member on public.emergency_share_links;
drop policy if exists emergency_share_links_update_owner on public.emergency_share_links;
create policy emergency_share_links_update_owner on public.emergency_share_links
  for update to authenticated
  using (public.is_family_owner(family_id))
  with check (public.is_family_owner(family_id));

revoke all on table public.emergency_share_links from public, anon;
grant select, insert, update, delete on table public.emergency_share_links to authenticated;
grant all on table public.emergency_share_links to service_role;

-- ----------------------------------------------------------------------------
-- 3. Access log: one row for every public link access, including expired or
--    revoked links.
-- ----------------------------------------------------------------------------
create table if not exists public.emergency_access_logs (
  id uuid primary key default gen_random_uuid(),
  link_id uuid not null references public.emergency_share_links(id) on delete cascade,
  family_id uuid not null references public.families(id) on delete cascade,
  accessed_at timestamptz not null default now(),
  ip_address text,
  user_agent text
);

create index if not exists emergency_access_logs_link_idx
  on public.emergency_access_logs (link_id, accessed_at desc);

alter table public.emergency_access_logs enable row level security;
alter table public.emergency_access_logs force row level security;

drop policy if exists emergency_access_logs_select_member on public.emergency_access_logs;
create policy emergency_access_logs_select_member on public.emergency_access_logs
  for select to authenticated
  using (public.is_family_member(family_id));

revoke all on table public.emergency_access_logs from public, anon;
grant select on table public.emergency_access_logs to authenticated;
grant all on table public.emergency_access_logs to service_role;

-- ----------------------------------------------------------------------------
-- 4. Public read-only lookup. SECURITY DEFINER so the public link can read one
--    member summary without exposing tables. It returns only the summary
--    fields (no family id, member id, link id or token) and logs every access.
-- ----------------------------------------------------------------------------
create or replace function public.get_emergency_summary(
  p_token_hash text,
  p_ip text default null,
  p_user_agent text default null
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_link public.emergency_share_links%rowtype;
  v_member public.family_members%rowtype;
  v_summary jsonb;
begin
  select * into v_link
  from public.emergency_share_links l
  where l.token_hash = p_token_hash
  limit 1;
  if not found then
    return null;
  end if;

  insert into public.emergency_access_logs
    (link_id, family_id, accessed_at, ip_address, user_agent)
  values
    (v_link.id, v_link.family_id, now(), left(p_ip, 100), left(p_user_agent, 400));

  if v_link.revoked_at is not null or v_link.expires_at <= now() then
    return null;
  end if;

  select * into v_member
  from public.family_members m
  where m.id = v_link.member_id
    and m.family_id = v_link.family_id;
  if not found then
    return null;
  end if;

  select jsonb_build_object(
    'name', v_member.display_name,
    'age', case
      when v_member.date_of_birth is null then null
      else date_part('year', age(current_date, v_member.date_of_birth))::int
    end,
    'blood_group', v_member.blood_group,
    'allergies', to_jsonb(v_member.allergies),
    'conditions', to_jsonb(v_member.conditions),
    'active_medicines', coalesce((
      select jsonb_agg(
        jsonb_build_object(
          'name', med.name,
          'dosage', med.dosage,
          'frequency', med.frequency
        )
        order by med.name
      )
      from public.medications med
      where med.member_id = v_link.member_id
        and med.family_id = v_link.family_id
        and med.is_active = true
        and (med.end_date is null or med.end_date >= current_date)
    ), '[]'::jsonb),
    'emergency_contact', jsonb_build_object(
      'name', v_member.emergency_contact_name,
      'phone', v_member.emergency_contact_phone
    ),
    'preferred_language', v_member.preferred_language,
    'generated_at', now()
  ) into v_summary;

  return v_summary;
end;
$$;

revoke all on function public.get_emergency_summary(text, text, text) from public;
grant execute on function public.get_emergency_summary(text, text, text)
  to anon, authenticated, service_role;
