-- =============================================================================
-- STUMAT — Production Supabase PostgreSQL Schema, RLS & Private Storage
-- Hardened per Supabase Security & Postgres Best Practices (Postgres 17)
-- =============================================================================

create extension if not exists "pgcrypto";

create schema if not exists private;
revoke all on schema private from public;
grant usage on schema private to authenticated, anon;

-- Helper: updated_at trigger
create or replace function private.handle_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at = timezone('utc', now());
  return new;
end;
$$;

-- 1. profiles (STRICTLY PRIVATE: email never exposed publicly)
create table if not exists public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  full_name text not null,
  email text not null unique,
  college_name text not null default '',
  branch text not null default 'Other',
  year_of_study text not null default '1st Year',
  bio text not null default '',
  favorite_subjects text not null default '',
  avatar_color text not null default '#dc2626',
  is_active boolean not null default true,
  notify_downloads boolean not null default true,
  notify_new_materials boolean not null default true,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

drop trigger if exists profiles_updated_at on public.profiles;
create trigger profiles_updated_at
before update on public.profiles
for each row execute function private.handle_updated_at();

-- Public safe contributor directory (ZERO email column; auto-synced from profiles)
create table if not exists public.contributor_profiles (
  id uuid primary key references public.profiles(id) on delete cascade,
  full_name text not null,
  college_name text not null default '',
  branch text not null default 'Other',
  year_of_study text not null default '1st Year',
  avatar_color text not null default '#dc2626',
  is_active boolean not null default true,
  created_at timestamptz not null default timezone('utc', now())
);

create or replace function private.sync_contributor_profile()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.contributor_profiles (id, full_name, college_name, branch, year_of_study, avatar_color, is_active, created_at)
  values (new.id, new.full_name, new.college_name, new.branch, new.year_of_study, new.avatar_color, new.is_active, new.created_at)
  on conflict (id) do update set
    full_name = excluded.full_name,
    college_name = excluded.college_name,
    branch = excluded.branch,
    year_of_study = excluded.year_of_study,
    avatar_color = excluded.avatar_color,
    is_active = excluded.is_active;
  return new;
end;
$$;

drop trigger if exists profiles_sync_contributor on public.profiles;
create trigger profiles_sync_contributor
after insert or update on public.profiles
for each row execute function private.sync_contributor_profile();

-- 2. colleges
create table if not exists public.colleges (
  id uuid primary key default gen_random_uuid(),
  name text not null unique,
  code text not null default '',
  city text not null default '',
  state text not null default '',
  is_active boolean not null default true,
  created_at timestamptz not null default timezone('utc', now())
);

-- 3. departments
create table if not exists public.departments (
  id uuid primary key default gen_random_uuid(),
  name text not null unique,
  code text not null default '',
  description text not null default '',
  is_active boolean not null default true,
  created_at timestamptz not null default timezone('utc', now())
);

-- 4. subjects
create table if not exists public.subjects (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  code text not null default '',
  department_name text not null default '',
  semester text not null default '',
  is_active boolean not null default true,
  created_at timestamptz not null default timezone('utc', now()),
  unique (name, department_name)
);

