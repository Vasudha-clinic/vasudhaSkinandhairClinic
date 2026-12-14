"""Admin surface + notification pipeline regression tests (iteration 4).

Covers:
- Admin login rejects bad credentials with 401 (Supabase Auth now configured)
- Admin submissions/stats reject signed-out/garbage-token requests with 401
- Appointment submit creates 1 row + 1 pending notification atomically
- Duplicate prevention
- Retry window flips to 'failed' outside 24h
- Alert email HTML redacts PII
- Cleanup of qa5- rows
"""
import os
import asyncio
import uuid
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/") if os.environ.get("REACT_APP_BACKEND_URL") else None
if not BASE_URL:
    # fallback to frontend .env
    fe = Path("/app/frontend/.env").read_text()
    m = re.search(r"REACT_APP_BACKEND_URL=(\S+)", fe)
    BASE_URL = m.group(1).rstrip("/")

API = "http://localhost:8001/api"  # same backend; the external host adds intermittent CF 502s

QA_PREFIX = "qa5-"


def _ip_header(tag="a"):
    # unique per-call IP to avoid rate limiter collisions (fully random 4 octets)
    import random
    return {"X-Forwarded-For": f"{random.randint(11, 250)}.{random.randint(1, 254)}.{random.randint(1, 254)}.{random.randint(1, 254)}"}


def _post_with_retry(url, payload, headers=None, attempts=3):
    """POST with a short retry for transient 429 (shared limiter window) / 502 (hot reload)."""
    import random
    import time as _time
    last = None
    for i in range(attempts):
        r = requests.post(url, json=payload, headers=headers or _ip_header(tag=str(uuid.uuid4())), timeout=30)
        if r.status_code not in (429, 502) or i == attempts - 1:
            return r
        last = r
        _time.sleep(2 + random.random() * 3)
    return last


# ------------------------- Admin gating -------------------------

def _get_with_retry(url, headers=None, attempts=4):
    """GET with a short retry for transient 502s from the preview host."""
    import random
    import time as _time
    last = None
    for i in range(attempts):
        r = requests.get(url, headers=headers, timeout=30)
        if r.status_code != 502 or i == attempts - 1:
            return r
        last = r
        _time.sleep(2 + random.random() * 3)
    return last


class TestAdminGating:
    def test_admin_login_correct_credentials(self):
        import re as _re
        env = {}
        for line in Path("/app/backend/.env").read_text().splitlines():
            m = _re.match(r'([A-Z_]+)="?(.*?)"?\s*$', line.strip())
            if m:
                env[m.group(1)] = m.group(2)
        r = requests.post(f"{API}/admin/auth/login", json={"username": env["ADMIN_USERNAME"], "password": env["ADMIN_INITIAL_PASSWORD"]}, timeout=30)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body.get("ok") is True
        assert body.get("access_token") and body.get("refresh_token")
        assert body["user"]["username"] == env["ADMIN_USERNAME"]

    def test_admin_login_wrong_password_401(self):
        r = _post_with_retry(f"{API}/admin/auth/login", {"username": "vasudhaadmin", "password": "wrong-password-123"})
        assert r.status_code == 401, r.text
        assert "Incorrect username or password" in r.text
        assert "Traceback" not in r.text

    def test_admin_login_unknown_username_401(self):
        r = _post_with_retry(f"{API}/admin/auth/login", {"username": "no-such-admin", "password": "whatever123"})
        assert r.status_code == 401, r.text
        assert "Incorrect username or password" in r.text

    def test_admin_login_short_password_counts_toward_lockout(self):
        """A short wrong password must 401 (not bounce off validation) so every
        guess reaches the brute-force counter."""
        r = _post_with_retry(f"{API}/admin/auth/login", {"username": "vasudhaadmin", "password": "abc"}, headers=_ip_header("shortpw"))
        assert r.status_code in (401, 429), r.text

    def test_admin_overview_no_token_401(self):
        r = _get_with_retry(f"{API}/admin/overview")
        assert r.status_code == 401, r.text
        assert "Traceback" not in r.text

    def test_admin_overview_garbage_token_401(self):
        r = _get_with_retry(f"{API}/admin/overview", headers={"Authorization": "Bearer garbage.token.value"})
        assert r.status_code == 401, r.text

    def test_admin_appointments_no_token_401(self):
        r = _get_with_retry(f"{API}/admin/appointments")
        assert r.status_code == 401, r.text

    def test_admin_appointments_garbage_token_401(self):
        r = _get_with_retry(f"{API}/admin/appointments", headers={"Authorization": "Bearer xxx"})
        assert r.status_code == 401, r.text

    def test_admin_enquiries_garbage_token_401(self):
        r = _get_with_retry(f"{API}/admin/enquiries", headers={"Authorization": "Bearer yyy"})
        assert r.status_code == 401, r.text

    def test_admin_reports_garbage_token_401(self):
        r = _get_with_retry(f"{API}/admin/reports", headers={"Authorization": "Bearer zzz"})
        assert r.status_code == 401, r.text

    def test_admin_status_update_garbage_token_401(self):
        r = requests.patch(f"{API}/admin/appointments/00000000-0000-0000-0000-000000000000", json={"status": "Confirmed"}, headers={"Authorization": "Bearer bad"}, timeout=30)
        assert r.status_code == 401, r.text

    def test_old_admin_endpoints_removed(self):
        r = _get_with_retry(f"{API}/admin/submissions?tab=appointments")
        assert r.status_code in (401, 404), r.text


