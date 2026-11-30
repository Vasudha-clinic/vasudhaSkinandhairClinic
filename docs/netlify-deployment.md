# Netlify deployment guide — Vasudha Skin and Hair Clinic

Current framework: **React (Create React App) frontend** + **FastAPI backend** + Supabase Postgres.
Netlify hosts the frontend as a static site; the FastAPI backend stays a server-side deployment (it is the single submission/admin/notification handler — do not create a second backend for the same job).

## 1. Netlify settings (exact)

| Setting | Value |
|---|---|
| Base directory | `frontend` |
| Build command | `yarn build` |
| Publish directory | `frontend/build` (Netlify UI: `build` when base is `frontend`) |
| Node version | 20 (set in `netlify.toml`) |

`netlify.toml` at the repo root already sets these, blocks `/api/*` from the SPA fallback, and sends `/admin` traffic with `Cache-Control: no-store` and `noindex`.

### Netlify environment variables (Site configuration → Environment variables)
Only **one** variable belongs in Netlify — it is public by design:

- `REACT_APP_BACKEND_URL` = `https://<your-hosted-backend>` (the FastAPI server, https, no trailing slash)

**Never** put these in Netlify or any `REACT_APP_`-prefixed variable: `DATABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `RESEND_API_KEY`. They would be baked into the browser bundle.

## 2. Backend hosting (server-side runtime secrets)

Host the FastAPI app (`/app/backend`) on any long-running host (Railway/Render/Fly/VPS) and set these as its runtime secrets:

- `DATABASE_URL` — Supabase **Transaction Pooler** URI (already configured here)
- `SUPABASE_URL` — `https://<project-ref>.supabase.co`
- `SUPABASE_SERVICE_ROLE_KEY` — service_role key (server-side only)
- `ADMIN_AUTH_EMAIL` — the verified clinic Auth account the login alias maps to
- `RESEND_API_KEY`, `RESEND_FROM_EMAIL` (From must be a domain verified in Resend), `CLINIC_NOTIFICATION_EMAIL=vasudhaskinclinic@gmail.com`
- `FRONTEND_URL` / `PUBLIC_SITE_URL` — the Netlify origin (used for the `/admin` link in alert emails)
- `EMAIL_FROM_NAME=Vasudha Skin and Hair Clinic`
- Existing secrets stay as-is: `MONGO_URL`, `DB_NAME`, `JWT_SECRET`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `EMAIL_REPLY_TO`

A placeholder-only template lives at `/app/netlify.env.example`.

## 3. Supabase configuration

1. **Migration** — already applied to the clinic project. For a new project: Supabase Dashboard → SQL Editor → paste `/app/supabase/migration_forms.sql` → Run. It is non-destructive and safe to re-run (creates missing tables/columns, adds the `provider_message_id` column, creates `admin_users`, enables RLS, revokes browser-role access, and adds allowlist-only read policies).
2. **Auth URL settings** — Authentication → URL configuration:
   - Site URL: `https://<your-netlify-domain>` (or your custom domain)
   - Additional redirect URLs: add `https://<your-netlify-domain>/admin` and `/admin/login`
3. **Admin provisioning (private, no seeded password)** — provision the clinic Auth account via a one-off script using the service key (`/app/backend/provision_admin.py` after credentials are added):
   - Creates the user with `email_confirm: true` and no password, then generates an **invite link**.
   - The clinic owner opens the invite link once and sets their own password. Nothing is hardcoded or seeded.
   - The script then inserts the Auth user ID into `public.admin_users` (the allowlist).

## 4. Retry-job configuration

- **Long-running backend (recommended):** no external retry job is needed — the API process retries pending/failed alerts in the background with backoff on every attempt, re-drives unsent alerts on startup, and bounds retries to Resend's 24-hour deduplication window. Exhausted failures appear as `failed` rows in `public.email_notifications` (visible in the admin dashboard notification badge).
- **If the backend is ever made serverless:** add a Supabase `pg_cron` job as the sweeper:
  ```sql
  create extension if not exists pg_cron;
  select cron.schedule('vasudha-alert-sweep', '*/5 * * * *', $$
    update public.email_notifications
       set updated_at = now()
     where status in ('pending','retrying')
       and received_at > now() - interval '24 hours'
  $$);
  ```
  (The sweep narks stale rows for the app's next invocation to re-drive; keep it only as a fallback.)

## 5. Verify before go-live

- Direct visits and refreshes on `https://<site>/admin` and `/admin/login` (SPA fallback returns `index.html`); `/api/*` on the Netlify origin returns 404 (it must never fall through to the SPA shell).
- Production env values only on the production Netlify site; preview deploys must not point at the production database or send clinic alerts (use a separate Supabase project or preview branch values).
- Do not publish to production without the clinic owner's approval.
