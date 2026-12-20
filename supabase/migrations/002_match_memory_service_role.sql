-- ============================================================================
-- Arogya Brain - 002_match_memory_service_role.sql
-- Phase 2 fix for vector memory search from the AI engine.
--
-- match_memory() is SECURITY INVOKER and checks family membership with
-- public.is_family_member(), which reads auth.uid(). The AI engine calls
-- Supabase with the service role key, where auth.uid() is NULL, so the check
-- in migration 001 always failed for the backend and returned zero rows.
--
-- This migration keeps the explicit family check for signed-in users and lets
-- the trusted service role (and the postgres SQL role) search memory for the
-- family_id it passes in. RLS still applies to every other role.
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
    and (
      public.is_family_member(p_family_id)
      or current_user in ('service_role', 'postgres')
    )
  order by m.embedding <=> p_query_embedding
  limit greatest(1, least(coalesce(p_match_count, 5), 50));
$$;

revoke all on function public.match_memory(uuid, extensions.vector(384), uuid, int) from public, anon;
grant execute on function public.match_memory(uuid, extensions.vector(384), uuid, int) to authenticated, service_role;
