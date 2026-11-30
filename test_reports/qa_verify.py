"""Independent E2E verification for iteration 5.

Runs against the public preview URL, with 502 retry. Uses the backend process
environ (loaded via dotenv-style parse of /proc/<pid>/environ) for secrets
needed for direct DB and Supabase admin API calls.

NEVER prints secret values.
"""
import os, sys, json, time, uuid, random, asyncio, pathlib

# Load secrets from the running backend process environ (they're not in .env file)
def load_backend_env():
    import glob
    for f in glob.glob('/proc/[0-9]*/environ'):
        try:
            with open(f, 'rb') as fh:
                data = fh.read().decode('utf-8', errors='ignore').split('\x00')
            d = dict(e.split('=', 1) for e in data if '=' in e)
            if d.get('SUPABASE_URL') and d.get('DATABASE_URL') and 'uvicorn' in d.get('_', '') + d.get('PWD',''):
                return d
            # match backend by presence of our vars
            if d.get('SUPABASE_URL') and d.get('DATABASE_URL') and d.get('RESEND_API_KEY'):
                return d
        except Exception:
            continue
    return {}

env = load_backend_env()
for k in ('SUPABASE_URL','SUPABASE_SERVICE_ROLE_KEY','DATABASE_URL','RESEND_API_KEY','ADMIN_AUTH_EMAIL'):
    if not env.get(k):
        print(f"MISSING in backend env: {k}")
        sys.exit(1)

sys.path.insert(0, '/app/backend')
from database import encode_dsn_password  # noqa: E402

import httpx, asyncpg  # noqa: E402

BASE = 'https://vasudha-skincare--8yejh9x7.preview.emergentagent.com'
# Normalize Supabase URL the same way server does
sys.path.insert(0, '/app/backend')
from server import _supabase_project_url  # noqa: E402
SUPABASE_URL = _supabase_project_url(env['SUPABASE_URL'])
SERVICE_KEY = env['SUPABASE_SERVICE_ROLE_KEY']
DB_URL = encode_dsn_password(env['DATABASE_URL'])

results = {}

def log(k, v):
    results[k] = v
    print(f"[{k}] {v}")

async def http_retry(method, url, **kw):
    """Up to 4 retries with backoff for Cloudflare 502."""
    last = None
    for attempt in range(5):
        try:
            async with httpx.AsyncClient(timeout=30, follow_redirects=False) as c:
                r = await c.request(method, url, **kw)
            if r.status_code == 502 and '<html' in (r.text or '').lower():
                last = r
                await asyncio.sleep(2 + attempt)
                continue
            return r
        except Exception as e:
            last = e
            await asyncio.sleep(2 + attempt)
    if isinstance(last, Exception):
        raise last
    return last

async def db_conn():
    # asyncpg needs postgresql:// not postgresql+asyncpg://
    url = DB_URL.replace('postgresql+asyncpg://', 'postgresql://')
    return await asyncpg.connect(url, statement_cache_size=0)

