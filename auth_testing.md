# Auth Testing Playbook — Vasudha Admin Dashboard (custom username/password JWT)

Read this file before testing the admin dashboard.

## Stack
- FastAPI backend (server.py), Supabase Postgres via DATABASE_URL (server-side only).
- Admin account table: public.admin_accounts (username unique, password_hash bcrypt, last_login_at).
- JWT HS256 with JWT_SECRET env. Access token 60 min (type=access), refresh token 7 days (type=refresh).
- Tokens returned in login response body; frontend stores them in sessionStorage and sends
  Authorization: Bearer <access_token> on every admin call.
- Brute force: 5 failed logins per "ip:admin:{username}" (Mongo login_attempts) -> 15 min lockout; cleared on success.

## Endpoints (all under /api)
- POST /api/admin/auth/login        {username, password} -> {ok, access_token, refresh_token, expires_in, user:{username}}
- POST /api/admin/auth/refresh      Bearer refresh_token -> new access token
- POST /api/admin/auth/logout       (Bearer) -> {ok:true} (client clears session)
- POST /api/admin/auth/change-password (Bearer) {current_password, new_password}
- GET  /api/admin/auth/me           (Bearer access) -> {username, role}
- GET  /api/admin/overview          (Bearer) -> counts: total/new/pending/confirmed/completed appointments + enquiries
- GET  /api/admin/appointments      (Bearer) page, per_page, q, status, date_from, date_to
- PATCH /api/admin/appointments/{id} (Bearer) {status: Pending|Confirmed|Completed|Cancelled}
- DELETE /api/admin/appointments/{id} (Bearer)
- GET  /api/admin/enquiries         (Bearer) page, per_page, q, status, date_from, date_to
- PATCH /api/admin/enquiries/{id}   (Bearer) {status: New|Contacted|Resolved}
- DELETE /api/admin/enquiries/{id}  (Bearer)
- GET  /api/admin/reports           (Bearer) period=day|week|month, date_from, date_to -> buckets + status breakdown

## Verification steps
1. Login with correct username+password -> 200, tokens returned; /api/admin/auth/me with Bearer returns username.
2. Wrong password -> 401 "Incorrect username or password". Wrong username -> 401 (same message, no user enumeration).
3. 5 wrong passwords -> 429 locked; correct password while locked -> still 429 until 15 min pass.
4. No token / garbage token on any /api/admin/* data endpoint -> 401.
5. Logout clears client session; /me after logout (token discarded) -> 401.
6. Change-password with wrong current password -> 400/401; with correct one -> ok; old password then fails, new one works.
7. Overview/list endpoints return REAL rows from public.appointments / public.enquiries (no dummy data).
8. PATCH status persists: re-GET shows the new status.
9. New public POST /api/appointments or /api/enquiries row appears in the admin list on next load.
10. DELETE removes the row (confirm dialog required in UI).
11. Reports buckets match row counts for the chosen period/filters.
