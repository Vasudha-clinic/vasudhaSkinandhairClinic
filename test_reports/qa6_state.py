import os, sys, asyncio
from dotenv import load_dotenv
load_dotenv("/app/backend/.env")
sys.path.insert(0, "/app/backend")
from database import encode_dsn_password
import asyncpg, requests

async def main():
    dsn = encode_dsn_password(os.environ["DATABASE_URL"])
    conn = await asyncpg.connect(dsn=dsn, statement_cache_size=0, timeout=60, command_timeout=60)
    try:
        for t in ("appointments", "enquiries"):
            rows = await conn.fetch(f"SELECT id, submission_id, name FROM public.{t} WHERE submission_id LIKE 'qa6-%'")
            print(f"{t}: {len(rows)} qa6 rows")
            for r in rows:
                print(" ", str(r['id'])[:8], r['submission_id'][:30], (r.get('name') or '')[:20] if hasattr(r,'get') else '')
        rows = await conn.fetch("SELECT COUNT(*) as c FROM public.email_notifications WHERE submission_id LIKE 'qa6-%'")
        print("email_notifications qa6 rows:", rows[0]['c'])
        # Admin wrong-pwd via external
        url = "https://vasudha-skincare--8yejh9x7.preview.emergentagent.com/api/admin/auth/login"
        for i in range(4):
            try:
                r = requests.post(url, json={"identifier": "vasudhavarada@gmail.com", "password": "wrong-xyz-qa6"}, timeout=30)
                print(f"admin wrong pwd try{i}: {r.status_code}")
                if r.status_code != 502: break
            except Exception as e:
                print("err", e)
    finally:
        await conn.close()

asyncio.run(main())
