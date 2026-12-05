-- Optional Supabase persistence schema. Apply only after selecting a project.
create table if not exists public.amae_tasks (
  id uuid primary key,
  owner_id uuid not null references auth.users(id) on delete cascade,
  description text not null,
  status text not null check (status in ('queued','running','completed','failed','awaiting_approval')),
  result jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists amae_tasks_owner_created_idx on public.amae_tasks(owner_id,created_at desc);
create table if not exists public.amae_events (
  id bigint generated always as identity primary key,
  task_id uuid not null references public.amae_tasks(id) on delete cascade,
  owner_id uuid not null references auth.users(id) on delete cascade,
  event_type text not null,
  payload jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
create index if not exists amae_events_task_created_idx on public.amae_events(task_id,created_at);
alter table public.amae_tasks enable row level security;
alter table public.amae_events enable row level security;
create policy "Users read own AMAE tasks" on public.amae_tasks for select to authenticated using ((select auth.uid())=owner_id);
create policy "Users create own AMAE tasks" on public.amae_tasks for insert to authenticated with check ((select auth.uid())=owner_id);
create policy "Users update own AMAE tasks" on public.amae_tasks for update to authenticated using ((select auth.uid())=owner_id) with check ((select auth.uid())=owner_id);
create policy "Users read own AMAE events" on public.amae_events for select to authenticated using ((select auth.uid())=owner_id);
create policy "Users create own AMAE events" on public.amae_events for insert to authenticated with check ((select auth.uid())=owner_id);
