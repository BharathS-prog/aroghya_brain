-- ============================================================================
-- Arogya Brain - 005_phase4_knowledge.sql
-- Phase 4 additions:
--   * knowledge_chunks table for the RAG knowledge base (384-dim e5 vectors);
--   * match_knowledge() top-k cosine search RPC;
--   * save_document_extraction() replaces rows for the same document, so
--     re-running extraction does not create duplicates.
-- ============================================================================

create extension if not exists vector with schema extensions;

-- ----------------------------------------------------------------------------
-- 1. Knowledge chunks (family-independent reference notes).
--    Read-only for signed-in users; writes use the service role only.
-- ----------------------------------------------------------------------------
create table if not exists public.knowledge_chunks (
  id uuid primary key default gen_random_uuid(),
  chunk_id text not null unique,
  title text not null,
  category text not null,
  source text not null,
  content text not null,
  token_count int not null default 0,
  chunk_index int not null default 0,
  embedding extensions.vector(384),
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint knowledge_chunks_token_count_check check (token_count >= 0),
  constraint knowledge_chunks_chunk_index_check check (chunk_index >= 0),
  constraint knowledge_chunks_chunk_id_not_empty check (char_length(trim(chunk_id)) > 0),
  constraint knowledge_chunks_title_not_empty check (char_length(trim(title)) > 0),
  constraint knowledge_chunks_category_not_empty check (char_length(trim(category)) > 0),
  constraint knowledge_chunks_source_not_empty check (char_length(trim(source)) > 0),
  constraint knowledge_chunks_content_not_empty check (char_length(trim(content)) > 0)
);

create index if not exists knowledge_chunks_category_idx
  on public.knowledge_chunks (category);

create index if not exists knowledge_chunks_source_idx
  on public.knowledge_chunks (source);

create index if not exists knowledge_chunks_embedding_hnsw
  on public.knowledge_chunks
  using hnsw (embedding extensions.vector_cosine_ops);

drop trigger if exists set_knowledge_chunks_updated_at on public.knowledge_chunks;
create trigger set_knowledge_chunks_updated_at
  before update on public.knowledge_chunks
  for each row execute function public.set_updated_at();

alter table public.knowledge_chunks enable row level security;
alter table public.knowledge_chunks force row level security;

drop policy if exists knowledge_chunks_select_authenticated on public.knowledge_chunks;
create policy knowledge_chunks_select_authenticated on public.knowledge_chunks
  for select to authenticated
  using (true);

revoke all on table public.knowledge_chunks from public, anon;
grant select on table public.knowledge_chunks to authenticated;
grant all on table public.knowledge_chunks to service_role;

-- ----------------------------------------------------------------------------
-- 2. Cosine search over the knowledge base. Threshold is applied by the API.
-- ----------------------------------------------------------------------------
create or replace function public.match_knowledge(
  p_query_embedding extensions.vector(384),
  p_match_count int default 5
)
returns table (
  chunk_id text,
  source text,
  title text,
  category text,
  content text,
  similarity double precision
)
language sql
stable
security invoker
set search_path = public, extensions, pg_temp
as $$
  select
    k.chunk_id,
    k.source,
    k.title,
    k.category,
    k.content,
    1 - (k.embedding <=> p_query_embedding) as similarity
  from public.knowledge_chunks k
  where k.embedding is not null
  order by k.embedding <=> p_query_embedding
  limit greatest(1, least(coalesce(p_match_count, 5), 50));
$$;

revoke all on function public.match_knowledge(extensions.vector(384), int)
  from public, anon;
grant execute on function public.match_knowledge(extensions.vector(384), int)
  to authenticated, service_role;

-- ----------------------------------------------------------------------------
-- 3. Idempotent extraction save: remove earlier rows for this document before
--    inserting the latest extraction, all in one transaction.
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
     and member_id = p_member_id;

  delete from public.medications
   where document_id = p_document_id
     and family_id = p_family_id
     and member_id = p_member_id;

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
