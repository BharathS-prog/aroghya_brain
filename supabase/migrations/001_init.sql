-- ============================================================================
-- Arogya Brain - 001_init.sql
-- Phase 1 foundation schema.
--
-- Design note: the original knowledge.md Section 4 was not available when this
-- file was written. The table design below is a Phase 1 design decision and is
-- recorded in PROGRESS.md. It covers the Health Digital Twin, ingestion, agent
-- runs, reminders, notifications, chat and pgvector memory.
--
-- Safety model:
--   * every table has RLS enabled and forced;
--   * every policy is scoped to family membership (auth.uid() -> family_members);
--   * anon gets no table access;
--   * service_role keeps its Supabase BYPASSRLS behaviour for backend jobs.
-- ============================================================================

create schema if not exists extensions;

create extension if not exists pgcrypto with schema extensions;
create extension if not exists vector with schema extensions;

-- ----------------------------------------------------------------------------
-- Shared helper: keep updated_at fresh
-- ----------------------------------------------------------------------------
create or replace function public.set_updated_at()
returns trigger
language plpgsql
set search_path = public, pg_temp
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

-- ----------------------------------------------------------------------------
-- RLS helper functions (SECURITY DEFINER so they can read family_members
-- without recursing into its own RLS policies). Defined after the tables
-- because LANGUAGE sql validates its body at creation time.
-- ----------------------------------------------------------------------------

-- ============================================================================
-- TABLES
-- ============================================================================

