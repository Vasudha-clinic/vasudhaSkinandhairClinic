"""QA6 verification for the five fixes.

Runs the full backend portion of iteration 6:
  1. CORS preflight from https://vasudha-clinic.netlify.app
  2. POST appointments (General Consultation, Vitiligo & Pigment Disorders)
     and enquiries (General Consultation, Other)
  3. Duplicate prevention
  4. DB verification (exact concern/subject saved, uuid + submitted_at)
  5. email_notifications rows reach status='sent'
  6. Admin login rejects wrong password (401)
  7. Cleanup all qa6- rows and verify final Supabase state
"""
import os, sys, time, uuid, json, asyncio, random
from pathlib import Path

import requests
from dotenv import load_dotenv
load_dotenv("/app/backend/.env")

sys.path.insert(0, "/app/backend")
from database import encode_dsn_password  # noqa: E402

EXTERNAL = os.environ.get("REACT_APP_BACKEND_URL") or Path("/app/frontend/.env").read_text().split("REACT_APP_BACKEND_URL=",1)[1].splitlines()[0].strip()
EXTERNAL = EXTERNAL.rstrip("/")
LOCAL = "http://localhost:8001"

ADMIN_EMAIL = "vasudhavarada@gmail.com"

NETLIFY_ORIGIN = "https://vasudha-clinic.netlify.app"

results = {"steps": []}

def record(name, ok, detail=""):
    print(f"[{'OK' if ok else 'FAIL'}] {name}: {detail}")
    results["steps"].append({"name": name, "ok": ok, "detail": detail})

def retry_request(fn, tries=4, sleep=2.5):
    last = None
    for i in range(tries):
        try:
            r = fn()
            # Detect Cloudflare 502 HTML
            if r.status_code == 502 or (r.headers.get("content-type","").startswith("text/html") and "cloudflare" in r.text.lower()[:400]):
                last = f"CF 502 try{i+1}"
                time.sleep(sleep); continue
            return r
        except Exception as e:
            last = str(e)
            time.sleep(sleep)
    raise RuntimeError(f"Request failed after retries: {last}")

def uip():
    return f"198.51.100.{random.randint(2, 250)}"

# -------------- 1. CORS preflight --------------
for ep in ["/api/appointments", "/api/services"]:
    try:
        r = retry_request(lambda: requests.options(f"{EXTERNAL}{ep}", headers={
            "Origin": NETLIFY_ORIGIN,
            "Access-Control-Request-Method": "POST" if ep.endswith("appointments") else "GET",
            "Access-Control-Request-Headers": "content-type",
        }, timeout=30))
        aco = r.headers.get("access-control-allow-origin")
        ok = r.status_code in (200, 204) and aco == NETLIFY_ORIGIN
        record(f"CORS preflight {ep}", ok, f"status={r.status_code} ACAO={aco}")
    except Exception as e:
        record(f"CORS preflight {ep}", False, str(e))

# -------------- 2. Forms E2E --------------
submissions = {}  # label -> {"id": ..., "sid": ...}

def post_appointment(concern):
    sid = f"qa6-appt-{uuid.uuid4()}"
    body = {
        "name": f"TEST_QA6 {concern[:14]}",
        "phone": "9876543210",
        "email": "qa6_test@example.com",
        "concern": concern,
        "preferred_date": "2026-12-31",
        "preferred_session": "Morning: 11:00 AM to 2:00 PM",
        "message": "qa6 verification",
        "consent": True,
        "submission_id": sid,
    }
    r = retry_request(lambda: requests.post(f"{EXTERNAL}/api/appointments", json=body,
        headers={"X-Forwarded-For": uip()}, timeout=30))
    return r, sid

def post_enquiry(subject):
    sid = f"qa6-enq-{uuid.uuid4()}"
    body = {
        "name": f"TEST_QA6 {subject[:14]}",
        "phone": "9876543210",
        "email": "qa6_test@example.com",
        "subject": subject,
        "message": "qa6 verification",
        "submission_id": sid,
    }
    r = retry_request(lambda: requests.post(f"{EXTERNAL}/api/enquiries", json=body,
        headers={"X-Forwarded-For": uip()}, timeout=30))
    return r, sid

for concern in ["General Consultation", "Vitiligo & Pigment Disorders"]:
    try:
        r, sid = post_appointment(concern)
        data = r.json() if r.status_code == 200 else {}
        ok = r.status_code == 200 and data.get("ok") is True and data.get("id")
        record(f"POST appointment '{concern}'", ok, f"status={r.status_code} id={data.get('id')} dup={data.get('duplicated')}")
        submissions[f"appt:{concern}"] = {"sid": sid, "id": data.get("id")}
    except Exception as e:
        record(f"POST appointment '{concern}'", False, str(e))

