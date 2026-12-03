import os, sys, asyncio
from dotenv import load_dotenv
load_dotenv("/app/backend/.env")
sys.path.insert(0, "/app/backend")
from database import encode_dsn_password
import asyncpg

async def main():
    dsn = encode_dsn_password(os.environ["DATABASE_URL"])
    conn = await asyncpg.connect(dsn=dsn, statement_cache_size=0, timeout=60, command_timeout=60)
    try:
        # Pre-check qa6 counts
        pre = {}
        for t in ("email_notifications", "appointments", "enquiries"):
            r = await conn.fetchval(f"SELECT COUNT(*) FROM public.{t} WHERE submission_id LIKE 'qa6-%'")
            pre[t] = r
        print("pre-cleanup qa6 counts:", pre)
        # Delete in order: notifications -> appointments, enquiries
        for t in ("email_notifications", "appointments", "enquiries"):
            deleted = await conn.execute(f"DELETE FROM public.{t} WHERE submission_id LIKE 'qa6-%'")
            print(f"  deleted from {t}: {deleted}")
        # Post-check qa6
        post = {}
        for t in ("email_notifications", "appointments", "enquiries"):
            r = await conn.fetchval(f"SELECT COUNT(*) FROM public.{t} WHERE submission_id LIKE 'qa6-%'")
            post[t] = r
        print("post-cleanup qa6 counts:", post)
        # Final state
        appt_rows = await conn.fetch("SELECT id, name FROM public.appointments ORDER BY submitted_at")
        print(f"Final appointments count: {len(appt_rows)}")
        for r in appt_rows:
            print("  ", str(r['id'])[:8], "name_prefix=", (r['name'] or '')[:12])
        enq_count = await conn.fetchval("SELECT COUNT(*) FROM public.enquiries")
        print(f"Final enquiries count: {enq_count}")
        notif_stats = await conn.fetch("SELECT status, COUNT(*) c FROM public.email_notifications GROUP BY status")
        print(f"Final email_notifications by status: {[dict(r) for r in notif_stats]}")
        admin_count = await conn.fetchval("SELECT COUNT(*) FROM public.admin_users")
        print(f"admin_users count: {admin_count}")
    finally:
        await conn.close()

asyncio.run(main())