-- 5. materials (defaults to 'approved' for instant publishing per user request)
create table if not exists public.materials (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles(id) on delete cascade,
  student_name text not null,
  college_name text not null,
  branch text not null,
  year_of_study text not null,
  subject_name text not null,
  subject_code text not null default '',
  semester text not null default 'Semester 1',
  unit_number text not null,
  material_type text not null,
  material_title text not null,
  description text not null default '',
  upload_year integer not null default extract(year from timezone('utc', now()))::int,
  file_path text not null,
  file_name text not null,
  file_size bigint not null default 0 check (file_size >= 0 and file_size <= 26214400),
  mime_type text not null default 'application/octet-stream',
  approval_status text not null default 'approved' check (approval_status in ('pending', 'approved', 'rejected')),
  rejection_reason text not null default '',
  reviewed_by uuid references public.profiles(id) on delete set null,
  reviewed_at timestamptz,
  download_count integer not null default 0,
  view_count integer not null default 0,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

drop trigger if exists materials_updated_at on public.materials;
create trigger materials_updated_at
before update on public.materials
for each row execute function private.handle_updated_at();

-- 6. bookmarks
create table if not exists public.bookmarks (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles(id) on delete cascade,
  material_id uuid not null references public.materials(id) on delete cascade,
  created_at timestamptz not null default timezone('utc', now()),
  unique (user_id, material_id)
);

-- 7. comments
create table if not exists public.comments (
  id uuid primary key default gen_random_uuid(),
  material_id uuid not null references public.materials(id) on delete cascade,
  user_id uuid not null references public.profiles(id) on delete cascade,
  content text not null check (char_length(content) between 1 and 2000),
  helpful_count integer not null default 0,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create table if not exists public.comment_helpful_votes (
  id uuid primary key default gen_random_uuid(),
  comment_id uuid not null references public.comments(id) on delete cascade,
  user_id uuid not null references public.profiles(id) on delete cascade,
  created_at timestamptz not null default timezone('utc', now()),
  unique (comment_id, user_id)
);

-- 8. ratings
create table if not exists public.ratings (
  id uuid primary key default gen_random_uuid(),
  material_id uuid not null references public.materials(id) on delete cascade,
  user_id uuid not null references public.profiles(id) on delete cascade,
  score integer not null check (score between 1 and 5),
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now()),
  unique (material_id, user_id)
);

-- 9. notifications
create table if not exists public.notifications (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles(id) on delete cascade,
  type text not null default 'info',
  title text not null,
  message text not null,
  link text not null default '',
  is_read boolean not null default false,
  created_at timestamptz not null default timezone('utc', now())
);

-- 10. reports
create table if not exists public.reports (
  id uuid primary key default gen_random_uuid(),
  material_id uuid not null references public.materials(id) on delete cascade,
  reporter_id uuid not null references public.profiles(id) on delete cascade,
  reason text not null,
  details text not null default '',
  status text not null default 'open' check (status in ('open', 'reviewed', 'resolved', 'dismissed')),
  admin_note text not null default '',
  resolved_by uuid references public.profiles(id) on delete set null,
  resolved_at timestamptz,
  created_at timestamptz not null default timezone('utc', now())
);

-- 11. admin_roles
create table if not exists public.admin_roles (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null unique references public.profiles(id) on delete cascade,
  role text not null default 'admin' check (role in ('admin', 'super_admin', 'moderator')),
  assigned_by uuid references public.profiles(id) on delete set null,
  created_at timestamptz not null default timezone('utc', now())
);

-- 12. downloads
create table if not exists public.downloads (
  id uuid primary key default gen_random_uuid(),
  material_id uuid not null references public.materials(id) on delete cascade,
  user_id uuid not null references public.profiles(id) on delete cascade,
  created_at timestamptz not null default timezone('utc', now())
);

-- Supporting tables
create table if not exists public.announcements (
  id uuid primary key default gen_random_uuid(),
  title text not null,
  message text not null,
  target_branch text not null default 'ALL',
  recipients_count integer not null default 0,
  created_by uuid not null references public.profiles(id) on delete cascade,
  created_at timestamptz not null default timezone('utc', now())
);

create table if not exists public.user_views (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles(id) on delete cascade,
  material_id uuid not null references public.materials(id) on delete cascade,
  viewed_at timestamptz not null default timezone('utc', now()),
  unique (user_id, material_id)
);

create table if not exists public.activity_logs (
  id uuid primary key default gen_random_uuid(),
  actor_id uuid references public.profiles(id) on delete set null,
  actor_name text not null default 'System',
  action text not null,
  entity_type text not null default '',
  entity_id text not null default '',
  summary text not null,
  created_at timestamptz not null default timezone('utc', now())
);

-- Performance indexes (including FK columns)
create index if not exists idx_materials_status on public.materials(approval_status);
create index if not exists idx_materials_user on public.materials(user_id);
create index if not exists idx_materials_reviewed_by on public.materials(reviewed_by);
create index if not exists idx_materials_branch on public.materials(branch);
create index if not exists idx_materials_subject on public.materials(subject_name);
create index if not exists idx_materials_college on public.materials(college_name);
create index if not exists idx_materials_year on public.materials(year_of_study);
create index if not exists idx_materials_unit on public.materials(unit_number);
create index if not exists idx_materials_type on public.materials(material_type);
create index if not exists idx_materials_upload_year on public.materials(upload_year);
create index if not exists idx_materials_created_at on public.materials(created_at desc);
create index if not exists idx_materials_downloads on public.materials(download_count desc);
create index if not exists idx_bookmarks_user on public.bookmarks(user_id);
create index if not exists idx_bookmarks_material on public.bookmarks(material_id);
create index if not exists idx_comments_material on public.comments(material_id);
create index if not exists idx_comments_user on public.comments(user_id);
create index if not exists idx_comment_votes_user on public.comment_helpful_votes(user_id);
create index if not exists idx_ratings_material on public.ratings(material_id);
create index if not exists idx_ratings_user on public.ratings(user_id);
create index if not exists idx_notifications_user on public.notifications(user_id, is_read, created_at desc);
create index if not exists idx_reports_status on public.reports(status);
create index if not exists idx_reports_material on public.reports(material_id);
create index if not exists idx_reports_reporter on public.reports(reporter_id);
create index if not exists idx_reports_resolved_by on public.reports(resolved_by);
create index if not exists idx_admin_roles_assigned_by on public.admin_roles(assigned_by);
create index if not exists idx_downloads_material on public.downloads(material_id);
create index if not exists idx_downloads_user on public.downloads(user_id);
create index if not exists idx_announcements_created_by on public.announcements(created_by);
create index if not exists idx_user_views_material on public.user_views(material_id);
create index if not exists idx_activity_actor on public.activity_logs(actor_id);
create index if not exists idx_activity_created_at on public.activity_logs(created_at desc);

-- Private admin helper (non-exposed schema, fixed search_path)
create or replace function private.is_admin(uid uuid default null)
returns boolean
language sql
security definer
stable
set search_path = ''
as $$
  select exists (
    select 1 from public.admin_roles
    where user_id = coalesce(uid, (select auth.uid()))
  );
$$;

revoke execute on function private.is_admin(uuid) from public;
grant execute on function private.is_admin(uuid) to authenticated, anon;

-- Auto-create profile on Supabase Auth signup
create or replace function private.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.profiles (id, full_name, email, college_name, branch, year_of_study, avatar_color)
  values (
    new.id,
    coalesce(nullif(new.raw_user_meta_data->>'full_name', ''), split_part(new.email, '@', 1)),
    new.email,
    coalesce(new.raw_user_meta_data->>'college_name', ''),
    coalesce(nullif(new.raw_user_meta_data->>'branch', ''), 'Other'),
    coalesce(nullif(new.raw_user_meta_data->>'year_of_study', ''), '1st Year'),
    coalesce(nullif(new.raw_user_meta_data->>'avatar_color', ''), '#dc2626')
  )
  on conflict (id) do nothing;
  return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
after insert on auth.users
for each row execute function private.handle_new_user();

-- Explicit safe grants for Data API (RLS protects every row)
grant usage on schema public to anon, authenticated;
grant select on public.colleges, public.departments, public.subjects, public.materials, public.ratings, public.comments, public.contributor_profiles to anon, authenticated;
grant insert, update, delete on public.colleges, public.departments, public.subjects, public.materials, public.ratings, public.comments, public.comment_helpful_votes, public.bookmarks, public.notifications, public.reports, public.admin_roles, public.downloads, public.announcements, public.user_views, public.activity_logs to authenticated;
grant select on public.profiles, public.bookmarks, public.notifications, public.reports, public.admin_roles, public.downloads, public.announcements, public.user_views, public.activity_logs, public.comment_helpful_votes to authenticated;
grant update on public.profiles to authenticated;

-- Enable RLS on ALL tables in public
alter table public.profiles enable row level security;
alter table public.contributor_profiles enable row level security;
alter table public.colleges enable row level security;
alter table public.departments enable row level security;
alter table public.subjects enable row level security;
alter table public.materials enable row level security;
alter table public.bookmarks enable row level security;
alter table public.comments enable row level security;
alter table public.comment_helpful_votes enable row level security;
alter table public.ratings enable row level security;
alter table public.notifications enable row level security;
alter table public.reports enable row level security;
alter table public.admin_roles enable row level security;
alter table public.downloads enable row level security;
alter table public.announcements enable row level security;
alter table public.user_views enable row level security;
alter table public.activity_logs enable row level security;

-- =============================================================================
-- RLS Policies (Explicit TO roles + cached (select auth.uid()) + USING/WITH CHECK)
-- =============================================================================

-- profiles
create policy "profiles_select_own_or_admin" on public.profiles
  for select to authenticated
  using (id = (select auth.uid()) or private.is_admin());
create policy "profiles_update_own_or_admin" on public.profiles
  for update to authenticated
  using (id = (select auth.uid()) or private.is_admin())
  with check (id = (select auth.uid()) or private.is_admin());

-- contributor_profiles (NO email column)
create policy "contributor_profiles_select_public" on public.contributor_profiles
  for select to anon, authenticated
  using (is_active = true);

-- colleges
create policy "colleges_select_public" on public.colleges
  for select to anon, authenticated using (true);
create policy "colleges_insert_auth" on public.colleges
  for insert to authenticated with check (private.is_admin() or is_active = true);
create policy "colleges_update_admin" on public.colleges
  for update to authenticated using (private.is_admin()) with check (private.is_admin());
create policy "colleges_delete_admin" on public.colleges
  for delete to authenticated using (private.is_admin());

-- departments
create policy "departments_select_public" on public.departments
  for select to anon, authenticated using (true);
create policy "departments_admin_insert" on public.departments
  for insert to authenticated with check (private.is_admin());
create policy "departments_admin_update" on public.departments
  for update to authenticated using (private.is_admin()) with check (private.is_admin());
create policy "departments_admin_delete" on public.departments
  for delete to authenticated using (private.is_admin());

-- subjects
create policy "subjects_select_public" on public.subjects
  for select to anon, authenticated using (true);
create policy "subjects_insert_auth" on public.subjects
  for insert to authenticated with check (private.is_admin() or is_active = true);
create policy "subjects_admin_update" on public.subjects
  for update to authenticated using (private.is_admin()) with check (private.is_admin());
create policy "subjects_admin_delete" on public.subjects
  for delete to authenticated using (private.is_admin());

-- materials
create policy "materials_select_anon" on public.materials
  for select to anon using (approval_status = 'approved');
create policy "materials_select_auth" on public.materials
  for select to authenticated
  using (approval_status = 'approved' or user_id = (select auth.uid()) or private.is_admin());
create policy "materials_insert_auth" on public.materials
  for insert to authenticated
  with check (user_id = (select auth.uid()) and approval_status in ('approved', 'pending'));
create policy "materials_update_own_or_admin" on public.materials
  for update to authenticated
  using (user_id = (select auth.uid()) or private.is_admin())
  with check (user_id = (select auth.uid()) or private.is_admin());
create policy "materials_delete_own_or_admin" on public.materials
  for delete to authenticated
  using (user_id = (select auth.uid()) or private.is_admin());

-- bookmarks
create policy "bookmarks_select_own" on public.bookmarks
  for select to authenticated using (user_id = (select auth.uid()));
create policy "bookmarks_insert_own" on public.bookmarks
  for insert to authenticated with check (user_id = (select auth.uid()));
create policy "bookmarks_delete_own" on public.bookmarks
  for delete to authenticated using (user_id = (select auth.uid()));

-- comments
create policy "comments_select_public" on public.comments
  for select to anon, authenticated
  using (exists (select 1 from public.materials m where m.id = material_id and m.approval_status = 'approved'));
create policy "comments_insert_auth" on public.comments
  for insert to authenticated with check (user_id = (select auth.uid()));
create policy "comments_update_own_or_admin" on public.comments
  for update to authenticated
  using (user_id = (select auth.uid()) or private.is_admin())
  with check (user_id = (select auth.uid()) or private.is_admin());
create policy "comments_delete_own_or_admin" on public.comments
  for delete to authenticated
  using (user_id = (select auth.uid()) or private.is_admin());

-- comment_helpful_votes
create policy "comment_votes_select_auth" on public.comment_helpful_votes
  for select to authenticated using (user_id = (select auth.uid()));
create policy "comment_votes_insert_own" on public.comment_helpful_votes
  for insert to authenticated with check (user_id = (select auth.uid()));
create policy "comment_votes_delete_own" on public.comment_helpful_votes
  for delete to authenticated using (user_id = (select auth.uid()));

-- ratings
create policy "ratings_select_public" on public.ratings
  for select to anon, authenticated using (true);
create policy "ratings_insert_own" on public.ratings
  for insert to authenticated with check (user_id = (select auth.uid()));
create policy "ratings_update_own" on public.ratings
  for update to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy "ratings_delete_own" on public.ratings
  for delete to authenticated using (user_id = (select auth.uid()));

-- notifications
create policy "notifications_select_own" on public.notifications
  for select to authenticated using (user_id = (select auth.uid()));
create policy "notifications_insert_auth" on public.notifications
  for insert to authenticated with check (private.is_admin() or user_id = (select auth.uid()));
create policy "notifications_update_own" on public.notifications
  for update to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
create policy "notifications_delete_own" on public.notifications
  for delete to authenticated using (user_id = (select auth.uid()));

-- reports
create policy "reports_insert_own" on public.reports
  for insert to authenticated with check (reporter_id = (select auth.uid()));
create policy "reports_select_own_or_admin" on public.reports
  for select to authenticated using (reporter_id = (select auth.uid()) or private.is_admin());
create policy "reports_admin_update" on public.reports
  for update to authenticated using (private.is_admin()) with check (private.is_admin());

-- admin_roles
create policy "admin_roles_select_own_or_admin" on public.admin_roles
  for select to authenticated using (user_id = (select auth.uid()) or private.is_admin());
create policy "admin_roles_insert_admin" on public.admin_roles
  for insert to authenticated with check (private.is_admin());
create policy "admin_roles_update_admin" on public.admin_roles
  for update to authenticated using (private.is_admin()) with check (private.is_admin());
create policy "admin_roles_delete_admin" on public.admin_roles
  for delete to authenticated using (private.is_admin());

-- downloads
create policy "downloads_select_own_or_admin" on public.downloads
  for select to authenticated using (user_id = (select auth.uid()) or private.is_admin());
create policy "downloads_insert_own" on public.downloads
  for insert to authenticated with check (user_id = (select auth.uid()));

-- announcements
create policy "announcements_select_admin" on public.announcements
  for select to authenticated using (private.is_admin());
create policy "announcements_insert_admin" on public.announcements
  for insert to authenticated with check (private.is_admin());

-- user_views
create policy "user_views_select_own" on public.user_views
  for select to authenticated using (user_id = (select auth.uid()));
create policy "user_views_insert_own" on public.user_views
  for insert to authenticated with check (user_id = (select auth.uid()));
create policy "user_views_update_own" on public.user_views
  for update to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));