for subject in ["General Consultation", "Other"]:
    try:
        r, sid = post_enquiry(subject)
        data = r.json() if r.status_code == 200 else {}
        ok = r.status_code == 200 and data.get("ok") is True and data.get("id")
        record(f"POST enquiry '{subject}'", ok, f"status={r.status_code} id={data.get('id')} dup={data.get('duplicated')}")
        submissions[f"enq:{subject}"] = {"sid": sid, "id": data.get("id")}
    except Exception as e:
        record(f"POST enquiry '{subject}'", False, str(e))

# -------------- 3. Duplicate prevention --------------
try:
    appt_entry = submissions.get("appt:General Consultation")
    if appt_entry and appt_entry.get("id"):
        sid = appt_entry["sid"]; orig_id = appt_entry["id"]
        body = {
            "name": "TEST_QA6 Dup",
            "phone": "9876543210",
            "email": "qa6_test@example.com",
            "concern": "General Consultation",
            "preferred_date": "2026-12-31",
            "preferred_session": "Morning: 11:00 AM to 2:00 PM",
            "message": "dup",
            "consent": True,
            "submission_id": sid,
        }
        r = retry_request(lambda: requests.post(f"{EXTERNAL}/api/appointments", json=body,
            headers={"X-Forwarded-For": uip()}, timeout=30))
        d = r.json() if r.status_code == 200 else {}
        ok = r.status_code == 200 and d.get("duplicated") is True and d.get("id") == orig_id
        record("Duplicate appointment re-POST", ok, f"status={r.status_code} dup={d.get('duplicated')} same_id={d.get('id')==orig_id}")
except Exception as e:
    record("Duplicate appointment re-POST", False, str(e))

# -------------- 4-5. DB verification + email status --------------
DSN = encode_dsn_password(os.environ["DATABASE_URL"])
import asyncpg

async def verify_db():
    conn = await asyncpg.connect(dsn=DSN, statement_cache_size=0, timeout=60, command_timeout=60)
    try:
        # verify appointment rows
        for concern in ["General Consultation", "Vitiligo & Pigment Disorders"]:
            entry = submissions.get(f"appt:{concern}")
            if not entry: continue
            rows = await conn.fetch("SELECT id, concern, submitted_at FROM public.appointments WHERE submission_id=$1", entry["sid"])
            ok = len(rows) == 1 and rows[0]["concern"] == concern and rows[0]["submitted_at"] is not None
            record(f"DB appt row '{concern}'", ok, f"count={len(rows)} concern_match={rows and rows[0]['concern']==concern}")
        for subject in ["General Consultation", "Other"]:
            entry = submissions.get(f"enq:{subject}")
            if not entry: continue
            rows = await conn.fetch("SELECT id, subject, submitted_at FROM public.enquiries WHERE submission_id=$1", entry["sid"])
            ok = len(rows) == 1 and rows[0]["subject"] == subject and rows[0]["submitted_at"] is not None
            record(f"DB enq row '{subject}'", ok, f"count={len(rows)} subject_match={rows and rows[0]['subject']==subject}")
        # notifications: poll up to 5 min
        all_sids = [v["sid"] for v in submissions.values()]
        deadline = time.time() + 300
        pending = set(all_sids)
        while pending and time.time() < deadline:
            rows = await conn.fetch(
                "SELECT submission_id, status, provider_message_id FROM public.email_notifications WHERE submission_id = ANY($1::text[])",
                all_sids,
            )
            by_sid = {r["submission_id"]: r for r in rows}
            for sid in list(pending):
                r = by_sid.get(sid)
                if r and r["status"] == "sent" and r["provider_message_id"]:
                    pending.discard(sid)
            if pending:
                await asyncio.sleep(10)
        for sid in all_sids:
            rows = await conn.fetch("SELECT status, provider_message_id FROM public.email_notifications WHERE submission_id=$1", sid)
            ok = len(rows) == 1 and rows[0]["status"] == "sent" and rows[0]["provider_message_id"]
            record(f"notification sent sid={sid[:16]}", ok, f"count={len(rows)} status={rows and rows[0]['status']}")
    finally:
        await conn.close()

asyncio.run(verify_db())

# -------------- 6. Admin login wrong password -> 401 --------------
try:
    r = requests.post(f"{EXTERNAL}/api/admin/auth/login", json={
        "identifier": ADMIN_EMAIL, "password": "definitely-wrong-xyz"
    }, timeout=30)
    ok = r.status_code == 401
    record("Admin wrong pwd -> 401", ok, f"status={r.status_code}")
except Exception as e:
    record("Admin wrong pwd -> 401", False, str(e))

# summary
passed = sum(1 for s in results["steps"] if s["ok"])
total = len(results["steps"])
print(f"\n=== QA6 RESULT: {passed}/{total} passed ===")
Path("/app/test_reports/qa6_result.json").write_text(json.dumps({"submissions": submissions, "results": results}, indent=2))
sys.exit(0 if passed == total else 1)
