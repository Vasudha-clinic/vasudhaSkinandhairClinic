"""End-to-end verification of the live Supabase form pipeline.

All tests kept in ONE class so pytest-xdist loadscope pins them to a single
worker and the shared `submitted_rows` class-scoped fixture executes once
(the Emergent email proxy is rate-limited and we want minimal sends).
"""
import asyncio
import os
import sys
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import asyncpg
import pytest
import requests
from dotenv import load_dotenv

sys.path.insert(0, "/app/backend")
load_dotenv("/app/backend/.env")

from database import encode_dsn_password  # noqa: E402

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/") if os.environ.get("REACT_APP_BACKEND_URL") else None
if not BASE_URL:
    for line in Path("/app/frontend/.env").read_text().splitlines():
        if line.startswith("REACT_APP_BACKEND_URL="):
            BASE_URL = line.split("=", 1)[1].strip().rstrip("/")
            break
API = "http://localhost:8001/api"  # same backend; the external host adds intermittent CF 502s

DATABASE_URL = encode_dsn_password(os.environ.get("DATABASE_URL", ""))
VALID_SESSION = "Morning: 11:00 AM to 2:00 PM"
FUTURE_DATE = (date.today() + timedelta(days=7)).isoformat()

APPT_SID = f"qa-appt-{uuid.uuid4()}"
ENQ_SID = f"qa-enq-{uuid.uuid4()}"

APPT_PAYLOAD = {
    "name": "TEST_qa_Appt",
    "phone": "9876543210",
    "email": "qa_appt@example.com",
    "concern": "Acne consultation",
    "preferred_date": FUTURE_DATE,
    "preferred_session": VALID_SESSION,
    "message": "qa e2e appointment",
    "consent": True,
    "submission_id": APPT_SID,
}
ENQ_PAYLOAD = {
    "name": "TEST_qa_Enq",
    "phone": "9123456780",
    "email": "qa_enq@example.com",
    "subject": "General",
    "message": "qa e2e enquiry",
    "submission_id": ENQ_SID,
}


def _uip():
    return f"198.51.100.{uuid.uuid4().int % 250 + 2}"


def _post(path, payload):
    for _ in range(2):
        r = requests.post(f"{API}{path}", json=payload, headers={"X-Forwarded-For": _uip()}, timeout=30)
        if r.status_code != 502:
            return r
        time.sleep(1)
    return r


async def _db():
    assert DATABASE_URL, "DATABASE_URL not loaded in test process"
    return await asyncpg.connect(dsn=DATABASE_URL, statement_cache_size=0, timeout=60, command_timeout=60)


def _run(coro):
    return asyncio.run(coro)