-- activity_logs
create policy "activity_logs_select_admin" on public.activity_logs
  for select to authenticated using (private.is_admin());
create policy "activity_logs_insert_auth" on public.activity_logs
  for insert to authenticated with check (actor_id = (select auth.uid()) or actor_id is null);

-- =============================================================================
-- Safe Atomic RPC Functions (fixed search_path, strict auth checks)
-- =============================================================================
create or replace function public.increment_material_view(p_material_id uuid)
returns void
language plpgsql
security definer
set search_path = ''
as $$
begin
  update public.materials
  set view_count = view_count + 1
  where id = p_material_id and approval_status = 'approved';
end;
$$;

create or replace function public.record_download(p_material_id uuid)
returns integer
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_count integer;
begin
  if (select auth.uid()) is null then
    raise exception 'Authentication required';
  end if;

  if not exists (
    select 1 from public.materials
    where id = p_material_id
      and (approval_status = 'approved' or user_id = (select auth.uid()) or private.is_admin())
  ) then
    raise exception 'Material not accessible';
  end if;

  insert into public.downloads (material_id, user_id)
  values (p_material_id, (select auth.uid()));

  update public.materials
  set download_count = download_count + 1
  where id = p_material_id
  returning download_count into v_count;

  return v_count;
end;
$$;

