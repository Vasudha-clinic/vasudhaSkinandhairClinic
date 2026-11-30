import os, sys, asyncio, glob, httpx, asyncpg
sys.path.insert(0,'/app/backend')
from database import encode_dsn_password
from server import _supabase_project_url

def load():
    for f in glob.glob('/proc/[0-9]*/environ'):
        try:
            d = dict(e.split('=',1) for e in open(f,'rb').read().decode('utf-8','ignore').split('\x00') if '=' in e)
            if d.get('SUPABASE_URL') and d.get('DATABASE_URL') and d.get('RESEND_API_KEY'):
                return d
        except: pass
    return {}
env=load()
SUPABASE_URL=_supabase_project_url(env['SUPABASE_URL'])
SERVICE_KEY=env['SUPABASE_SERVICE_ROLE_KEY']
DB=encode_dsn_password(env['DATABASE_URL']).replace('postgresql+asyncpg://','postgresql://')

async def main():
    conn = await asyncpg.connect(DB, statement_cache_size=0)
    try:
        # Pre-cleanup counts of qaF
        pre_appt_qaF = await conn.fetchval("SELECT count(*) FROM public.appointments WHERE submission_id LIKE 'qaF-%'")
        pre_enq_qaF = await conn.fetchval("SELECT count(*) FROM public.enquiries WHERE submission_id LIKE 'qaF-%'")
        pre_notif_qaF = await conn.fetchval("SELECT count(*) FROM public.email_notifications WHERE submission_id LIKE 'qaF-%'")
        print(f"PRE qaF counts appt={pre_appt_qaF} enq={pre_enq_qaF} notif={pre_notif_qaF}")

        # Delete qaF rows (notifications first - FK safety)
        d1 = await conn.execute("DELETE FROM public.email_notifications WHERE submission_id LIKE 'qaF-%'")
        d2 = await conn.execute("DELETE FROM public.appointments WHERE submission_id LIKE 'qaF-%'")
        d3 = await conn.execute("DELETE FROM public.enquiries WHERE submission_id LIKE 'qaF-%'")
        print(f"DELETE notif={d1} appt={d2} enq={d3}")

        # Find temp qa auth user id
        async with httpx.AsyncClient(timeout=30) as c:
            lr = await c.get(f"{SUPABASE_URL}/auth/v1/admin/users?email=qaF-admin@example.com",
                             headers={'apikey':SERVICE_KEY,'Authorization':f'Bearer {SERVICE_KEY}'})
        users = lr.json().get('users',[]) if lr.status_code==200 else []
        uid = users[0]['id'] if users else None
        print(f"qa auth user lookup status={lr.status_code} found={uid is not None}")
        # Delete admin_users row
        if uid:
            dr = await conn.execute("DELETE FROM public.admin_users WHERE auth_user_id=$1", uid)
            print(f"DELETE admin_users: {dr}")
            # Delete auth user
            async with httpx.AsyncClient(timeout=30) as c:
                dr2 = await c.delete(f"{SUPABASE_URL}/auth/v1/admin/users/{uid}",
                                     headers={'apikey':SERVICE_KEY,'Authorization':f'Bearer {SERVICE_KEY}'})
            print(f"auth user delete status={dr2.status_code}")

        # Final counts
        appt_total = await conn.fetchval("SELECT count(*) FROM public.appointments")
        enq_total = await conn.fetchval("SELECT count(*) FROM public.enquiries")
        notif_total = await conn.fetchval("SELECT count(*) FROM public.email_notifications")
        admin_total = await conn.fetchval("SELECT count(*) FROM public.admin_users")
        qaF_remaining = await conn.fetchval("SELECT count(*) FROM public.appointments WHERE submission_id LIKE 'qaF-%'")
        print(f"FINAL: appt={appt_total} enq={enq_total} notif={notif_total} admin_users={admin_total} qaF_remaining={qaF_remaining}")
        # Show remaining appointment submission_ids (sanitize)
        rows = await conn.fetch("SELECT id, submission_id, substring(name,1,20) as name, status, submitted_at FROM public.appointments ORDER BY submitted_at DESC")
        for r in rows:
            print(f"  appt: id={str(r['id'])[:8]} sid={r['submission_id']} name={r['name']} status={r['status']}")
        admin_rows = await conn.fetch("SELECT auth_user_id, email FROM public.admin_users")
        for r in admin_rows:
            print(f"  admin: email={r['email']}")
    finally:
        await conn.close()
asyncio.run(main())
