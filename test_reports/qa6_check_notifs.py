import os, sys, asyncio, json
from pathlib import Path
from dotenv import load_dotenv
load_dotenv("/app/backend/.env")
sys.path.insert(0, "/app/backend")
from database import encode_dsn_password
import asyncpg

data = json.loads(Path("/app/test_reports/qa6_result.json").read_text() if Path("/app/test_reports/qa6_result.json").exists() else "{}")
# Fallback: read sids from log
SIDS = [
    # from log ids are appt/enq IDs; we need submission_ids. Query by LIKE 'qa6-%'
]

async def main():
    dsn = encode_dsn_password(os.environ["DATABASE_URL"])
    conn = await asyncpg.connect(dsn=dsn, statement_cache_size=0, timeout=60, command_timeout=60)
    try:
        rows = await conn.fetch("SELECT * FROM public.email_notifications WHERE submission_id LIKE 'qa6-%'")
        for r in rows:
            print(dict(r))
        # test wrong admin login
        import requests
        r = requests.post(f"{os.environ['REACT_APP_BACKEND_URL'].rstrip('/')}/api/admin/auth/login", json={"identifier": "vasudhavarada@gmail.com", "password": "wrong-xyz"}, timeout=30)
        print("admin wrong pwd status:", r.status_code)
        # final state preview
        rem_appt = await conn.fetch("SELECT id, name, submission_id FROM public.appointments ORDER BY submitted_at")
        print("appointments count:", len(rem_appt))
        for r in rem_appt:
            sid = r["submission_id"] or ""
            print("  ", str(r["id"])[:8], "sid_prefix=", sid[:10], "name_prefix=", (r["name"] or "")[:8])
        rem_enq = await conn.fetch("SELECT id, submission_id FROM public.enquiries ORDER BY submitted_at")
        print("enquiries count:", len(rem_enq))
        rem_notif = await conn.fetch("SELECT submission_id, status FROM public.email_notifications")
        print("email_notifications count:", len(rem_notif))
    finally:
        await conn.close()

asyncio.run(main())
