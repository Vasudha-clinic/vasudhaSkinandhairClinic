"""Backend tests for Vasudha Skin Clinic public form routes + regression.

Covers:
- POST /api/appointments validation (phone, date, session, consent, name)
- POST /api/enquiries validation (phone/email required, phone format)
- Successful save to Supabase (ok/id/duplicated) + idempotent duplicates
- Rate limiting (>5/5min per IP)
- Regression: GET /api/services, POST /api/auth/login, GET /api/admin/enquiries
- Log hygiene: form contents never appear in backend logs
"""
import os
import re
import uuid
from datetime import date, timedelta
from pathlib import Path

import pytest
import requests

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/") if os.environ.get("REACT_APP_BACKEND_URL") else None
if not BASE_URL:
    # Fall back to frontend/.env
    env_path = Path("/app/frontend/.env")
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            if line.startswith("REACT_APP_BACKEND_URL="):
                BASE_URL = line.split("=", 1)[1].strip().rstrip("/")
                break
assert BASE_URL, "REACT_APP_BACKEND_URL must be set"

API = "http://localhost:8001/api"  # same backend; the external host adds intermittent CF 502s

ADMIN_USERNAME = "vasudhaadmin"
ADMIN_INITIAL_PASSWORD = "AGuiHurvdld@phlg"

TEST_NAME = f"TEST_User_{uuid.uuid4().hex[:6]}"
TEST_PHONE = "9876543210"
TEST_EMAIL = "test_user_smoke@example.com"
TODAY = date.today().isoformat()
TOMORROW = (date.today() + timedelta(days=1)).isoformat()
YESTERDAY = (date.today() - timedelta(days=1)).isoformat()
VALID_SESSION = "Morning: 11:00 AM to 2:00 PM"
SAFE_503_MSG = "Submission service is temporarily unavailable. Please try again shortly."


def _unique_ip():
    # Use unique source IPs so the rate limiter doesn't collide across tests
    return f"198.51.100.{uuid.uuid4().int % 254 + 1}"


def _h():
    return {"X-Forwarded-For": _unique_ip()}


def _valid_appt(**over):
    base = {
        "name": TEST_NAME,
        "phone": TEST_PHONE,
        "email": TEST_EMAIL,
        "concern": "Acne consultation",
        "preferred_date": TOMORROW,
        "preferred_session": VALID_SESSION,
        "message": "smoke-test",
        "consent": True,
        "submission_id": f"smoke-{uuid.uuid4()}",
    }
    base.update(over)
    return base


# -------- Appointment validation --------
class TestAppointmentValidation:
    def test_invalid_phone(self):
        r = requests.post(f"{API}/appointments", json=_valid_appt(phone="12345"), headers=_h())
        assert r.status_code == 422, r.text

    def test_past_date(self):
        r = requests.post(f"{API}/appointments", json=_valid_appt(preferred_date=YESTERDAY), headers=_h())
        assert r.status_code == 422, r.text

    def test_invalid_session(self):
        r = requests.post(f"{API}/appointments", json=_valid_appt(preferred_session="Afternoon"), headers=_h())
        assert r.status_code == 422, r.text

    def test_consent_false(self):
        r = requests.post(f"{API}/appointments", json=_valid_appt(consent=False), headers=_h())
        assert r.status_code == 422, r.text

    def test_short_name(self):
        r = requests.post(f"{API}/appointments", json=_valid_appt(name="A"), headers=_h())
        assert r.status_code == 422, r.text

    def test_valid_payload_saves_and_confirms(self):
        r = requests.post(f"{API}/appointments", json=_valid_appt(), headers=_h())
        assert r.status_code == 200, r.text
        data = r.json()
        assert data.get("ok") is True
        assert data.get("duplicated") is False
        assert data.get("id")
        # No stack trace / DB hints
        body = r.text.lower()
        for leak in ["traceback", "psycopg", "asyncpg", "sqlalchemy", "postgres", "supabase", "password"]:
            assert leak not in body, f"Leaked internal detail: {leak}"

    def test_idempotent_duplicate_returns_same_row(self):
        sid = f"smoke-{uuid.uuid4()}"
        first = requests.post(f"{API}/appointments", json=_valid_appt(submission_id=sid), headers=_h())
        assert first.status_code == 200, first.text
        second = requests.post(f"{API}/appointments", json=_valid_appt(submission_id=sid), headers=_h())
        assert second.status_code == 200, second.text
        first_data, second_data = first.json(), second.json()
        assert second_data.get("duplicated") is True
        assert second_data.get("id") == first_data.get("id"), "Duplicate must resolve to the SAME row"