-- 1. families ---------------------------------------------------------------
create table public.families (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  primary_language text not null default 'en',
  created_by uuid references auth.users(id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint families_name_length check (char_length(name) between 1 and 120),
  constraint families_primary_language_check check (primary_language in ('en', 'ta'))
);

-- 2. family_members (Health Digital Twin identity) ---------------------------
create table public.family_members (
  id uuid primary key default gen_random_uuid(),
  family_id uuid not null references public.families(id) on delete cascade,
  user_id uuid references auth.users(id) on delete set null,
  display_name text not null,
  nickname text,
  relation text not null,
  date_of_birth date,
  gender text,
  blood_group text,
  height_cm numeric(5, 1),
  weight_kg numeric(5, 1),
  conditions text[] not null default '{}',
  allergies text[] not null default '{}',
  family_history text[] not null default '{}',
  preferred_language text not null default 'en',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint family_members_id_family_unique unique (id, family_id),
  constraint family_members_name_length check (char_length(display_name) between 1 and 120),
  constraint family_members_relation_check check (
    relation in ('self', 'father', 'mother', 'grandfather', 'grandmother',
                 'son', 'daughter', 'spouse', 'brother', 'sister', 'other')
  ),
  constraint family_members_gender_check check (
    gender is null or gender in ('male', 'female', 'other', 'undisclosed')
  ),
  constraint family_members_blood_group_check check (
    blood_group is null or blood_group in ('A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-')
  ),
  constraint family_members_height_check check (height_cm is null or height_cm between 30 and 260),
  constraint family_members_weight_check check (weight_kg is null or weight_kg between 1 and 400),
  constraint family_members_language_check check (preferred_language in ('en', 'ta')),
  constraint family_members_dob_check check (date_of_birth is null or date_of_birth <= current_date)
);

create unique index family_members_user_unique
  on public.family_members (user_id)
  where user_id is not null;

create index family_members_family_idx on public.family_members (family_id);

-- 3. documents (uploaded reports, prescriptions, scans) ----------------------
create table public.documents (
  id uuid primary key default gen_random_uuid(),
  family_id uuid not null references public.families(id) on delete cascade,
  member_id uuid not null,
  uploaded_by uuid references auth.users(id) on delete set null,
  doc_type text not null,
  title text not null,
  doc_date date,
  language text not null default 'en',
  status text not null default 'uploaded',
  source_file_path text,
  raw_text text,
  summary_en text,
  summary_ta text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint documents_id_family_unique unique (id, family_id),
  constraint documents_member_family_fk foreign key (member_id, family_id)
    references public.family_members (id, family_id) on delete cascade,
  constraint documents_title_length check (char_length(title) between 1 and 200),
  constraint documents_doc_type_check check (
    doc_type in ('lab_report', 'prescription', 'discharge_summary', 'imaging', 'wearable_export', 'other')
  ),
  constraint documents_language_check check (language in ('en', 'ta', 'tanglish')),
  constraint documents_status_check check (
    status in ('uploaded', 'processing', 'extracted', 'failed', 'reviewed')
  )
);

create index documents_family_member_idx on public.documents (family_id, member_id, created_at desc);

-- 4. lab_results (structured values extracted from documents) ----------------
create table public.lab_results (
  id uuid primary key default gen_random_uuid(),
  family_id uuid not null,
  member_id uuid not null,
  document_id uuid not null,
  test_name text not null,
  test_code text,
  value_numeric numeric,
  value_text text,
  unit text,
  reference_low numeric,
  reference_high numeric,
  reference_text text,
  flag text not null default 'unknown',
  measured_at date,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint lab_results_member_family_fk foreign key (member_id, family_id)
    references public.family_members (id, family_id) on delete cascade,
  constraint lab_results_document_family_fk foreign key (document_id, family_id)
    references public.documents (id, family_id) on delete cascade,
  constraint lab_results_test_name_length check (char_length(test_name) between 1 and 160),
  constraint lab_results_flag_check check (
    flag in ('low', 'normal', 'high', 'critical_low', 'critical_high', 'unknown')
  ),
  constraint lab_results_value_present check (value_numeric is not null or value_text is not null)
);

create index lab_results_member_test_idx
  on public.lab_results (family_id, member_id, test_name, measured_at desc);

-- 5. vitals (manual entries, wearable and device readings) -------------------
create table public.vitals (
  id uuid primary key default gen_random_uuid(),
  family_id uuid not null,
  member_id uuid not null,
  metric text not null,
  value numeric not null,
  unit text not null,
  source text not null default 'manual',
  external_id text,
  recorded_at timestamptz not null default now(),
  created_at timestamptz not null default now(),
  constraint vitals_member_family_fk foreign key (member_id, family_id)
    references public.family_members (id, family_id) on delete cascade,
  constraint vitals_metric_check check (
    metric in ('heart_rate', 'systolic_bp', 'diastolic_bp', 'spo2', 'blood_glucose',
               'body_temperature', 'weight_kg', 'steps', 'sleep_hours', 'stress_score')
  ),
  constraint vitals_source_check check (source in ('manual', 'wearable', 'document', 'device')),
  constraint vitals_unit_length check (char_length(unit) between 1 and 24)
);

create unique index vitals_external_unique
  on public.vitals (family_id, source, external_id)
  where external_id is not null;

create index vitals_member_metric_idx
  on public.vitals (family_id, member_id, metric, recorded_at desc);

-- 6. medications -------------------------------------------------------------
create table public.medications (
  id uuid primary key default gen_random_uuid(),
  family_id uuid not null,
  member_id uuid not null,
  document_id uuid references public.documents(id) on delete set null,
  name text not null,
  dosage text,
  frequency text,
  route text not null default 'oral',
  purpose text,
  prescriber text,
  start_date date,
  end_date date,
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint medications_member_family_fk foreign key (member_id, family_id)
    references public.family_members (id, family_id) on delete cascade,
  constraint medications_name_length check (char_length(name) between 1 and 160),
  constraint medications_date_order check (
    end_date is null or start_date is null or end_date >= start_date
  )
);

create index medications_member_idx on public.medications (family_id, member_id, is_active);

-- 7. reminders (scheduled nudge definitions; dispatched by services/notifier) -
create table public.reminders (
  id uuid primary key default gen_random_uuid(),
  family_id uuid not null,
  member_id uuid not null,
  title text not null,
  reminder_type text not null default 'custom',
  schedule_cron text not null,
  schedule_description text,
  channel text not null default 'telegram',
  next_run_at timestamptz,
  last_run_at timestamptz,
  is_active boolean not null default true,
  created_by uuid references auth.users(id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint reminders_member_family_fk foreign key (member_id, family_id)
    references public.family_members (id, family_id) on delete cascade,
  constraint reminders_title_length check (char_length(title) between 1 and 200),
  constraint reminders_type_check check (
    reminder_type in ('medication', 'lab_test', 'appointment', 'vitals', 'hydration', 'custom')
  ),
  constraint reminders_channel_check check (channel in ('telegram', 'email', 'both')),
  constraint reminders_cron_not_empty check (char_length(trim(schedule_cron)) > 0)
);

create index reminders_due_idx
  on public.reminders (is_active, next_run_at)
  where is_active = true;

create index reminders_member_idx on public.reminders (family_id, member_id);

-- 8. notifications (outbound alerts and their delivery status) ---------------
create table public.notifications (
  id uuid primary key default gen_random_uuid(),
  family_id uuid not null,
  member_id uuid not null,
  reminder_id uuid references public.reminders(id) on delete set null,
  channel text not null,
  title text not null,
  body text not null,
  status text not null default 'pending',
  scheduled_for timestamptz,
  sent_at timestamptz,
  error_message text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint notifications_member_family_fk foreign key (member_id, family_id)
    references public.family_members (id, family_id) on delete cascade,
  constraint notifications_channel_check check (channel in ('telegram', 'email', 'in_app')),
  constraint notifications_status_check check (
    status in ('pending', 'sent', 'failed', 'cancelled')
  )
);

create index notifications_family_idx on public.notifications (family_id, created_at desc);
create index notifications_pending_idx on public.notifications (status, scheduled_for)
  where status = 'pending';

-- 9. chat_messages (Tamil / English / Tanglish assistant conversation) ------
create table public.chat_messages (
  id uuid primary key default gen_random_uuid(),
  family_id uuid not null,
  member_id uuid,
  user_id uuid references auth.users(id) on delete set null,
  role text not null,
  content text not null,
  language text not null default 'en',
  run_id text,
  confidence_score int,
  doctor_review_required boolean not null default true,
  created_at timestamptz not null default now(),
  constraint chat_messages_member_family_fk foreign key (member_id, family_id)
    references public.family_members (id, family_id) on delete cascade,
  constraint chat_messages_role_check check (role in ('user', 'assistant', 'system')),
  constraint chat_messages_language_check check (language in ('en', 'ta', 'tanglish')),
  constraint chat_messages_content_not_empty check (char_length(trim(content)) > 0),
  constraint chat_messages_confidence_check check (
    confidence_score is null or confidence_score between 0 and 100
  )
);

create index chat_messages_family_idx on public.chat_messages (family_id, member_id, created_at desc);

-- 10. agent_runs (one row per LangGraph supervisor run) ----------------------
create table public.agent_runs (
  id uuid primary key default gen_random_uuid(),
  run_id text not null unique,
  family_id uuid not null,
  member_id uuid not null,
  trigger_type text not null,
  raw_input jsonb not null default '{}'::jsonb,
  state jsonb not null default '{}'::jsonb,
  causal_analysis jsonb,
  final_plan jsonb,
  confidence_score int not null default 0,
  doctor_review_required boolean not null default true,
  degraded_agents text[] not null default '{}',
  errors text[] not null default '{}',
  status text not null default 'queued',
  created_by uuid references auth.users(id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint agent_runs_member_family_fk foreign key (member_id, family_id)
    references public.family_members (id, family_id) on delete cascade,
  constraint agent_runs_trigger_check check (
    trigger_type in ('document_upload', 'wearable_alert', 'what_if', 'voice_query')
  ),
  constraint agent_runs_status_check check (
    status in ('queued', 'running', 'completed', 'failed')
  ),
  constraint agent_runs_confidence_check check (confidence_score between 0 and 100)
);

create index agent_runs_family_idx on public.agent_runs (family_id, member_id, created_at desc);

-- 11. memory_embeddings (self-learning memory, 384-dim cosine vectors) -------
create table public.memory_embeddings (
  id uuid primary key default gen_random_uuid(),
  family_id uuid not null,
  member_id uuid,
  source_type text not null,
  source_id uuid,
  content text not null,
  embedding extensions.vector(384),
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  constraint memory_embeddings_member_family_fk foreign key (member_id, family_id)
    references public.family_members (id, family_id) on delete cascade,
  constraint memory_embeddings_source_type_check check (
    source_type in ('document', 'lab_result', 'vital', 'medication', 'chat', 'agent_run', 'note')
  ),
  constraint memory_embeddings_content_not_empty check (char_length(trim(content)) > 0)
);

create index memory_embeddings_family_idx on public.memory_embeddings (family_id, member_id);

create index memory_embeddings_embedding_hnsw
  on public.memory_embeddings
  using hnsw (embedding extensions.vector_cosine_ops);

-- ============================================================================
-- RLS HELPER FUNCTIONS (SECURITY DEFINER so they can read family_members
-- without recursing into its own RLS policies)
-- ============================================================================
create or replace function public.current_family_ids()
returns setof uuid
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select fm.family_id
  from public.family_members fm
  where fm.user_id = auth.uid();
$$;

create or replace function public.is_family_member(p_family_id uuid)
returns boolean
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select exists (
    select 1
    from public.family_members fm
    where fm.family_id = p_family_id
      and fm.user_id = auth.uid()
  );
$$;

create or replace function public.is_family_owner(p_family_id uuid)
returns boolean
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select exists (
    select 1
    from public.families f
    where f.id = p_family_id
      and f.created_by = auth.uid()
  );
$$;

-- ============================================================================
-- updated_at TRIGGERS
-- ============================================================================
do $$
declare
  t text;
begin
  foreach t in array array[
    'families', 'family_members', 'documents', 'lab_results',
    'medications', 'reminders', 'notifications', 'agent_runs'
  ]
  loop
    execute format(
      'create trigger %1$I before update on public.%2$I for each row execute function public.set_updated_at()',
      'set_' || t || '_updated_at',
      t
    );
  end loop;
end $$;

-- ============================================================================
-- ROW LEVEL SECURITY
-- ============================================================================
alter table public.families enable row level security;
alter table public.family_members enable row level security;
alter table public.documents enable row level security;
alter table public.lab_results enable row level security;
alter table public.vitals enable row level security;
alter table public.medications enable row level security;
alter table public.reminders enable row level security;
alter table public.notifications enable row level security;
alter table public.chat_messages enable row level security;
alter table public.agent_runs enable row level security;
alter table public.memory_embeddings enable row level security;

alter table public.families force row level security;
alter table public.family_members force row level security;
alter table public.documents force row level security;
alter table public.lab_results force row level security;
alter table public.vitals force row level security;
alter table public.medications force row level security;
alter table public.reminders force row level security;
alter table public.notifications force row level security;
alter table public.chat_messages force row level security;
alter table public.agent_runs force row level security;
alter table public.memory_embeddings force row level security;

-- families: a user sees a family when they are a member or the creator.
create policy families_select_member on public.families
  for select to authenticated
  using (created_by = auth.uid() or id in (select public.current_family_ids()));

create policy families_insert_creator on public.families
  for insert to authenticated
  with check (created_by = auth.uid());

create policy families_update_creator on public.families
  for update to authenticated
  using (created_by = auth.uid())
  with check (created_by = auth.uid());

create policy families_delete_creator on public.families
  for delete to authenticated
  using (created_by = auth.uid());

-- family_members: members and the family creator can read/manage; a user can
-- remove only themselves unless they are the creator.
create policy family_members_select_member on public.family_members
  for select to authenticated
  using (
    public.is_family_member(family_id)
    or public.is_family_owner(family_id)
    or user_id = auth.uid()
  );

create policy family_members_insert_member on public.family_members
  for insert to authenticated
  with check (public.is_family_member(family_id) or public.is_family_owner(family_id));

create policy family_members_update_member on public.family_members
  for update to authenticated
  using (public.is_family_member(family_id) or public.is_family_owner(family_id))
  with check (public.is_family_member(family_id) or public.is_family_owner(family_id));

create policy family_members_delete_self_or_owner on public.family_members
  for delete to authenticated
  using (public.is_family_owner(family_id) or user_id = auth.uid());

-- documents
create policy documents_select_member on public.documents
  for select to authenticated
  using (public.is_family_member(family_id));

create policy documents_insert_member on public.documents
  for insert to authenticated
  with check (public.is_family_member(family_id));

create policy documents_update_member on public.documents
  for update to authenticated
  using (public.is_family_member(family_id))
  with check (public.is_family_member(family_id));

create policy documents_delete_member on public.documents
  for delete to authenticated
  using (public.is_family_member(family_id));

-- lab_results
create policy lab_results_select_member on public.lab_results
  for select to authenticated
  using (public.is_family_member(family_id));

create policy lab_results_insert_member on public.lab_results
  for insert to authenticated
  with check (public.is_family_member(family_id));

create policy lab_results_update_member on public.lab_results
  for update to authenticated
  using (public.is_family_member(family_id))
  with check (public.is_family_member(family_id));

create policy lab_results_delete_member on public.lab_results
  for delete to authenticated
  using (public.is_family_member(family_id));

-- vitals
create policy vitals_select_member on public.vitals
  for select to authenticated
  using (public.is_family_member(family_id));

create policy vitals_insert_member on public.vitals
  for insert to authenticated
  with check (public.is_family_member(family_id));

create policy vitals_update_member on public.vitals
  for update to authenticated
  using (public.is_family_member(family_id))
  with check (public.is_family_member(family_id));

create policy vitals_delete_member on public.vitals
  for delete to authenticated
  using (public.is_family_member(family_id));

-- medications
create policy medications_select_member on public.medications
  for select to authenticated
  using (public.is_family_member(family_id));

create policy medications_insert_member on public.medications
  for insert to authenticated
  with check (public.is_family_member(family_id));

create policy medications_update_member on public.medications
  for update to authenticated
  using (public.is_family_member(family_id))
  with check (public.is_family_member(family_id));

create policy medications_delete_member on public.medications
  for delete to authenticated
  using (public.is_family_member(family_id));

-- reminders
create policy reminders_select_member on public.reminders
  for select to authenticated
  using (public.is_family_member(family_id));

create policy reminders_insert_member on public.reminders
  for insert to authenticated
  with check (public.is_family_member(family_id));

create policy reminders_update_member on public.reminders
  for update to authenticated
  using (public.is_family_member(family_id))
  with check (public.is_family_member(family_id));

create policy reminders_delete_member on public.reminders
  for delete to authenticated
  using (public.is_family_member(family_id));

-- notifications
create policy notifications_select_member on public.notifications
  for select to authenticated
  using (public.is_family_member(family_id));

create policy notifications_insert_member on public.notifications
  for insert to authenticated
  with check (public.is_family_member(family_id));

create policy notifications_update_member on public.notifications
  for update to authenticated
  using (public.is_family_member(family_id))
  with check (public.is_family_member(family_id));

create policy notifications_delete_member on public.notifications
  for delete to authenticated
  using (public.is_family_member(family_id));

-- chat_messages
create policy chat_messages_select_member on public.chat_messages
  for select to authenticated
  using (public.is_family_member(family_id));

create policy chat_messages_insert_member on public.chat_messages
  for insert to authenticated
  with check (public.is_family_member(family_id));

create policy chat_messages_update_member on public.chat_messages
  for update to authenticated
  using (public.is_family_member(family_id))
  with check (public.is_family_member(family_id));

create policy chat_messages_delete_member on public.chat_messages
  for delete to authenticated
  using (public.is_family_member(family_id));

-- agent_runs
create policy agent_runs_select_member on public.agent_runs
  for select to authenticated
  using (public.is_family_member(family_id));

create policy agent_runs_insert_member on public.agent_runs
  for insert to authenticated
  with check (public.is_family_member(family_id));

create policy agent_runs_update_member on public.agent_runs
  for update to authenticated
  using (public.is_family_member(family_id))
  with check (public.is_family_member(family_id));

create policy agent_runs_delete_member on public.agent_runs
  for delete to authenticated
  using (public.is_family_member(family_id));

-- memory_embeddings
create policy memory_embeddings_select_member on public.memory_embeddings
  for select to authenticated
  using (public.is_family_member(family_id));

create policy memory_embeddings_insert_member on public.memory_embeddings
  for insert to authenticated
  with check (public.is_family_member(family_id));

create policy memory_embeddings_update_member on public.memory_embeddings
  for update to authenticated
  using (public.is_family_member(family_id))
  with check (public.is_family_member(family_id));

create policy memory_embeddings_delete_member on public.memory_embeddings
  for delete to authenticated
  using (public.is_family_member(family_id));

-- ============================================================================
-- PRIVILEGES
-- ============================================================================
revoke all on table public.families from anon;
revoke all on table public.family_members from anon;
revoke all on table public.documents from anon;
revoke all on table public.lab_results from anon;
revoke all on table public.vitals from anon;
revoke all on table public.medications from anon;
revoke all on table public.reminders from anon;
revoke all on table public.notifications from anon;
revoke all on table public.chat_messages from anon;
revoke all on table public.agent_runs from anon;
revoke all on table public.memory_embeddings from anon;

grant select, insert, update, delete on table public.families to authenticated;
grant select, insert, update, delete on table public.family_members to authenticated;
grant select, insert, update, delete on table public.documents to authenticated;
grant select, insert, update, delete on table public.lab_results to authenticated;
grant select, insert, update, delete on table public.vitals to authenticated;
grant select, insert, update, delete on table public.medications to authenticated;
grant select, insert, update, delete on table public.reminders to authenticated;
grant select, insert, update, delete on table public.notifications to authenticated;
grant select, insert, update, delete on table public.chat_messages to authenticated;
grant select, insert, update, delete on table public.agent_runs to authenticated;
grant select, insert, update, delete on table public.memory_embeddings to authenticated;

grant all on table public.families to service_role;
grant all on table public.family_members to service_role;
grant all on table public.documents to service_role;
grant all on table public.lab_results to service_role;
grant all on table public.vitals to service_role;
grant all on table public.medications to service_role;
grant all on table public.reminders to service_role;
grant all on table public.notifications to service_role;
grant all on table public.chat_messages to service_role;
grant all on table public.agent_runs to service_role;
grant all on table public.memory_embeddings to service_role;

revoke all on function public.current_family_ids() from public, anon;
revoke all on function public.is_family_member(uuid) from public, anon;
revoke all on function public.is_family_owner(uuid) from public, anon;
revoke all on function public.set_updated_at() from public, anon;

grant execute on function public.current_family_ids() to authenticated, service_role;
grant execute on function public.is_family_member(uuid) to authenticated, service_role;
grant execute on function public.is_family_owner(uuid) to authenticated, service_role;
grant execute on function public.set_updated_at() to authenticated, service_role;

-- ============================================================================
-- VECTOR SEARCH RPC (RLS-aware: SECURITY INVOKER + explicit membership check)
-- ============================================================================
create or replace function public.match_memory(
  p_family_id uuid,
  p_query_embedding extensions.vector(384),
  p_member_id uuid default null,
  p_match_count int default 5
)
returns table (
  id uuid,
  member_id uuid,
  source_type text,
  source_id uuid,
  content text,
  metadata jsonb,
  similarity double precision
)
language sql
stable
security invoker
set search_path = public, extensions, pg_temp
as $$
  select
    m.id,
    m.member_id,
    m.source_type,
    m.source_id,
    m.content,
    m.metadata,
    1 - (m.embedding <=> p_query_embedding) as similarity
  from public.memory_embeddings m
  where m.family_id = p_family_id
    and (p_member_id is null or m.member_id = p_member_id)
    and m.embedding is not null
    and public.is_family_member(p_family_id)
  order by m.embedding <=> p_query_embedding
  limit greatest(1, least(coalesce(p_match_count, 5), 50));
$$;

revoke all on function public.match_memory(uuid, extensions.vector(384), uuid, int) from public, anon;
grant execute on function public.match_memory(uuid, extensions.vector(384), uuid, int) to authenticated, service_role;