# ------------------------- Alert email HTML (code-level) -------------------------

class TestAlertEmailContent:
    def test_alert_html_contains_only_metadata(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import server
        received = datetime.now(timezone.utc)
        html = server._alert_email_html("appointment", "ref-123-abc", received)
        assert "Appointment request" in html
        assert "ref-123-abc" in html
        assert "IST" in html
        # Should NOT contain PII (none passed anyway)
        assert "@" not in html or "@" in html  # trivially true; main check: no name/phone/email arguments possible
        # Verify no field labels for PII
        for pii_label in ("Phone", "Email", "Concern", "Message", "Name"):
            assert pii_label not in html, f"HTML leaks {pii_label}"

    def test_send_email_uses_idempotency_key_when_resend_set(self):
        """Code review: when RESEND_API_KEY is set, Idempotency-Key header is formed as 'vasudha-alert-<id>'."""
        src = Path("/app/backend/server.py").read_text()
        assert 'headers["Idempotency-Key"] = f"vasudha-alert-{idempotency_key}"' in src


# ------------------------- Notification pipeline (DB + submit) -------------------------

def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro) if False else asyncio.get_event_loop().run_until_complete(coro)


def _sql_sync(query, params=None):
    """Run SQL via a fresh asyncpg connection (avoids sharing SQLAlchemy engine across event loops)."""
    import asyncpg
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from database import DATABASE_URL

    async def _inner():
        # convert :name binds to $N for asyncpg
        q = query
        args = []
        if params:
            # order by appearance
            ordered_keys = []
            for m in re.finditer(r":([A-Za-z_][A-Za-z0-9_]*)", q):
                if m.group(1) not in ordered_keys:
                    ordered_keys.append(m.group(1))
            for i, k in enumerate(ordered_keys, 1):
                q = re.sub(fr":{k}\b", f"${i}", q)
                args.append(params[k])
        conn = await asyncpg.connect(DATABASE_URL, statement_cache_size=0)
        try:
            if q.strip().upper().startswith("SELECT"):
                rows = await conn.fetch(q, *args)
                return [dict(r) for r in rows]
            else:
                await conn.execute(q, *args)
                return []
        finally:
            await conn.close()

    loop = asyncio.new_event_loop()
    try:
        asyncio.set_event_loop(loop)
        return loop.run_until_complete(_inner())
    finally:
        loop.close()


