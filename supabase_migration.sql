-- ============================================================
-- Email OSINT Dashboard — Supabase Database Migration
-- Run this in: Supabase Dashboard → SQL Editor
-- ============================================================

-- Enable UUID extension
create extension if not exists "uuid-ossp";

-- ─── 1. Profiles (synced with auth.users) ────────────────
create table if not exists public.profiles (
  id uuid primary key references auth.users on delete cascade,
  email text not null,
  updated_at timestamptz default timezone('utc', now()) not null,
  created_at timestamptz default timezone('utc', now()) not null
);

alter table public.profiles enable row level security;

create policy "Users can view their own profile"
  on public.profiles for select
  using (auth.uid() = id);

create policy "Users can update their own profile"
  on public.profiles for update
  using (auth.uid() = id);

-- Auto-create profile on signup
create or replace function public.handle_new_user()
returns trigger as $$
begin
  insert into public.profiles (id, email)
  values (new.id, new.email);
  return new;
end;
$$ language plpgsql security definer;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute procedure public.handle_new_user();


-- ─── 2. Searches ─────────────────────────────────────────
create table if not exists public.searches (
  id uuid primary key default uuid_generate_v4(),
  user_id uuid references public.profiles(id) on delete set null,
  email text not null,
  status text not null default 'pending'
    check (status in ('pending', 'processing', 'completed', 'failed')),
  error_message text,
  results jsonb default '{}'::jsonb,
  created_at timestamptz default timezone('utc', now()) not null
);

alter table public.searches enable row level security;

create policy "Users can manage their own searches"
  on public.searches for all
  using (auth.uid() = user_id);

-- Allow unauthenticated searches (user_id = NULL)
create policy "Allow anonymous searches"
  on public.searches for insert
  with check (user_id is null);

create policy "Allow reading anonymous searches"
  on public.searches for select
  using (user_id is null);

create policy "Allow anonymous scan updates"
  on public.searches for update
  using (user_id is null)
  with check (user_id is null);

-- Index for performance
create index if not exists searches_user_id_idx on public.searches(user_id);
create index if not exists searches_created_at_idx on public.searches(created_at desc);


-- ─── 3. Reports ──────────────────────────────────────────
create table if not exists public.reports (
  id uuid primary key default uuid_generate_v4(),
  search_id uuid references public.searches(id) on delete cascade not null,
  file_path text,
  format text not null check (format in ('pdf', 'json', 'csv')),
  created_at timestamptz default timezone('utc', now()) not null
);

alter table public.reports enable row level security;

create policy "Users can manage reports of their own searches"
  on public.reports for all
  using (
    exists (
      select 1 from public.searches
      where searches.id = reports.search_id
        and (searches.user_id = auth.uid() or searches.user_id is null)
    )
  );


-- ─── 4. Watchlists ───────────────────────────────────────
create table if not exists public.watchlists (
  id uuid primary key default uuid_generate_v4(),
  user_id uuid references public.profiles(id) on delete cascade not null,
  email text not null,
  is_active boolean default true not null,
  last_checked_at timestamptz,
  created_at timestamptz default timezone('utc', now()) not null,
  unique (user_id, email)
);

alter table public.watchlists enable row level security;

create policy "Users can manage their own watchlist"
  on public.watchlists for all
  using (auth.uid() = user_id);


-- ─── 5. Background Jobs (Phase A) ─────────────────────────
create table if not exists public.background_jobs (
  id uuid primary key default uuid_generate_v4(),
  user_id uuid references auth.users(id) on delete cascade,
  job_type text not null check (job_type in ('bulk_scan', 'deep_pivot', 'watchlist_run', 'report_export')),
  status text not null default 'queued' check (status in ('queued', 'running', 'completed', 'failed', 'cancelled')),
  progress_current int not null default 0,
  progress_total int not null default 0,
  payload jsonb not null default '{}'::jsonb,
  result_ref jsonb,
  error_message text,
  created_at timestamptz default timezone('utc', now()) not null,
  started_at timestamptz,
  completed_at timestamptz
);

create index if not exists idx_background_jobs_user_status
  on public.background_jobs(user_id, status, created_at desc);

alter table public.background_jobs enable row level security;

create policy "Users manage own jobs"
  on public.background_jobs for all
  using (auth.uid() = user_id or user_id is null)
  with check (auth.uid() = user_id or user_id is null);


-- ─── 6. Phase B: Cases, Case Searches, Case Notes & Geocode Cache ─────────
create table if not exists public.cases (
  id uuid primary key default uuid_generate_v4(),
  user_id uuid references auth.users(id) on delete cascade,
  title text not null,
  description text not null default '',
  status text not null default 'open'
    check (status in ('open', 'in_progress', 'closed', 'archived')),
  priority text not null default 'medium'
    check (priority in ('low', 'medium', 'high', 'critical')),
  tags jsonb not null default '[]'::jsonb,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz default timezone('utc', now()) not null,
  updated_at timestamptz default timezone('utc', now()) not null
);