create or replace function public.toggle_comment_helpful(p_comment_id uuid)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_uid uuid := (select auth.uid());
  v_vote_id uuid;
  v_count integer;
  v_helpful boolean;
begin
  if v_uid is null then
    raise exception 'Authentication required';
  end if;

  select id into v_vote_id
  from public.comment_helpful_votes
  where comment_id = p_comment_id and user_id = v_uid;

  if v_vote_id is not null then
    delete from public.comment_helpful_votes where id = v_vote_id;
    update public.comments set helpful_count = greatest(0, helpful_count - 1)
    where id = p_comment_id returning helpful_count into v_count;
    v_helpful := false;
  else
    insert into public.comment_helpful_votes (comment_id, user_id) values (p_comment_id, v_uid);
    update public.comments set helpful_count = helpful_count + 1
    where id = p_comment_id returning helpful_count into v_count;
    v_helpful := true;
  end if;

  return jsonb_build_object('user_helpful', v_helpful, 'helpful_count', coalesce(v_count, 0));
end;
$$;

revoke execute on function public.record_download(uuid) from public, anon;
grant execute on function public.record_download(uuid) to authenticated;
revoke execute on function public.toggle_comment_helpful(uuid) from public, anon;
grant execute on function public.toggle_comment_helpful(uuid) to authenticated;
grant execute on function public.increment_material_view(uuid) to anon, authenticated;