# -------- Enquiry validation --------
class TestEnquiryValidation:
    def test_missing_phone_and_email(self):
        r = requests.post(f"{API}/enquiries", json={
            "name": TEST_NAME,
            "subject": "General",
            "message": "smoke-test hello",
            "submission_id": f"smoke-{uuid.uuid4()}",
        }, headers=_h())
        assert r.status_code == 422, r.text

    def test_invalid_phone(self):
        r = requests.post(f"{API}/enquiries", json={
            "name": TEST_NAME,
            "phone": "12345",
            "message": "smoke-test",
            "submission_id": f"smoke-{uuid.uuid4()}",
        }, headers=_h())
        assert r.status_code == 422, r.text

    def test_valid_payload_saves_and_confirms(self):
        r = requests.post(f"{API}/enquiries", json={
            "name": TEST_NAME,
            "phone": TEST_PHONE,
            "email": TEST_EMAIL,
            "subject": "General",
            "message": "smoke-test",
            "submission_id": f"smoke-{uuid.uuid4()}",
        }, headers=_h())
        assert r.status_code == 200, r.text
        data = r.json()
        assert data.get("ok") is True
        assert data.get("duplicated") is False
        assert data.get("id")


# -------- Rate limiting --------
class TestRateLimit:
    def test_more_than_5_in_a_row_triggers_429(self):
        # Use distinct submission IDs with valid payload; server goes through limiter before DB
        # Server reads X-Forwarded-For; keep it consistent to simulate same IP
        headers = {"X-Forwarded-For": "203.0.113.42"}
        statuses = []
        for _ in range(8):
            r = requests.post(f"{API}/appointments", json=_valid_appt(submission_id=f"smoke-{uuid.uuid4()}"), headers=headers)
            statuses.append(r.status_code)
        assert 429 in statuses, f"Expected 429 within 8 rapid requests, got {statuses}"
        # Find the 429 response and check friendly message
        for _ in range(3):
            r = requests.post(f"{API}/appointments", json=_valid_appt(submission_id=f"smoke-{uuid.uuid4()}"), headers=headers)
            if r.status_code == 429:
                assert "try again" in r.json().get("detail", "").lower()
                break


# -------- Regression --------
class TestRegression:
    def test_services_listed(self):
        r = requests.get(f"{API}/services")
        assert r.status_code == 200
        data = r.json()
        assert isinstance(data, list)
        assert len(data) >= 1
        # _id not leaked
        assert "_id" not in data[0]

    def test_admin_login_and_enquiries(self):
        # rebuilt admin auth: username/password -> JWT Bearer session
        s = requests.Session()
        r = s.post(f"{API}/admin/auth/login", json={"username": ADMIN_USERNAME, "password": ADMIN_INITIAL_PASSWORD})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body.get("ok") is True
        token = body["access_token"]
        r2 = s.get(f"{API}/admin/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert r2.status_code == 200, r2.text
        assert r2.json()["user"]["username"] == ADMIN_USERNAME
        r3 = s.get(f"{API}/admin/enquiries", headers={"Authorization": f"Bearer {token}"})
        assert r3.status_code == 200, r3.text
        assert isinstance(r3.json()["items"], list)

    def test_admin_login_invalid(self):
        r = requests.post(f"{API}/admin/auth/login", json={"username": ADMIN_USERNAME, "password": "wrong-password-xyz"})
        assert r.status_code == 401


# -------- Log hygiene --------
class TestLogHygiene:
    def test_form_contents_not_in_backend_logs(self):
        # Submit something with a unique marker
        marker = f"smoke-marker-{uuid.uuid4().hex[:8]}"
        requests.post(f"{API}/appointments", json=_valid_appt(message=marker, submission_id=f"smoke-{uuid.uuid4()}"), headers=_h())
        requests.post(f"{API}/enquiries", json={
            "name": TEST_NAME, "phone": TEST_PHONE, "email": TEST_EMAIL,
            "message": marker, "submission_id": f"smoke-{uuid.uuid4()}",
        }, headers=_h())
        # Read latest backend logs
        import glob
        log_files = sorted(glob.glob("/var/log/supervisor/backend.*.log"))
        combined = ""
        for lf in log_files[-4:]:
            try:
                combined += Path(lf).read_text(errors="ignore")[-200000:]
            except Exception:
                pass
        forbidden = [marker, TEST_PHONE, TEST_NAME, TEST_EMAIL]
        for token in forbidden:
            assert token not in combined, f"Form content leaked to backend log: {token!r}"
        # Also ensure no DATABASE_URL / supabase secret leak
        assert "postgresql://" not in combined
        assert "postgres://" not in combined


def teardown_module(module=None):
    """Remove synthetic smoke rows so the clinic's live tables stay clean."""
    try:
        import asyncio
        from urllib.parse import quote

        from dotenv import load_dotenv

        load_dotenv("/app/backend/.env")
        url = os.environ.get("DATABASE_URL", "")
        if not url:
            return
        import asyncpg
        scheme, rest = url.split("://", 1)
        last_at = rest.rfind("@")
        userinfo, hostinfo = rest[:last_at], rest[last_at + 1:]
        if ":" in userinfo and "%" not in userinfo:
            user, password = userinfo.split(":", 1)
            url = f"{scheme}://{user}:{quote(password, safe='')}@{hostinfo}"

        async def _clean():
            conn = await asyncpg.connect(dsn=url, statement_cache_size=0, timeout=60, command_timeout=60)
            try:
                for t in ("appointments", "enquiries", "email_notifications"):
                    await conn.execute(f"DELETE FROM public.{t} WHERE submission_id LIKE 'smoke-%'")
            finally:
                await conn.close()

        asyncio.run(_clean())
    except Exception:
        pass  # cleanup is best-effort; never fail the suite on it
