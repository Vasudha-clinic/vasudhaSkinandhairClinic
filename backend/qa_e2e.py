"""QA E2E for the Vasudha forms -> Supabase -> Resend pipeline (idempotent).

Safe to re-run: cleans previous qa5- rows first, reuses/deletes the temp QA
admin user at the end. Logs to /app/test_reports/qa_e2e.log
"""
import asyncio
import os
import sys
import uuid
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

import httpx  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))
from database import SessionLocal  # noqa: E402
from server import _supabase_project_url  # noqa: E402
from sqlalchemy import text  # noqa: E402

frontend_url = ""
for line in Path("/app/frontend/.env").read_text().splitlines():
    if line.startswith("REACT_APP_BACKEND_URL="):
        frontend_url = line.split("=", 1)[1].strip()
API = frontend_url.rstrip("/")
SUPABASE_URL = _supabase_project_url(os.environ.get("SUPABASE_URL", ""))
KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
QA_EMAIL = "qa-admin-check@example.com"
import secrets as _s  # noqa: E402

QA_PASS = _s.token_urlsafe(18)
APPT_SID = "qa5-" + uuid.uuid4().hex[:12]
ENQ_SID = "qa5-" + uuid.uuid4().hex[:12]


async def clean_synthetic(conn) -> None:
    await conn.execute(text("DELETE FROM public.email_notifications WHERE submission_id LIKE 'qa5-%' OR submission_id LIKE 'qa-%'"))
    await conn.execute(text("DELETE FROM public.appointments WHERE submission_id LIKE 'qa5-%' OR submission_id LIKE 'qa-%'"))
    await conn.execute(text("DELETE FROM public.enquiries WHERE submission_id LIKE 'qa5-%' OR submission_id LIKE 'qa-%'"))
    await conn.commit()


async def main() -> None:
    headers = {"apikey": KEY, "Authorization": f"Bearer {KEY}", "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=30) as http:
        # fresh state: remove leftovers from any earlier run
        async with SessionLocal() as session:
            await clean_synthetic(session)
            await session.execute(text("DELETE FROM public.admin_users WHERE email = :e"), {"e": QA_EMAIL})
            await session.commit()
        r = await http.get(f"{SUPABASE_URL}/auth/v1/admin/users", params={"per_page": "200"}, headers=headers)
        r.raise_for_status()
        for u in r.json().get("users", []):
            if (u.get("email") or "").lower() == QA_EMAIL:
                await http.delete(f"{SUPABASE_URL}/auth/v1/admin/users/{u['id']}", headers=headers)

        r = await http.post(f"{SUPABASE_URL}/auth/v1/admin/users", headers=headers,
                            json={"email": QA_EMAIL, "password": QA_PASS, "email_confirm": True})
        r.raise_for_status()
        qa_id = r.json()["id"]
        async with SessionLocal() as session:
            await session.execute(text("INSERT INTO public.admin_users (auth_user_id, email, label) VALUES (:u, :e, 'QA temp') ON CONFLICT DO NOTHING"), {"u": qa_id, "e": QA_EMAIL})
            await session.commit()
        r = await http.post(f"{API}/api/admin/auth/login", json={"identifier": QA_EMAIL, "password": QA_PASS})
        r.raise_for_status()
        h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        s0 = (await http.get(f"{API}/api/admin/stats?tab=appointments", headers=h)).json()
        e0 = (await http.get(f"{API}/api/admin/stats?tab=enquiries", headers=h)).json()

        r = await http.post(f"{API}/api/appointments", headers={"X-Forwarded-For": "15.7.2.3"},
                            json={"name": "QA5 Appt", "phone": "9876543400", "email": "qa5@example.com",
                                  "concern": "Acne & Pimple Care", "preferred_date": "2099-10-01",
                                  "preferred_session": "Morning: 11:00 AM to 2:00 PM", "message": "qa5 verification",
                                  "consent": True, "submission_id": APPT_SID})
        print("appointment:", r.status_code, r.json(), flush=True)
        r2 = await http.post(f"{API}/api/appointments", headers={"X-Forwarded-For": "14.1.2.3"},
                             json={"name": "QA5 Appt", "phone": "9876543400", "email": "qa5@example.com",
                                   "concern": "Acne & Pimple Care", "preferred_date": "2099-10-01",
                                   "preferred_session": "Morning: 11:00 AM to 2:00 PM", "message": "qa5 verification",
                                   "consent": True, "submission_id": APPT_SID})
        print("duplicate  :", r2.json(), flush=True)
        r = await http.post(f"{API}/api/enquiries", headers={"X-Forwarded-For": "16.1.2.3"},
                            json={"name": "QA5 Enquiry", "phone": "9876543401", "email": "qa5e@example.com",
                                  "subject": "Pigmentation Correction", "message": "qa5 verification", "submission_id": ENQ_SID})
        print("enquiry    :", r.status_code, r.json(), flush=True)

        rows = []
        for _ in range(36):
            await asyncio.sleep(5)
            async with SessionLocal() as session:
                rows = (await session.execute(text("SELECT submission_id, status, provider_message_id FROM public.email_notifications WHERE submission_id IN (:a, :e)"),
                        {"a": APPT_SID, "e": ENQ_SID})).mappings().all()
            if len(rows) == 2 and all(x["status"] == "sent" for x in rows):
                break
        for x in rows:
            mid = x["provider_message_id"] or ""
            print(f"notification {x['submission_id'][:16]}: status={x['status']} msg_id={'SET (' + mid[:8] + '...)' if mid else 'missing'}", flush=True)
        s1 = (await http.get(f"{API}/api/admin/stats?tab=appointments", headers=h)).json()
        e1 = (await http.get(f"{API}/api/admin/stats?tab=enquiries", headers=h)).json()
        print("appt counts updated:", s1["all_time"] == s0["all_time"] + 1, f"({s0['all_time']} -> {s1['all_time']})", flush=True)
        print("enq counts updated :", e1["all_time"] == e0["all_time"] + 1, f"({e0['all_time']} -> {e1['all_time']})", flush=True)

        async with SessionLocal() as session:
            await clean_synthetic(session)
            await session.execute(text("DELETE FROM public.admin_users WHERE email = :e"), {"e": QA_EMAIL})
            await session.commit()
        r = await http.delete(f"{SUPABASE_URL}/auth/v1/admin/users/{qa_id}", headers=headers)
        print("cleanup done | temp user deleted:", r.status_code in (200, 204), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