-- =============================================================================
-- Private Storage Bucket: study-materials (INSERT + SELECT + UPDATE + DELETE)
-- =============================================================================
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values (
  'study-materials',
  'study-materials',
  false,
  26214400,
  array[
    'application/pdf',
    'application/msword',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'application/vnd.ms-powerpoint',
    'application/vnd.openxmlformats-officedocument.presentationml.presentation'
  ]
)
on conflict (id) do update set
  public = false,
  file_size_limit = 26214400;

create policy "stumat_storage_insert_own" on storage.objects
  for insert to authenticated
  with check (
    bucket_id = 'study-materials'
    and (storage.foldername(name))[1] = (select auth.uid())::text
  );

create policy "stumat_storage_select_auth" on storage.objects
  for select to authenticated
  using (
    bucket_id = 'study-materials'
    and (
      private.is_admin()
      or (storage.foldername(name))[1] = (select auth.uid())::text
      or exists (
        select 1 from public.materials m
        where m.file_path = name and m.approval_status = 'approved'
      )
    )
  );

create policy "stumat_storage_update_own" on storage.objects
  for update to authenticated
  using (
    bucket_id = 'study-materials'
    and (private.is_admin() or (storage.foldername(name))[1] = (select auth.uid())::text)
  )
  with check (
    bucket_id = 'study-materials'
    and (private.is_admin() or (storage.foldername(name))[1] = (select auth.uid())::text)
  );

create policy "stumat_storage_delete_own" on storage.objects
  for delete to authenticated
  using (
    bucket_id = 'study-materials'
    and (private.is_admin() or (storage.foldername(name))[1] = (select auth.uid())::text)
  );