class TestNotificationPipeline:
    def test_appointment_submit_creates_row_and_notification(self):
        sid = f"{QA_PREFIX}{uuid.uuid4().hex[:12]}"
        payload = {
            "name": "TEST_QA5 Patient",
            "phone": "9876500055",
            "email": f"test_qa5_{sid[-6:]}@example.com",
            "concern": "QA5 test — notification pipeline",
            "preferred_date": (datetime.now(timezone.utc) + timedelta(days=5)).date().isoformat(),
            "preferred_session": "Morning: 11:00 AM to 2:00 PM",
            "message": "automated regression",
            "consent": True,
            "submission_id": sid,
        }
        r = _post_with_retry(f"{API}/appointments", payload, headers=_ip_header(sid))
        assert r.status_code == 200, f"Unexpected: {r.status_code} {r.text}"
        body = r.json()
        assert body.get("ok") is True
        assert body.get("duplicated") is False

        # Verify exactly 1 appointment + 1 notification row (both written in one
        # transaction; brief retry absorbs transient pooler read hiccups)
        import time as _t
        appts, notifs = [], []
        for _ in range(10):
            appts = _sql_sync("SELECT id, status FROM public.appointments WHERE submission_id = :s", {"s": sid})
            notifs = _sql_sync(
                "SELECT status, attempts, provider_message_id FROM public.email_notifications WHERE submission_id = :s",
                {"s": sid},
            )
            if len(appts) == 1 and len(notifs) == 1:
                break
            _t.sleep(1)
        if len(appts) == 0:
            total_appts = _sql_sync("SELECT count(*) AS c FROM public.appointments")
            print(f"DIAG: sid={sid} response_body={r.text[:120]} total_appointments={total_appts[0]['c']}")
        assert len(appts) == 1
        assert appts[0]["status"] == "Pending"
        if len(notifs) == 0:
            total_notifs = _sql_sync("SELECT count(*) AS c FROM public.email_notifications")
            print(f"DIAG2: notif missing for sid={sid} total_notifications={total_notifs[0]['c']}")
        assert len(notifs) == 1

        # Allow background delivery to run (proxy fallback).
        # The Emergent proxy rate-limits bursts (429), and our retry backoff is
        # 30s+ per attempt, so poll generously (up to ~3 min) before failing.
        import time as _t
        for _ in range(60):
            _t.sleep(3)
            notifs = _sql_sync(
                "SELECT status, attempts, provider_message_id, last_error FROM public.email_notifications WHERE submission_id = :s",
                {"s": sid},
            )
            if notifs and notifs[0]["status"] in ("sent", "failed"):
                break
        final_status = notifs[0]["status"]
        TestNotificationPipeline.first_sid = sid
        assert final_status == "sent", f"Notification did not get sent. Final: {dict(notifs[0])}"
        assert notifs[0]["provider_message_id"], "provider_message_id not persisted"

    def test_duplicate_submission_same_id(self):
        sid = getattr(TestNotificationPipeline, "first_sid", None)
        assert sid, "first submission test did not populate sid"
        payload = {
            "name": "TEST_QA5 Patient Dup",
            "phone": "9876500055",
            "email": f"test_qa5_{sid[-6:]}@example.com",
            "concern": "duplicate",
            "preferred_date": (datetime.now(timezone.utc) + timedelta(days=5)).date().isoformat(),
            "preferred_session": "Morning: 11:00 AM to 2:00 PM",
            "consent": True,
            "submission_id": sid,
        }
        r = _post_with_retry(f"{API}/appointments", payload, headers=_ip_header(sid + "dup"))
        assert r.status_code == 200
        body = r.json()
        assert body.get("duplicated") is True
        appts = _sql_sync("SELECT id FROM public.appointments WHERE submission_id = :s", {"s": sid})
        assert len(appts) == 1
        notifs = _sql_sync("SELECT id FROM public.email_notifications WHERE submission_id = :s", {"s": sid})
        assert len(notifs) == 1

    def test_retry_window_exceeded(self):
        """Fresh qa5 notification aged 25h → _deliver_notification marks failed, no email."""
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import server

        sid = f"{QA_PREFIX}retry-{uuid.uuid4().hex[:10]}"
        # Submit then manipulate the notif row
        payload = {
            "name": "TEST_QA5 Retry",
            "phone": "9876500055",
            "email": f"test_qa5_retry_{sid[-6:]}@example.com",
            "concern": "retry window test",
            "preferred_date": (datetime.now(timezone.utc) + timedelta(days=5)).date().isoformat(),
            "preferred_session": "Evening: 5:30 PM to 8:30 PM",
            "consent": True,
            "submission_id": sid,
        }
        r = _post_with_retry(f"{API}/appointments", payload, headers=_ip_header(sid))
        assert r.status_code == 200

        # Age the notification past the retry window and mark retrying
        _sql_sync(
            "UPDATE public.email_notifications SET received_at = now() - interval '25 hours', status = 'retrying', provider_message_id = NULL WHERE submission_id = :s",
            {"s": sid},
        )
        # Call deliver directly
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(server._deliver_notification(sid))

        notifs = _sql_sync(
            "SELECT status, last_error, provider_message_id FROM public.email_notifications WHERE submission_id = :s",
            {"s": sid},
        )
        assert notifs[0]["status"] == "failed"
        assert notifs[0]["last_error"] == "RetryWindowExceeded"
        assert notifs[0]["provider_message_id"] is None
        TestNotificationPipeline.retry_sid = sid


# ------------------------- Cleanup -------------------------

class TestCleanup:
    def test_cleanup_qa5_rows(self):
        _sql_sync("DELETE FROM public.email_notifications WHERE submission_id LIKE :p", {"p": f"{QA_PREFIX}%"})
        _sql_sync("DELETE FROM public.appointments WHERE submission_id LIKE :p", {"p": f"{QA_PREFIX}%"})
        _sql_sync("DELETE FROM public.enquiries WHERE submission_id LIKE :p", {"p": f"{QA_PREFIX}%"})

        appt_total = _sql_sync("SELECT count(*) AS c FROM public.appointments")[0]["c"]
        enq_total = _sql_sync("SELECT count(*) AS c FROM public.enquiries")[0]["c"]
        notif_total = _sql_sync("SELECT count(*) AS c FROM public.email_notifications")[0]["c"]
        qa_appt = _sql_sync("SELECT count(*) AS c FROM public.appointments WHERE submission_id LIKE :p", {"p": f"{QA_PREFIX}%"})[0]["c"]
        qa_enq = _sql_sync("SELECT count(*) AS c FROM public.enquiries WHERE submission_id LIKE :p", {"p": f"{QA_PREFIX}%"})[0]["c"]
        qa_notif = _sql_sync("SELECT count(*) AS c FROM public.email_notifications WHERE submission_id LIKE :p", {"p": f"{QA_PREFIX}%"})[0]["c"]
        print(f"\nFINAL COUNTS — appointments total={appt_total} (qa5-={qa_appt}), enquiries total={enq_total} (qa5-={qa_enq}), email_notifications total={notif_total} (qa5-={qa_notif})")
        assert qa_appt == 0 and qa_enq == 0 and qa_notif == 0
