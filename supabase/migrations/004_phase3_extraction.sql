-- ============================================================================
-- Arogya Brain - 004_phase3_extraction.sql
-- Phase 3 additions:
--   * lab_results.confirmed_by_user (agent extractions start unconfirmed);
--   * allow deterministic classes borderline / critical in lab_results.flag;
--   * transactional RPC save_document_extraction: lab_results and medications
--     for one document are inserted in a single transaction.
-- ============================================================================

alter table public.lab_results
  add column if not exists confirmed_by_user boolean not null default false;

alter table public.lab_results drop constraint if exists lab_results_flag_check;
alter table public.lab_results
  add constraint lab_results_flag_check check (
    flag in (
      'low', 'normal', 'borderline', 'high', 'critical',
      'critical_low', 'critical_high', 'unknown'
    )
  );

-- ----------------------------------------------------------------------------
-- Save one extracted document in one transaction. Any failed row check rolls
-- back every insert of the call. SECURITY INVOKER keeps RLS in force for the
-- signed-in user (or service role).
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
    route, purpose, prescriber, start_date, end_date, is_active
  )
  select
    p_family_id, p_member_id, p_document_id,
    item.name, item.dosage, item.frequency,
    coalesce(item.route, 'oral'), item.purpose, item.prescriber,
    item.start_date, item.end_date, coalesce(item.is_active, true)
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
