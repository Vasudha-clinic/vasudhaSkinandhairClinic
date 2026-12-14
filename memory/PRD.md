# PRD — Vasudha Skin and Hair Clinic Website

## Original Problem Statement
Build a complete, functional, multi-page dermatology clinic website for Vasudha Skin and Hair Clinic (Muralinagar, Visakhapatnam) that builds trust, highlights services, introduces the doctor professionally, and makes it easy for patients to book appointments or contact the clinic. Design: clean, elegant, modern, professional; soft beige/ivory/white, muted rose, subtle earthy tones; premium but welcoming (not high-end spa); fast-loading, mobile responsive, SEO basics.

## Assets Provided (verified)
- Clinic logo (used in header, footer, favicon mark)
- Dr. Vasudha's photograph (About page only)
- Business card (address, phone, email)
- Dr. Vasudha Varada's CV (education, experience, achievements, publication)
- Google Maps place link (coordinates 17.7481451, 83.2599816)
- Instagram profile URL

## Architecture
- Frontend: React (CRA + craco), Tailwind, framer-motion (masked hero reveal, scroll reveals, parallax), lenis (momentum scroll), react-fast-marquee, react-helmet-async (per-route meta), sonner (toasts), shadcn/ui.
- Backend: FastAPI on 0.0.0.0:8001 (/api prefix), MongoDB via motor (DB_NAME env).
  - POST /api/enquiries — saves enquiry/appointment + emails clinic via Emergent managed Resend
  - GET /api/services — active services for public pages
  - JWT admin auth (/api/auth/login|logout|me|refresh, bcrypt, brute-force lockout)
  - Admin: GET/PATCH /api/admin/enquiries, CRUD /api/admin/services
  - Seeds: admin user + 8 services (idempotent)
- SEO: static head (title/description/OG/Twitter/JSON-LD MedicalBusiness), robots.txt (with AI-crawler group), llms.txt, favicon.svg, per-route Helmet meta. Canonical/og:url/sitemap omitted until a production domain is confirmed.

## User Personas
- Patient: wants to find services, trust the doctor, book an appointment or ask a question.
- Clinic owner (admin): reviews enquiries, marks them reviewed, edits services.

## Core Requirements (static)
1. Header: logo left, nav (Home, About, Services, Contact Us), Book an Appointment button.
2. Hero: clinic image, headline "Healthy Skin. Beautiful Hair. Confident You.", intro, Book + WhatsApp CTAs.
3. About the clinic section + Know More; Services card grid with images; Clinic Highlights; Appointment CTA.
4. About page: doctor photo, CV-based profile, qualifications, experience, achievements, publication. No invented facts.
5. Services page: editable service cards (DB-backed).
6. Contact page: address, phone, email, Google Maps embed, enquiry form (Name, Mobile, Email, Service, Message) + confirmation.
7. Floating WhatsApp button (wa.me/917842737710); appointment booking form flow (/book + home panel).
8. Footer: logo, intro, quick links, contact, Instagram/Facebook(email icon)/mail, copyright.

