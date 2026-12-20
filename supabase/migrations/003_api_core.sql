-- ============================================================================
-- Arogya Brain - 003_api_core.sql
-- Phase 2 API Core additions:
--   * document OCR and deduplication columns;
--   * family_users (owner / editor / viewer) with RLS;
--   * private "documents" Storage bucket and storage policies;
--   * role-aware RLS helpers.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1. documents: upload metadata, OCR text, deduplication and new status
-- ----------------------------------------------------------------------------
alter table public.documents add column if not exists file_hash text;
alter table public.documents add column if not exists file_name text;
alter table public.documents add column if not exists mime_type text;
alter table public.documents add column if not exists file_size_bytes bigint;
alter table public.documents add column if not exists ocr_text text;
alter table public.documents add column if not exists ocr_confidence numeric(5, 4);

alter table public.documents drop constraint if exists documents_status_check;
alter table public.documents
  add constraint documents_status_check check (
    status in (
      'uploaded', 'processing', 'extracted', 'failed', 'reviewed',
      'needs_confirmation'
    )
  );

alter table public.documents drop constraint if exists documents_file_size_check;
alter table public.documents
  add constraint documents_file_size_check check (
    file_size_bytes is null or file_size_bytes >= 0
  );

alter table public.documents drop constraint if exists documents_ocr_confidence_check;
alter table public.documents
  add constraint documents_ocr_confidence_check check (
    ocr_confidence is null or ocr_confidence between 0 and 1
  );

create unique index if not exists documents_member_file_hash_unique
  on public.documents (member_id, file_hash)
  where file_hash is not null;

-- ----------------------------------------------------------------------------
-- 2. family_users: which auth user can access a family and with what role
-- ----------------------------------------------------------------------------
create table if not exists public.family_users (
  id uuid primary key default gen_random_uuid(),
  family_id uuid not null references public.families(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  role text not null default 'viewer',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint family_users_family_user_unique unique (family_id, user_id),
  constraint family_users_role_check check (role in ('owner', 'editor', 'viewer'))
);

create index if not exists family_users_user_idx on public.family_users (user_id);
create index if not exists family_users_family_idx on public.family_users (family_id);

drop trigger if exists set_family_users_updated_at on public.family_users;
create trigger set_family_users_updated_at
  before update on public.family_users
  for each row execute function public.set_updated_at();

-- ----------------------------------------------------------------------------
-- 3. RLS helpers now also understand family_users
--    (SECURITY DEFINER, so querying family_users inside a policy is safe)
-- ----------------------------------------------------------------------------
create or replace function public.current_family_ids()
returns setof uuid
language sql
stable
security definer
set search_path = public, pg_temp
as $$
  select fm.family_id
  from public.family_members fm
  where fm.user_id = auth.uid()
  union
  select fu.family_id
  from public.family_users fu
  where fu.user_id = auth.uid();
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
  )
  or exists (
    select 1
    from public.family_users fu
    where fu.family_id = p_family_id
      and fu.user_id = auth.uid()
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
  )
  or exists (
    select 1
    from public.family_users fu
    where fu.family_id = p_family_id
      and fu.user_id = auth.uid()
      and fu.role = 'owner'
  );
$$;

-- Backfill existing families and linked members.
insert into public.family_users (family_id, user_id, role)
select f.id, f.created_by, 'owner'
from public.families f
where f.created_by is not null
on conflict (family_id, user_id) do update set role = 'owner';

insert into public.family_users (family_id, user_id, role)
select fm.family_id, fm.user_id, 'editor'
from public.family_members fm
where fm.user_id is not null
on conflict (family_id, user_id) do nothing;

-- ----------------------------------------------------------------------------
-- 4. RLS and privileges for family_users
-- ----------------------------------------------------------------------------
alter table public.family_users enable row level security;
alter table public.family_users force row level security;

drop policy if exists family_users_select_member on public.family_users;
create policy family_users_select_member on public.family_users
  for select to authenticated
  using (
    user_id = auth.uid()
    or public.is_family_member(family_id)
    or public.is_family_owner(family_id)
  );

drop policy if exists family_users_insert_owner on public.family_users;
create policy family_users_insert_owner on public.family_users
  for insert to authenticated
  with check (public.is_family_owner(family_id));

drop policy if exists family_users_update_owner on public.family_users;
create policy family_users_update_owner on public.family_users
  for update to authenticated
  using (public.is_family_owner(family_id))
  with check (public.is_family_owner(family_id));

drop policy if exists family_users_delete_owner_or_self on public.family_users;
create policy family_users_delete_owner_or_self on public.family_users
  for delete to authenticated
  using (
    public.is_family_owner(family_id)
    or (user_id = auth.uid() and role <> 'owner')
  );

revoke all on table public.family_users from anon;
grant select, insert, update, delete on table public.family_users to authenticated;
grant all on table public.family_users to service_role;

-- ----------------------------------------------------------------------------
-- 5. Private Storage bucket "documents" and policies
--    Path format: {family_id}/{member_id}/{uuid}.{ext}
-- ----------------------------------------------------------------------------
do $$
begin
  if to_regclass('storage.buckets') is not null then
    insert into storage.buckets (id, name, public)
    values ('documents', 'documents', false)
    on conflict (id) do update set public = false;
  end if;

  if to_regclass('storage.objects') is not null then
    execute 'drop policy if exists documents_select_family on storage.objects';
    execute $policy$
      create policy documents_select_family on storage.objects
      for select to authenticated
      using (
        bucket_id = 'documents'
        and (storage.foldername(name))[1] ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
        and public.is_family_member(((storage.foldername(name))[1])::uuid)
      )
    $policy$;

    execute 'drop policy if exists documents_insert_family on storage.objects';
    execute $policy$
      create policy documents_insert_family on storage.objects
      for insert to authenticated
      with check (
        bucket_id = 'documents'
        and (storage.foldername(name))[1] ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
        and public.is_family_member(((storage.foldername(name))[1])::uuid)
      )
    $policy$;

    execute 'drop policy if exists documents_update_family on storage.objects';
    execute $policy$
      create policy documents_update_family on storage.objects
      for update to authenticated
      using (
        bucket_id = 'documents'
        and (storage.foldername(name))[1] ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
        and public.is_family_member(((storage.foldername(name))[1])::uuid)
      )
      with check (
        bucket_id = 'documents'
        and (storage.foldername(name))[1] ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
        and public.is_family_member(((storage.foldername(name))[1])::uuid)
      )
    $policy$;

    execute 'drop policy if exists documents_delete_family on storage.objects';
    execute $policy$
      create policy documents_delete_family on storage.objects
      for delete to authenticated
      using (
        bucket_id = 'documents'
        and (storage.foldername(name))[1] ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
        and public.is_family_member(((storage.foldername(name))[1])::uuid)
      )
    $policy$;
  end if;
end $$;
