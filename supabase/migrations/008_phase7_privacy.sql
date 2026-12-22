-- ============================================================================
-- Arogya Brain - 008_phase7_privacy.sql
-- Phase 7 additions (DPDP privacy and clinical review metadata):
--   * consents table: versioned consent records with withdrawal timestamps;
--     each user can read and write only their own rows.
--   * families.delete_raw_uploads_after_ocr: optional retention setting. When
--     true the API deletes the raw stored file after OCR completes and keeps
--     only the extracted text/values.
--   * knowledge_chunks.reviewed_by / reviewed_at: clinician review stamp for
--     each ingested knowledge chunk (copied from the note front-matter).
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1. Versioned consent records
-- ----------------------------------------------------------------------------
create table if not exists public.consents (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  notice_version text not null,
  purpose text not null default 'health_data_processing',
  granted boolean not null default true,
  granted_at timestamptz,
  withdrawn_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint consents_notice_version_not_empty check (char_length(trim(notice_version)) > 0),
  constraint consents_purpose_not_empty check (char_length(trim(purpose)) > 0)
);

create index if not exists consents_user_idx
  on public.consents (user_id, created_at desc);

drop trigger if exists set_consents_updated_at on public.consents;
create trigger set_consents_updated_at
  before update on public.consents
  for each row execute function public.set_updated_at();

alter table public.consents enable row level security;
alter table public.consents force row level security;

drop policy if exists consents_select_own on public.consents;
create policy consents_select_own on public.consents
  for select to authenticated
  using (user_id = auth.uid());

drop policy if exists consents_insert_own on public.consents;
create policy consents_insert_own on public.consents
  for insert to authenticated
  with check (user_id = auth.uid());

drop policy if exists consents_update_own on public.consents;
create policy consents_update_own on public.consents
  for update to authenticated
  using (user_id = auth.uid())
  with check (user_id = auth.uid());

drop policy if exists consents_delete_own on public.consents;
create policy consents_delete_own on public.consents
  for delete to authenticated
  using (user_id = auth.uid());

revoke all on table public.consents from public, anon;
grant select, insert, update, delete on table public.consents to authenticated;
grant all on table public.consents to service_role;

-- ----------------------------------------------------------------------------
-- 2. Per-family retention choice: delete raw upload after OCR
-- ----------------------------------------------------------------------------
alter table public.families
  add column if not exists delete_raw_uploads_after_ocr boolean not null default false;

-- ----------------------------------------------------------------------------
-- 3. Clinical review metadata on knowledge chunks
-- ----------------------------------------------------------------------------
alter table public.knowledge_chunks
  add column if not exists reviewed_by text;

alter table public.knowledge_chunks
  add column if not exists reviewed_at date;

comment on column public.knowledge_chunks.reviewed_by is
  'Name of the clinician who reviewed this note. Empty or null means unreviewed.';
comment on column public.knowledge_chunks.reviewed_at is
  'Date of clinical review (YYYY-MM-DD). Null means unreviewed.';
