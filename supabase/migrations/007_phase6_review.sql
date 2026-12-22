-- ============================================================================
-- Arogya Brain - 007_phase6_review.sql
-- Phase 6 additions:
--   * review_document_extraction(): edit extracted lab values and medicines,
--     and optionally confirm every extracted row for one document.
--     Confirming a document sets confirmed_by_user = true on its lab_results
--     and medications rows and marks the document status "reviewed".
--
-- SECURITY INVOKER keeps RLS in force for the signed-in user (or service
-- role). Any failed row check rolls back the whole call. A viewer in
-- family_users is rejected here so a direct RPC call cannot bypass the API
-- role check.
-- ============================================================================

create or replace function public.review_document_extraction(
  p_family_id uuid,
  p_member_id uuid,
  p_document_id uuid,
  p_lab_results jsonb default '[]'::jsonb,
  p_medications jsonb default '[]'::jsonb,
  p_confirm boolean default false
)
returns jsonb
language plpgsql
security invoker
set search_path = public, pg_temp
as $$
declare
  v_lab_count int := 0;
  v_med_count int := 0;
  v_status text;
  v_item record;
begin
  if auth.uid() is not null
     and exists (
       select 1
       from public.family_users fu
       where fu.family_id = p_family_id
         and fu.user_id = auth.uid()
         and fu.role = 'viewer'
     )
  then
    raise exception 'forbidden' using errcode = '42501';
  end if;

  if not exists (
    select 1
    from public.documents d
    where d.id = p_document_id
      and d.family_id = p_family_id
      and d.member_id = p_member_id
  ) then
    raise exception 'document_not_found' using errcode = 'P0002';
  end if;

  for v_item in
    select *
    from jsonb_to_recordset(coalesce(p_lab_results, '[]'::jsonb)) as item(
      id uuid,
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
    )
  loop
    update public.lab_results
       set test_name = v_item.test_name,
           test_code = v_item.test_code,
           value_numeric = v_item.value_numeric,
           value_text = v_item.value_text,
           unit = v_item.unit,
           reference_low = v_item.reference_low,
           reference_high = v_item.reference_high,
           reference_text = v_item.reference_text,
           flag = coalesce(v_item.flag, 'unknown'),
           measured_at = v_item.measured_at,
           confirmed_by_user = case
             when p_confirm then true
             else confirmed_by_user
           end
     where id = v_item.id
       and document_id = p_document_id
       and family_id = p_family_id
       and member_id = p_member_id;

    if not found then
      raise exception 'lab_result_not_found:%', v_item.id using errcode = 'P0002';
    end if;
    v_lab_count := v_lab_count + 1;
  end loop;

  for v_item in
    select *
    from jsonb_to_recordset(coalesce(p_medications, '[]'::jsonb)) as item(
      id uuid,
      name text,
      dosage text,
      frequency text,
      route text,
      purpose text,
      prescriber text,
      start_date date,
      end_date date,
      is_active boolean
    )
  loop
    update public.medications
       set name = v_item.name,
           dosage = v_item.dosage,
           frequency = v_item.frequency,
           route = coalesce(nullif(trim(v_item.route), ''), 'oral'),
           purpose = v_item.purpose,
           prescriber = v_item.prescriber,
           start_date = v_item.start_date,
           end_date = v_item.end_date,
           is_active = coalesce(v_item.is_active, true),
           confirmed_by_user = case
             when p_confirm then true
             else confirmed_by_user
           end
     where id = v_item.id
       and document_id = p_document_id
       and family_id = p_family_id
       and member_id = p_member_id;

    if not found then
      raise exception 'medication_not_found:%', v_item.id using errcode = 'P0002';
    end if;
    v_med_count := v_med_count + 1;
  end loop;

  if coalesce(p_confirm, false) then
    update public.lab_results
       set confirmed_by_user = true
     where document_id = p_document_id
       and family_id = p_family_id
       and member_id = p_member_id
       and confirmed_by_user = false;

    update public.medications
       set confirmed_by_user = true
     where document_id = p_document_id
       and family_id = p_family_id
       and member_id = p_member_id
       and confirmed_by_user = false;

    update public.documents
       set status = 'reviewed'
     where id = p_document_id
       and family_id = p_family_id
       and member_id = p_member_id;
  end if;

  select status into v_status
  from public.documents
  where id = p_document_id
    and family_id = p_family_id
    and member_id = p_member_id;

  return jsonb_build_object(
    'lab_results', v_lab_count,
    'medications', v_med_count,
    'confirmed', coalesce(p_confirm, false),
    'document_status', v_status
  );
end;
$$;

revoke all on function public.review_document_extraction(uuid, uuid, uuid, jsonb, jsonb, boolean)
  from public, anon;
grant execute on function public.review_document_extraction(uuid, uuid, uuid, jsonb, jsonb, boolean)
  to authenticated, service_role;