create index if not exists idx_cases_user_id on public.cases(user_id);
create index if not exists idx_cases_status on public.cases(status);
create index if not exists idx_cases_updated_at on public.cases(updated_at desc);

create table if not exists public.case_searches (
  case_id uuid not null references public.cases(id) on delete cascade,
  search_id uuid not null references public.searches(id) on delete cascade,
  added_by uuid references auth.users(id) on delete set null,
  notes text not null default '',
  added_at timestamptz default timezone('utc', now()) not null,
  primary key (case_id, search_id)
);

create index if not exists idx_case_searches_search_id on public.case_searches(search_id);

create table if not exists public.case_notes (
  id uuid primary key default uuid_generate_v4(),
  case_id uuid not null references public.cases(id) on delete cascade,
  user_id uuid references auth.users(id) on delete set null,
  title text not null default 'Analyst Note',
  content text not null default '',
  pinned boolean not null default false,
  created_at timestamptz default timezone('utc', now()) not null,
  updated_at timestamptz default timezone('utc', now()) not null
);

create index if not exists idx_case_notes_case_id on public.case_notes(case_id, updated_at desc);

create table if not exists public.geocode_cache (
  query_key text primary key,
  display_name text not null,
  latitude double precision not null,
  longitude double precision not null,
  country_code text,
  precision text not null default 'city'
    check (precision in ('country', 'region', 'city', 'exact')),
  provider text not null default 'offline',
  expires_at timestamptz not null default (timezone('utc', now()) + interval '30 days'),
  created_at timestamptz default timezone('utc', now()) not null
);

create index if not exists idx_geocode_cache_expires_at on public.geocode_cache(expires_at);

create or replace function public.set_updated_at()
returns trigger as $$
begin
  new.updated_at = timezone('utc', now());
  return new;
end;
$$ language plpgsql;

drop trigger if exists trg_cases_updated_at on public.cases;
create trigger trg_cases_updated_at
  before update on public.cases
  for each row execute function public.set_updated_at();

drop trigger if exists trg_case_notes_updated_at on public.case_notes;
create trigger trg_case_notes_updated_at
  before update on public.case_notes
  for each row execute function public.set_updated_at();

alter table public.cases enable row level security;
alter table public.case_searches enable row level security;
alter table public.case_notes enable row level security;
alter table public.geocode_cache enable row level security;

drop policy if exists "cases_select_own_or_guest" on public.cases;
create policy "cases_select_own_or_guest" on public.cases
  for select using (user_id is null or auth.uid() = user_id);
drop policy if exists "cases_insert_own_or_guest" on public.cases;
create policy "cases_insert_own_or_guest" on public.cases
  for insert with check (user_id is null or auth.uid() = user_id);
drop policy if exists "cases_update_own_or_guest" on public.cases;
create policy "cases_update_own_or_guest" on public.cases
  for update using (user_id is null or auth.uid() = user_id)
  with check (user_id is null or auth.uid() = user_id);
drop policy if exists "cases_delete_own_or_guest" on public.cases;
create policy "cases_delete_own_or_guest" on public.cases
  for delete using (user_id is null or auth.uid() = user_id);

drop policy if exists "case_searches_all_via_case" on public.case_searches;
create policy "case_searches_all_via_case" on public.case_searches
  for all using (
    exists (select 1 from public.cases c where c.id = case_searches.case_id and (c.user_id is null or c.user_id = auth.uid()))
  )
  with check (
    exists (select 1 from public.cases c where c.id = case_searches.case_id and (c.user_id is null or c.user_id = auth.uid()))
  );

drop policy if exists "case_notes_all_via_case" on public.case_notes;
create policy "case_notes_all_via_case" on public.case_notes
  for all using (
    exists (select 1 from public.cases c where c.id = case_notes.case_id and (c.user_id is null or c.user_id = auth.uid()))
  )
  with check (
    exists (select 1 from public.cases c where c.id = case_notes.case_id and (c.user_id is null or c.user_id = auth.uid()))
  );

drop policy if exists "geocode_cache_select_all" on public.geocode_cache;
create policy "geocode_cache_select_all" on public.geocode_cache for select using (true);
drop policy if exists "geocode_cache_insert_all" on public.geocode_cache;
create policy "geocode_cache_insert_all" on public.geocode_cache for insert with check (true);
drop policy if exists "geocode_cache_update_all" on public.geocode_cache;
create policy "geocode_cache_update_all" on public.geocode_cache for update using (true) with check (true);