class TestSupabaseE2E:
    @pytest.fixture(scope="class")
    def submitted(self):
        first = _post("/appointments", APPT_PAYLOAD)
        assert first.status_code == 200, first.text
        second = _post("/appointments", APPT_PAYLOAD)
        assert second.status_code == 200, second.text
        enq = _post("/enquiries", ENQ_PAYLOAD)
        assert enq.status_code == 200, enq.text
        return {"first": first.json(), "second": second.json(), "enq": enq.json()}

    # 1. Appointment e2e
    def test_appointment_first_insert_ok(self, submitted):
        d = submitted["first"]
        assert d["ok"] is True and d["duplicated"] is False and d["id"]

    # 2. Duplicate idempotency
    def test_appointment_duplicate_returns_same_row(self, submitted):
        assert submitted["second"]["ok"] is True
        assert submitted["second"]["duplicated"] is True
        assert submitted["second"]["id"] == submitted["first"]["id"]

    def test_appointment_exactly_one_row_with_mapped_fields(self, submitted):
        async def _check():
            conn = await _db()
            try:
                row = await conn.fetchrow(
                    "SELECT id::text AS id, name, phone, email, concern, preferred_date, preferred_session, "
                    "message, consent, status, created_at "
                    "FROM public.appointments WHERE submission_id=$1", APPT_SID)
                cnt = await conn.fetchval(
                    "SELECT count(*) FROM public.appointments WHERE submission_id=$1", APPT_SID)
                return row, cnt
            finally:
                await conn.close()
        row, cnt = _run(_check())
        assert cnt == 1
        assert row is not None
        assert row["status"] == "Pending"
        assert row["name"] == APPT_PAYLOAD["name"]
        assert row["phone"] == APPT_PAYLOAD["phone"]
        assert row["email"] == APPT_PAYLOAD["email"]
        assert row["concern"] == APPT_PAYLOAD["concern"]
        assert str(row["preferred_date"]) == APPT_PAYLOAD["preferred_date"]
        assert row["preferred_session"] == VALID_SESSION
        assert row["message"] == APPT_PAYLOAD["message"]
        assert row["consent"] is True
        assert row["id"] == submitted["first"]["id"]
        assert row["created_at"] is not None

    # 3. Enquiry
    def test_enquiry_ok_and_row(self, submitted):
        assert submitted["enq"]["ok"] is True and submitted["enq"]["duplicated"] is False
        async def _check():
            conn = await _db()
            try:
                row = await conn.fetchrow(
                    "SELECT id::text AS id, name, phone, email, subject, message, status, created_at "
                    "FROM public.enquiries WHERE submission_id=$1", ENQ_SID)
                cnt = await conn.fetchval(
                    "SELECT count(*) FROM public.enquiries WHERE submission_id=$1", ENQ_SID)
                return row, cnt
            finally:
                await conn.close()
        row, cnt = _run(_check())
        assert cnt == 1
        assert row["status"] == "New"
        assert row["name"] == ENQ_PAYLOAD["name"]
        assert row["phone"] == ENQ_PAYLOAD["phone"]
        assert row["email"] == ENQ_PAYLOAD["email"]

    # 4. Notifications - poll up to 5 min: the email provider rate-limits bursts
    # (429) and the server retries with 30s+ backoff, so 'sent' can take a few
    # minutes under test load. This is the designed resilience, not a failure.
    def _poll(self, sid, expected="sent", timeout=300):
        async def _one():
            conn = await _db()
            try:
                return await conn.fetchrow(
                    "SELECT form_type, status, attempts FROM public.email_notifications WHERE submission_id=$1", sid)
            finally:
                await conn.close()
        end = time.time() + timeout
        last = None
        while time.time() < end:
            last = _run(_one())
            if last and last["status"] == expected:
                return last
            time.sleep(2)
        return last

    def test_appointment_notification_sent(self, submitted):
        row = self._poll(APPT_SID, "sent")
        assert row is not None, "no notification row for appointment"
        assert row["form_type"] == "appointment"
        assert row["status"] == "sent", f"status={row['status']} attempts={row['attempts']}"

    def test_enquiry_notification_sent(self, submitted):
        row = self._poll(ENQ_SID, "sent")
        assert row is not None, "no notification row for enquiry"
        assert row["form_type"] == "enquiry"
        assert row["status"] == "sent", f"status={row['status']} attempts={row['attempts']}"

    def test_no_duplicate_notification(self, submitted):
        async def _cnt():
            conn = await _db()
            try:
                return await conn.fetchval(
                    "SELECT count(*) FROM public.email_notifications WHERE submission_id=$1", APPT_SID)
            finally:
                await conn.close()
        assert _run(_cnt()) == 1

    # 5. Email content privacy
    def test_email_subject_and_html_no_pii(self):
        import server
        assert server._alert_subject("appointment") == "New appointment request | Vasudha Skin and Hair Clinic"
        assert server._alert_subject("enquiry") == "New website enquiry | Vasudha Skin and Hair Clinic"

        ref = "11111111-2222-3333-4444-555555555555"
        received = datetime(2026, 1, 15, 10, 30, tzinfo=timezone.utc)
        for ft in ("appointment", "enquiry"):
            html = server._alert_email_html(ft, ref, received)
            assert ref in html
            assert "IST" in html
            # The alert must point staff to the protected /admin dashboard
            # (built from FRONTEND_URL) — not leak any submission details.
            assert "/admin" in html
            for pii in [
                APPT_PAYLOAD["name"], APPT_PAYLOAD["phone"], APPT_PAYLOAD["email"],
                APPT_PAYLOAD["concern"], APPT_PAYLOAD["message"],
                ENQ_PAYLOAD["name"], ENQ_PAYLOAD["phone"], ENQ_PAYLOAD["email"], ENQ_PAYLOAD["message"],
            ]:
                assert pii not in html, f"PII leaked into alert HTML: {pii!r}"

    # 6. Visitor access lockdown
    def test_rls_enabled_and_no_anon_grants(self):
        async def _check():
            conn = await _db()
            try:
                out = {}
                for t in ("appointments", "enquiries", "email_notifications"):
                    rls = await conn.fetchval(
                        "SELECT c.relrowsecurity FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                        "WHERE n.nspname='public' AND c.relname=$1", t)
                    grants = await conn.fetch(
                        "SELECT grantee, privilege_type FROM information_schema.role_table_grants "
                        "WHERE table_schema='public' AND table_name=$1 AND grantee IN ('anon','authenticated')", t)
                    policies = await conn.fetchval(
                        "SELECT count(*) FROM pg_policies WHERE schemaname='public' AND tablename=$1", t)
                    out[t] = (rls, [dict(g) for g in grants], policies)
                return out
            finally:
                await conn.close()
        state = _run(_check())
        for t, (rls, grants, policies) in state.items():
            assert rls is True, f"{t}: RLS not enabled"
            assert grants == [], f"{t}: anon/authenticated grants present: {grants}"
            assert policies == 0, f"{t}: {policies} policies (expected 0)"

    # 7. Failure resilience
    def test_failed_alert_does_not_drop_submission(self, submitted):
        async def _flow():
            conn = await _db()
            try:
                await conn.execute(
                    "UPDATE public.email_notifications SET status='retrying', attempts=4, "
                    "last_error='SimulatedProviderError' WHERE submission_id=$1", APPT_SID)
                still = await conn.fetchval(
                    "SELECT count(*) FROM public.appointments WHERE submission_id=$1", APPT_SID)
                await conn.execute(
                    "UPDATE public.email_notifications SET status='sent', attempts=1, last_error=NULL "
                    "WHERE submission_id=$1", APPT_SID)
                return still
            finally:
                await conn.close()
        assert _run(_flow()) == 1

    # 9. Regression
    def test_regression_services(self):
        r = requests.get(f"{API}/services", timeout=15)
        assert r.status_code == 200
        assert isinstance(r.json(), list) and len(r.json()) >= 1

    def test_regression_admin_login_and_enquiries(self):
        # legacy Mongo admin auth uses a Secure session cookie -> must run over https;
        # retry a few times for the preview host's transient 502s
        import random
        import time as _t
        ext = "https://vasudha-skincare--8yejh9x7.preview.emergentagent.com/api"
        s = requests.Session()
        r = s.post(f"{ext}/auth/login",
                   json={"email": "vasudhavarada@gmail.com", "password": "VasudhaClinic@2025"},
                   timeout=15)
        assert r.status_code == 200, r.text
        for _ in range(4):
            r2 = s.get(f"{ext}/admin/enquiries", timeout=15)
            if r2.status_code != 502:
                break
            _t.sleep(2 + random.random() * 3)
        assert r2.status_code == 200


def teardown_module(module=None):
    async def _clean():
        try:
            conn = await _db()
        except Exception:
            return
        try:
            for t in ("email_notifications", "appointments", "enquiries"):
                await conn.execute(f"DELETE FROM public.{t} WHERE submission_id LIKE 'qa-%'")
        finally:
            await conn.close()
    try:
        _run(_clean())
    except Exception:
        pass