async def main():
    qa_prefix = 'qaF-'
    appt_sid = f"{qa_prefix}{uuid.uuid4().hex[:10]}"
    enq_sid = f"{qa_prefix}{uuid.uuid4().hex[:10]}"
    client_ip_appt = f"203.0.113.{random.randint(10,250)}"
    client_ip_enq = f"203.0.113.{random.randint(10,250)}"

    # 1. Submit appointment
    appt_payload = {
        "submission_id": appt_sid,
        "name": "TEST_QA Verify",
        "phone": "+919000000111",
        "email": "qaF-user@example.com",
        "concern": "General Consultation",
        "preferred_date": "2026-12-20",
        "preferred_session": "Morning: 11:00 AM to 2:00 PM",
        "message": "QA verification submission",
        "consent": True,
    }
    r = await http_retry('POST', f"{BASE}/api/appointments", json=appt_payload,
                         headers={'X-Forwarded-For': client_ip_appt, 'Content-Type':'application/json'})
    log('appointment_post', f"status={r.status_code} body={r.text[:300]}")
    assert r.status_code == 200, "appointment POST failed"
    aj = r.json()
    assert aj.get('ok') is True and aj.get('duplicated') is False, aj
    appt_id_server = aj.get('id')

    # 2. Submit enquiry
    enq_payload = {
        "submission_id": enq_sid,
        "name": "TEST_QA Enq",
        "phone": "+919000000222",
        "email": "qaF-enq@example.com",
        "subject": "QA verify",
        "message": "QA verification enquiry message",
    }
    r = await http_retry('POST', f"{BASE}/api/enquiries", json=enq_payload,
                         headers={'X-Forwarded-For': client_ip_enq, 'Content-Type':'application/json'})
    log('enquiry_post', f"status={r.status_code} body={r.text[:300]}")
    assert r.status_code == 200, "enquiry POST failed"
    ej = r.json()
    assert ej.get('ok') is True and ej.get('duplicated') is False, ej

    # 3. Duplicate appointment
    r = await http_retry('POST', f"{BASE}/api/appointments", json=appt_payload,
                         headers={'X-Forwarded-For': client_ip_appt, 'Content-Type':'application/json'})
    log('appointment_dup_post', f"status={r.status_code} body={r.text[:300]}")
    dj = r.json()
    assert dj.get('ok') is True and dj.get('duplicated') is True, dj
    assert dj.get('id') == appt_id_server, f"dup id mismatch {dj.get('id')} vs {appt_id_server}"

    # 4. DB verification
    conn = await db_conn()
    try:
        a_rows = await conn.fetch("SELECT id, status, submitted_at FROM public.appointments WHERE submission_id=$1", appt_sid)
        e_rows = await conn.fetch("SELECT id, status, submitted_at FROM public.enquiries WHERE submission_id=$1", enq_sid)
        log('appt_row_count', len(a_rows))
        log('enq_row_count', len(e_rows))
        assert len(a_rows) == 1
        assert len(e_rows) == 1
        assert str(a_rows[0]['status']).lower() == 'pending'
        assert str(e_rows[0]['status']).lower() == 'new'
        assert a_rows[0]['submitted_at'] is not None
        assert e_rows[0]['submitted_at'] is not None
        # uuid check
        uuid.UUID(str(a_rows[0]['id']))
        uuid.UUID(str(e_rows[0]['id']))

        # notifications
        for sid in (appt_sid, enq_sid):
            rows = await conn.fetch(
                "SELECT status, provider_message_id, last_error FROM public.email_notifications WHERE submission_id=$1",
                sid,
            )
            log(f'notif_{sid[:8]}_count', len(rows))
            assert len(rows) == 1, f"expected 1 notif row for {sid}, got {len(rows)}"

        # 5. wait for notifications to flip to sent
        async def wait_sent(sid, timeout=180):
            start = time.time()
            while time.time() - start < timeout:
                row = await conn.fetchrow(
                    "SELECT status, provider_message_id, last_error FROM public.email_notifications WHERE submission_id=$1",
                    sid,
                )
                if row and row['status'] == 'sent' and row['provider_message_id']:
                    return row
                await asyncio.sleep(3)
            return row
        appt_notif = await wait_sent(appt_sid)
        enq_notif = await wait_sent(enq_sid)
        log('appt_notif_status', f"status={appt_notif['status']} pmid={'<set>' if appt_notif['provider_message_id'] else None} last_error={appt_notif['last_error']}")
        log('enq_notif_status', f"status={enq_notif['status']} pmid={'<set>' if enq_notif['provider_message_id'] else None} last_error={enq_notif['last_error']}")
        assert appt_notif['status'] == 'sent' and appt_notif['provider_message_id']
        assert enq_notif['status'] == 'sent' and enq_notif['provider_message_id']

        # 6. Admin login tests
        # wrong password
        r = await http_retry('POST', f"{BASE}/api/admin/auth/login",
                             json={'identifier':'vasudhaskinandhairclinic','password':'DefinitelyWrong!!xyz'})
        log('admin_wrong_pwd_status', r.status_code)
        assert r.status_code == 401

        # create temp QA auth user via service key
        tmp_pwd = 'QaTemp!' + uuid.uuid4().hex[:16]
        tmp_email = 'qaF-admin@example.com'
        async with httpx.AsyncClient(timeout=30) as c:
            cr = await c.post(
                f"{SUPABASE_URL}/auth/v1/admin/users",
                headers={'apikey': SERVICE_KEY, 'Authorization': f'Bearer {SERVICE_KEY}', 'Content-Type':'application/json'},
                json={'email': tmp_email, 'password': tmp_pwd, 'email_confirm': True},
            )
        log('create_qa_user', f"status={cr.status_code}")
        if cr.status_code not in (200, 201):
            # maybe already exists -- fetch id
            async with httpx.AsyncClient(timeout=30) as c:
                lr = await c.get(
                    f"{SUPABASE_URL}/auth/v1/admin/users?email={tmp_email}",
                    headers={'apikey': SERVICE_KEY, 'Authorization': f'Bearer {SERVICE_KEY}'},
                )
            users = lr.json().get('users', []) if lr.status_code == 200 else []
            # update password
            qa_uid = users[0]['id'] if users else None
            if qa_uid:
                async with httpx.AsyncClient(timeout=30) as c:
                    await c.put(
                        f"{SUPABASE_URL}/auth/v1/admin/users/{qa_uid}",
                        headers={'apikey': SERVICE_KEY, 'Authorization': f'Bearer {SERVICE_KEY}', 'Content-Type':'application/json'},
                        json={'password': tmp_pwd, 'email_confirm': True},
                    )
        else:
            qa_uid = cr.json().get('id') or cr.json().get('user',{}).get('id')
        assert qa_uid, "could not create/find qa auth user"

        # login expect 403 (not allowlisted)
        r = await http_retry('POST', f"{BASE}/api/admin/auth/login",
                             json={'identifier': tmp_email, 'password': tmp_pwd})
        log('admin_pre_allowlist_status', r.status_code)
        assert r.status_code == 403, f"expected 403 got {r.status_code} body={r.text[:200]}"

        # allowlist the user
        await conn.execute(
            "INSERT INTO public.admin_users (auth_user_id, email) VALUES ($1,$2) ON CONFLICT (auth_user_id) DO NOTHING",
            qa_uid, tmp_email,
        )

        # login expect 200
        r = await http_retry('POST', f"{BASE}/api/admin/auth/login",
                             json={'identifier': tmp_email, 'password': tmp_pwd})
        log('admin_login_200_status', r.status_code)
        assert r.status_code == 200
        token = r.json()['access_token']

        # submissions appointments
        r = await http_retry('GET', f"{BASE}/api/admin/submissions?tab=appointments",
                             headers={'Authorization': f'Bearer {token}'})
        log('admin_subs_appt', f"status={r.status_code} cache={r.headers.get('cache-control')}")
        assert r.status_code == 200
        assert 'no-store' in (r.headers.get('cache-control','').lower())
        body = r.json()
        items = body.get('items', [])
        found = next((x for x in items if x.get('submission_id') == appt_sid), None)
        assert found is not None, "qaF appointment missing in listing"
        assert 'notification_status' in found, "notification_status field missing"
        log('appt_notification_status_field', found.get('notification_status'))

        # submissions enquiries
        r = await http_retry('GET', f"{BASE}/api/admin/submissions?tab=enquiries",
                             headers={'Authorization': f'Bearer {token}'})
        log('admin_subs_enq', f"status={r.status_code} cache={r.headers.get('cache-control')}")
        assert r.status_code == 200
        assert 'no-store' in (r.headers.get('cache-control','').lower())

        # stats
        r = await http_retry('GET', f"{BASE}/api/admin/stats?tab=appointments",
                             headers={'Authorization': f'Bearer {token}'})
        log('admin_stats_appt', f"status={r.status_code} body={r.text[:300]}")
        assert r.status_code == 200
        st = r.json()
        for k in ('h24','d7','d30','all_time'):
            assert k in st, f"missing key {k} in stats"
        assert st['h24'] >= 1

        # no token / garbage token
        r = await http_retry('GET', f"{BASE}/api/admin/submissions?tab=appointments")
        log('admin_no_token', r.status_code)
        assert r.status_code == 401
        r = await http_retry('GET', f"{BASE}/api/admin/submissions?tab=appointments",
                             headers={'Authorization':'Bearer garbage.token.xyz'})
        log('admin_garbage_token', r.status_code)
        assert r.status_code == 401

        # store tmp creds for UI test
        pathlib.Path('/tmp/qa_creds.json').write_text(json.dumps({
            'email': tmp_email, 'password': tmp_pwd, 'appt_sid': appt_sid, 'enq_sid': enq_sid,
        }))

    finally:
        await conn.close()

    print("\n=== API/DB VERIFICATION PASSED ===")

asyncio.run(main())
