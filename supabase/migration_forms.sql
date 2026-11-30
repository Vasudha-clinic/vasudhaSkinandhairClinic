-- ===========================================================================
-- Vasudha Skin and Hair Clinic — forms migration (NON-DESTRUCTIVE, re-runnable)
-- Run once in: Supabase Dashboard → SQL Editor → New query → paste → Run
-- Creates any missing tables/columns, enables Row Level Security, and removes
-- any direct browser (anon/authenticated) access so only the server can write.
-- No existing rows, tables or columns are dropped or overwritten.
-- ===========================================================================

create extension if not exists pgcrypto;

-- ---------------------------------------------------------------------------
-- 1. Appointments (reused if it already exists)
-- ---------------------------------------------------------------------------
create table if not exists public.appointments (
  id uuid primary key default gen_random_uuid(),
  created_at timestamptz not null default now()
);

alter table public.appointments add column if not exists submission_id     text;
alter table public.appointments add column if not exists name              text;
alter table public.appointments add column if not exists phone             text;
alter table public.appointments add column if not exists email             text;
alter table public.appointments add column if not exists concern           text;
alter table public.appointments add column if not exists preferred_date    text;
alter table public.appointments add column if not exists preferred_session text;
alter table public.appointments add column if not exists message           text;
alter table public.appointments add column if not exists consent           boolean not null default false;
alter table public.appointments add column if not exists status            text not null default 'Pending';

-- pre-existing tables may have created_at without a default; set it non-destructively
alter table public.appointments alter column created_at set default now();
alter table public.enquiries    alter column created_at set default now();

-- the pre-existing appointments table typed created_at as a time-of-day column;
-- add a proper server-generated timestamp for sorting, counts and filters
alter table public.appointments add column if not exists submitted_at timestamptz not null default now();
alter table public.enquiries    add column if not exists submitted_at timestamptz not null default now();
create index if not exists appointments_submitted_at_idx on public.appointments (submitted_at desc);
create index if not exists enquiries_submitted_at_idx    on public.enquiries (submitted_at desc);
-- backfill any pre-existing rows once (non-destructive)
update public.appointments set submitted_at = now() where submitted_at is null;
update public.enquiries    set submitted_at = now() where submitted_at is null;

-- unique per submission so a double-click or network retry cannot create a second row
create unique index if not exists appointments_submission_id_uidx
  on public.appointments (submission_id) where submission_id is not null;
create index if not exists appointments_created_at_idx on public.appointments (created_at desc);

-- ---------------------------------------------------------------------------
-- 2. Enquiries (created only if missing)
-- ---------------------------------------------------------------------------
create table if not exists public.enquiries (
  id uuid primary key default gen_random_uuid(),
  created_at timestamptz not null default now()
);

alter table public.enquiries add column if not exists submission_id text;
alter table public.enquiries add column if not exists name          text;
alter table public.enquiries add column if not exists phone         text;
alter table public.enquiries add column if not exists email         text;
alter table public.enquiries add column if not exists subject       text;
alter table public.enquiries add column if not exists message       text;
alter table public.enquiries add column if not exists status        text not null default 'New';

create unique index if not exists enquiries_submission_id_uidx
  on public.enquiries (submission_id) where submission_id is not null;
create index if not exists enquiries_created_at_idx on public.enquiries (created_at desc);

-- ---------------------------------------------------------------------------
-- 3. Email notification tracking (separate from submission status; staff can
--    see 'retrying'/'failed' rows here if an alert could not be delivered)
-- ---------------------------------------------------------------------------
create table if not exists public.email_notifications (
  id           uuid primary key default gen_random_uuid(),
  submission_id text  not null,
  reference_id  text,
  form_type     text  not null,
  status        text  not null default 'pending',
  attempts      integer not null default 0,
  last_error    text,
  received_at   timestamptz not null default now(),
  updated_at    timestamptz not null default now()
);

create unique index if not exists email_notifications_submission_id_uidx
  on public.email_notifications (submission_id);
create index if not exists email_notifications_status_idx
  on public.email_notifications (status);

-- stores the Resend message ID once the provider accepts the alert
alter table public.email_notifications add column if not exists provider_message_id text;

-- ---------------------------------------------------------------------------
-- 4. Protected admin allowlist (Supabase Auth user IDs) + DB-level read access
--    Backend enforces the allowlist on every request; these policies enforce
--    it again at the database level for any allowlisted signed-in admin.
-- ---------------------------------------------------------------------------
create table if not exists public.admin_users (
  auth_user_id uuid primary key,
  email        text not null unique,
  label        text,
  created_at   timestamptz not null default now()
);
alter table public.admin_users enable row level security;
revoke all on public.admin_users from anon, authenticated;

grant select on public.appointments, public.enquiries, public.email_notifications to authenticated;

drop policy if exists admin_read_appointments on public.appointments;
create policy admin_read_appointments on public.appointments
  for select to authenticated
  using (auth.uid() in (select auth_user_id from public.admin_users));

drop policy if exists admin_read_enquiries on public.enquiries;
create policy admin_read_enquiries on public.enquiries
  for select to authenticated
  using (auth.uid() in (select auth_user_id from public.admin_users));

drop policy if exists admin_read_notifications on public.email_notifications;
create policy admin_read_notifications on public.email_notifications
  for select to authenticated
  using (auth.uid() in (select auth_user_id from public.admin_users));

-- ---------------------------------------------------------------------------
-- 4. Lock both tables down to server access only
--    Removes any policy from earlier setups (including public INSERT) and
--    revokes all browser-role privileges. RLS stays enabled with no policies,
--    so anon/authenticated keys can never read, insert, edit or delete.
--    The backend connects with the server connection string (bypasses RLS).
-- ---------------------------------------------------------------------------
do $$
declare r record;
begin
  for r in
    select schemaname, tablename, policyname
    from pg_policies
    where schemaname = 'public'
      and tablename in ('appointments', 'enquiries', 'email_notifications')
  loop
    execute format('drop policy if exists %I on %I.%I', r.policyname, r.schemaname, r.tablename);
  end loop;
end $$;

revoke all on public.appointments        from anon, authenticated;
revoke all on public.enquiries           from anon, authenticated;
revoke all on public.email_notifications from anon, authenticated;

alter table public.appointments        enable row level security;
alter table public.enquiries           enable row level security;
alter table public.email_notifications enable row level security;
