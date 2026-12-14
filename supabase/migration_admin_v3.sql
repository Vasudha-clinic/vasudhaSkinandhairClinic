-- ===========================================================================
-- Vasudha Skin and Hair Clinic — admin dashboard v3 (NON-DESTRUCTIVE, re-runnable)
-- Adds the new username/password admin account table for the rebuilt
-- JWT-secured admin dashboard. Nothing existing is dropped or overwritten.
-- ===========================================================================

create extension if not exists pgcrypto;

-- ---------------------------------------------------------------------------
-- Admin accounts: username + bcrypt hash. The browser can NEVER read this
-- table (RLS on, all privileges revoked) — only the backend connects to it.
-- ---------------------------------------------------------------------------
create table if not exists public.admin_accounts (
  username      text primary key,
  password_hash text not null,
  label         text,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now(),
  last_login_at timestamptz
);

alter table public.admin_accounts enable row level security;
revoke all on public.admin_accounts from anon, authenticated;