## Implemented (2026-11-10)
- All pages: Home, About, Services, Contact, Book, Admin dashboard (login, enquiries, service editor).
- Enquiry + appointment forms save to DB, email the clinic inbox, show confirmation.
- JWT admin auth with brute-force lockout; services editable add/remove/modify with visibility toggle.
- SEO head, JSON-LD, robots.txt, llms.txt, favicon, per-route meta; reduced-motion respected.
- Brand system: ivory/white base, coral #E8785A, sage #6B8E7B, gold #C5A880; Cormorant Garamond + Manrope.
- Update 1 (same day): refreshed logo asset, white header background, About-clinic image swapped to a clinic consultation photo, NMC-aligned Privacy Policy and Terms & Conditions pages (linked in header nav, mobile menu and footer), hero copy separators cleaned.
- Update 2 (2026-11-17): reusable appointment popup modal (auto-shows once per session 5s after entry, sessionStorage suppression, consent checkbox, inline validation, focus trap, scroll lock, Escape/backdrop/red-X close); all Book CTAs (header, mobile menu, hero, service cards, services/about CTAs, home panel, footer) open the same modal; appointments saved to the existing enquiries collection (status Pending, source "Website appointment popup", preferred_session, consent); laser treatments removed from DB, seeds, marquee, copy and meta; verified Google share link on Get Directions + View Google Business Profile CTAs; Facebook page linked; consultation hours displayed on Contact, footer, Book page and home panel.
- Update 3 (same day): hero image swapped to a simple, realistic clinic examination room; About-the-Clinic image swapped to a clean clinic waiting-room interior; About page doctor photo replaced with the updated desk portrait (optimized 190KB, centre-cropped in the arch frame).
- Update 4 (2026-11-17): clinic email updated to vasudhaskinclinic@gmail.com everywhere public (contact page, footer, Privacy/Terms, JSON-LD, llms.txt); About-page doctor photo background replaced with a clean clinic consultation room via AI image editing (face and identity preserved).
- Update 5 (2026-11-17): "Our Dermatology Expertise" subsection added to the About page (three cards: Medical Dermatology, Cosmetic Dermatology, Hair & Scalp Treatments with icons and treatment lists); Home navigation item highlighted with a burnt-orange (#E88A32) ribbon and white text on desktop and mobile menus.
- Update 6 (same day): expertise cards upgraded — every treatment now has a short patient-friendly description under its name; section retitled "Specialized Dermatology Treatments / Our Areas of Expertise"; Home ribbon recoloured to #D97732.
- Update 7 (same day): Services page rebuilt as tab-based treatment browser (Medical Dermatology, Cosmetic Dermatology, Hair & Scalp, Laser & Advanced) with numbered cards, per-treatment descriptions and "Enquire →" opening the appointment popup pre-filled; Laser & Advanced tab is fed dynamically by the existing services database (currently Pigmentation & Dark Spots and Anti-Ageing & Skin Rejuvenation — no invented procedures); category data single-sourced in siteConfig and shared with the About page.

## Backlog
- P0: Facebook page link (placeholder in footer); consultation hours (placeholder on Contact).
- P1: Patient testimonials section (admin-editable); gallery of clinic photos.
- P2: Canonical/sitemap/og:image once production domain confirmed; custom domain attach; deploy with bot-prerender toggle.

## Credentials
- Admin: vasudhavarada@gmail.com / VasudhaClinic@2025 (see /app/memory/test_credentials.md)

## 2026-11-24 — Treatment cleanup + header nav highlight
- Removed "Laser & Advanced" tab from Services.jsx and About.jsx (incl. DB-fed advanced items logic); only 3 tabs remain: Medical, Cosmetic, Hair & Scalp.
- Removed "Dermal Fillers" from Cosmetic (About + shared siteConfig).
- "Microneedling & RF" renamed to "Microneedling"; all radiofrequency copy removed.
- Header: active pill (#D97732, white text) now applies to Home, About, Services, Contact Us on desktop and mobile.
- Verified: no laser/RF/Dermal Filler references anywhere in frontend src/index.html; no mobile overflow-x.

## 2026-11-24 — Services cards with images
- Added a photo to every treatment card on the Services page (14 Pexels images, all verified 200 + loaded in browser).
- Cards restyled photo-led: image top (h-44, hover zoom), serial number overlaid as white pill on image — distinct from About's text-only cards.
- img field added to EXPERTISE_CATEGORIES in siteConfig.js; About ignores it (unchanged).
- Verified: 6/6 medical images loaded, no broken images, no mobile overflow-x.

## 2026-11-24 — Services page: six highlighted treatments
- Services.jsx replaced tab browser with a single grid of 6 clinic-highlighted services: Chemical Peels, Anti-Ageing Care, PRP & GFC Hair Therapy, Acne & Pimple Care, Pigmentation Correction, Hair Fall Treatments.
- Each card: image top + serial pill, name, one-line info, Enquire → (prefills appointment modal).
- About page tabbed expertise section untouched.
- Verified: 6/6 images loaded, 0 tabs remaining, no mobile overflow-x.

## 2026-11-24 — About treatment tabs: orange
- Active category tab pill in About treatments section changed from sage-dark to warm orange #D97732 (white text) for all three categories.
- Verified visually: Medical active tab orange, others white outline; cards unchanged.

## 2026-11-24 — Supabase form backend (in progress — awaiting clinic credential)
- Both public forms now route through server-side handlers to the clinic's Supabase Postgres:
  POST /api/appointments -> public.appointments (status 'Pending' forced server-side),
  POST /api/enquiries -> public.enquiries (status 'New'). Legacy Mongo enquiry endpoint replaced; Mongo mirror row keeps existing admin dashboard working; admin PATCH/dashboard untouched.
- Idempotency: frontend sends submission_id (crypto.randomUUID per attempt, reused on retry, regenerated after success); unique index on submission_id + ON CONFLICT DO NOTHING -> exactly one row, duplicate returns the original row (no second email).
- Rate limit: per-IP sliding window 5/5min on both endpoints (429 friendly copy).
- Email alerts via existing Emergent Resend proxy to ALERT_EMAIL (default vasudhaskinclinic@gmail.com), subjects per spec, body ONLY reference ID + IST time + Supabase dashboard reminder (no PII). Notification tracking in public.email_notifications (status sent/retrying/failed, attempts, stable unique key = submission_id); background retries with backoff + startup sweep; exhausted retries visible to staff in Supabase dashboard; email failure never shown to visitor as submission failure.
- Security: RLS enabled + all anon/authenticated privileges revoked + all existing policies dropped by migration; backend connects via DATABASE_URL (Supabase transaction pooler, server-side only). No form contents logged (verified).
- Files: backend/database.py (new), backend/server.py (rewritten form endpoints/notifications), frontend AppointmentForm.jsx + EnquiryForm.jsx (submission id, new endpoints, keep-values-on-failure), /app/supabase/migration_forms.sql (non-destructive, re-runnable).
- Testing: /app/backend/tests/test_forms_and_regression.py — 14/14 pass; testing agent: 100% frontend flows. Supabase-dependent assertions intentionally expect the designed 503 fail-safe until DATABASE_URL is added.
- PENDING: DATABASE_URL (Supabase Transaction Pooler URI) not yet provided -> requested via secure card; after it arrives: apply migration_forms.sql, restart, e2e test rows+emails+anon-blocked, flip 2 pytest assertions.

## 2026-11-25 — Supabase integration LIVE (verified end-to-end)
- DATABASE_URL added by owner via secure card; migration /app/supabase/migration_forms.sql applied directly through the pooler connection (apply_migration.py): 3 tables created, partial unique index on submission_id, RLS ON, zero anon/authenticated grants, zero policies.
- Fixes landed during verification: database.encode_dsn_password (password contained '@' that broke asyncpg URI parsing), ON CONFLICT partial-index syntax ("ON CONFLICT (submission_id) WHERE submission_id IS NOT NULL DO NOTHING"), auto-open popup no longer interrupts form use (isFormEngaged guard + sessionStorage flag on successful submits).
- E2E verified (test_reports/iteration_2.json, 27/27): 1 appointment row (Pending) + 1 enquiry row (New), duplicate POST returns same id + duplicated:true with no second row/alert, email_notifications status=sent via Resend (202), alert subjects exact, no PII in alert body (reference ID + IST + Supabase dashboard reminder only), email-failure path keeps the saved row, rate limiter 429, admin/services regression pass, /book + /contact UI flows pass on desktop+mobile.
- Modal race fix verified (iteration_3.json, 4/4): no popup during form use, auto-open still works once per session when idle, close button + sessionStorage suppress re-appearance.
- Alert destination: ALERT_EMAIL env (default vasudhaskinclinic@gmail.com). Legacy Mongo admin dashboard intact via best-effort mirror rows.
- Not verifiable: real anon-key browser access to Supabase (no anon key issued; covered by privilege-state checks), reading the clinic Gmail inbox directly (verified via Resend 202 + notification rows). Two synthetic verification emails were sent to the clinic inbox during testing.

## 2026-11-30 — Resend alerts + Supabase Auth admin + Netlify prep (awaiting creds)
- Alerts: dual-mode sender (direct Resend via RESEND_API_KEY/RESEND_FROM_EMAIL with Idempotency-Key 'vasudha-alert-<sid>' + message-ID persistence; Emergent proxy fallback live today). Recipient CLINIC_NOTIFICATION_EMAIL (default vasudhaskinclinic@gmail.com). Pending notification now recorded in the SAME transaction as the submission; retries bounded to Resend's 24h dedup window (past it -> 'failed' for admin review); email body = submission type + reference ID + IST time + link to protected /admin (FRONTEND_URL) — zero PII.
- Admin: /admin/login (identifier accepts alias 'vasudhaskinandhairclinic' -> mapped server-side to ADMIN_AUTH_EMAIL; Supabase Auth GoTrue password grant via service key) + rebuilt /admin (read-only Appointments/Enquiries tabs, 4 rolling count cards from created_at over whole table, search name/phone/email, status + date filters, server-side pagination, 30s auto-refresh + manual refresh + last-updated IST + stale indicator, logout clears state, Cache-Control no-store, no delete/export). Allowlist public.admin_users keyed by Auth user ID enforced at API AND DB level (RLS policies for authenticated admins).
- Migration v2 applied: provider_message_id column, admin_users table + allowlist read policies, appointments.created_at default now() (pre-existing table had no default — fixed NotNullViolation).
- Frontend: AdminLogin.jsx new; Admin.jsx rebuilt; /admin/login route added; legacy Mongo admin endpoints intact but unrouted.
- Netlify prep: /app/netlify.toml (CRA build, SPA fallback that 404s /api/*, no-store headers on /admin*), /app/netlify.env.example (placeholder-only), /app/docs/netlify-deployment.md (exact settings, Supabase Auth URL config, provisioning, pg_cron fallback for retries). NOT published — awaiting owner approval.
- Tests: pytest.ini forces serial (-n0) — xdist parallel workers caused TestCleanup to race pipeline tests (false 0-row reads). Full suite 39/39 green across consecutive runs (tests/test_forms_and_regression.py 15, test_admin_and_notify.py 12, test_e2e_supabase.py 12). Alert 'retrying' under proxy 429 bursts is designed behavior; all test alerts eventually delivered.
- PENDING creds (requested via secure card): SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, ADMIN_AUTH_EMAIL, RESEND_API_KEY, RESEND_FROM_EMAIL. Until set: admin endpoints 503 fail-safe; alerts use the managed proxy. After: provision Auth user (no seeded password — invite link), insert allowlist row, full admin e2e + direct-Resend verification, then finish.

## 2026-11-30 — COMPLETE: Resend alerts + Supabase Auth admin + Netlify prep (verified)
- Credentials added by owner; admin account provisioned (existing Auth user vasudhaskinclinic@gmail.com allowlisted; password-recovery email sent so the owner sets their own password — nothing seeded). SUPABASE_URL auto-normalised from a pasted connection string (_supabase_project_url).
- Full E2E verified (iteration_5, 100%): qaF- appointment + enquiry -> exactly 1 row each (Pending/New, uuid + submitted_at), same-transaction notifications -> sent with provider_message_id in ~5s; duplicate -> same id + duplicated:true + no second alert; alias login wrong-password -> 401; temp user 403-before/200-after allowlist; submissions/stats 200 newest-first with no-store; no-token/garbage-token -> 401; dashboard UI desktop+mobile (tabs, 4 cards, search/status/date filters, pagination, loading/empty states, refresh, logout clears session); public.pages unaffected.
- Fixes during verification: submitted_at timestamptz (pre-existing appointments table had created_at as a time-only column — sort/count/filter migrated to submitted_at, backfilled, non-destructive), LocalProtocolError on empty Bearer (header omitted when no token), httpx retries in _verify_admin_token for pod DNS blips, proxy fallback on Resend 401/403/404, no-cross-tab-bleed + loading indicator in the dashboard.
- FINAL: pytest 39/39 green (serial via pytest.ini). Supabase final state: 1 real appointment (Renuka — preserved), 0 enquiries, 1 sent notification, 1 admin_users row (owner). Alert delivery currently via the Emergent proxy fallback — direct api.resend.com 403s because the RESEND_FROM_EMAIL domain is not verified in the owner's Resend account (owner action item).
- Netlify: NOT published (owner approval pending). Direct-nav-on-Netlify untested until deployed — SPA fallback rules + no-store headers are configured in netlify.toml.

## 2026-12-03 — Five fixes verified (forms/CORS, images, dropdowns, modal scroll)
- ROOT CAUSE (forms not saving + "broken" homepage images on Netlify): CORS_ORIGINS env pinned to the Emergent preview origin only — browsers blocked every API call from the Netlify origin (forms failed; services grid empty). Fix: allow_origin_regex now also allows https://*.netlify.app (+ vercel/pages.dev/emergentagent.com); preflight verified 200 with ACAO echoed. For a custom domain, add it to CORS_ORIGINS.
- Images: all 7 DB service images (Unsplash) return 200; homepage 6/6 cards render loaded images; ServiceCard has an onError sage-icon fallback; no missing assets found. The "broken images" were the CORS-blocked API.
- Dropdowns: siteConfig APPOINTMENT_CONCERNS (19: General Consultation first + all approved services/concerns, DB-seed variants canonicalised via _CONCERN_CANONICAL, no laser) and ENQUIRY_SERVICES (8: General first, services only, Other last). Backend accepts/saves every value exactly (verified). CRITICAL null-safety fix in _norm (URLSearchParams.get returns null → /contact crashed via ErrorBoundary) — keep `(label || "")`.
- Modal scrolling: background locked via html+body overflow:hidden + Lenis stop (position:fixed broke Lenis scroll state — reverted); popup body min-h-0 overflow-y-auto overscroll-contain; header shrink-0 (close always visible); viewport meta interactive-widget=resizes-content + safe-area padding (keyboard); scroll position preserved naturally (desktop 500->500, mobile 800->800).
- Verified: 4 qa6- submissions (2 appointments incl. General Consultation + Vitiligo & Pigment Disorders; 2 enquiries incl. General Consultation + Other) -> exactly 1 row each, exact values saved, notifications sent with provider_message_id; duplicate -> same id duplicated:true; 39/39 pytest; iteration_6 100% both.
- NOT verifiable from here: a real Netlify deploy (publishing needs owner approval) — CORS/config verified by simulated Netlify origins; images verified host-independent (absolute Pexels/Unsplash URLs).
- Supabase final state: 2 real visitor appointments preserved (Renuka, laya), 0 enquiries, 2 sent notifications, 1 admin_users row.

## 2026-12-14 — Admin dashboard REBUILT from scratch (username/password JWT)
- Owner requested a full admin rebuild: old login "displaying incorrect details". Public website untouched (verified by testing agent regression).
- Auth: new public.admin_accounts table (migration_admin_v3.sql, RLS on, zero public grants); username + bcrypt password; JWT HS256 access (60 min) + refresh (7 days) via Bearer; brute-force lockout 5 fails/IP+username → 15 min (short passwords also count — fixed a 422-validation bypass); seeded ONCE from ADMIN_USERNAME/ADMIN_INITIAL_PASSWORD env, never re-reconciled; in-app Change Password dialog.
- REMOVED: legacy Mongo admin (/api/auth/login etc., seed_admin, users index) and Supabase-Auth alias admin (_verify_admin_token, allowlist flow, /admin/submissions, /admin/stats). Old routes intentionally gone.
- Dashboard (Admin.jsx + pages/admin/*): dark sidebar (#1D2823, off-canvas drawer on mobile), Overview (6 stat cards: total/new-7d/pending/confirmed/completed appointments + total enquiries; upcoming schedule + recent enquiries widgets), Appointments & Enquiries (table desktop / cards mobile, search, status + date filters, inline status select with optimistic update + revert, detail dialog, delete with AlertDialog confirm, server pagination, 30s auto-refresh), Reports (day/week/month/all + custom range, status breakdowns, session split, top concerns, day-series bars, print).
- Data: real Supabase rows only (7 appointments, 2 enquiries; no dummy data; real rows preserved). No payment functionality anywhere.
- Verification: pytest 45/45; testing agent iteration_7 100% after fixing a CRITICAL RecordsSection path bug (missing /admin/ prefix → 405; 3 lines fixed); lockout, 401 gating, status persistence, deletes, change-password, mobile drawer, public-site regression all verified. Screenshots: login, overview, appointments (7 rows), mobile.
- SQLAlchemy gotcha hit twice: Row needs .mappings() for string-key access (admin_login, change-password, delete RETURNING).
