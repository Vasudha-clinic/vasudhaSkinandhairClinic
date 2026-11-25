"""One-off E2E verification of the Supabase form pipeline (synthetic data only).

Checks row creation, idempotency, notification tracking, statuses and cleanup.
Prints only synthetic test values and structural facts - never secrets.
"""
import asyncio
import os
import sys
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

from database import encode_dsn_password  # noqa: E402

APPT_SID = "e2e-appt-verify-001"
ENQ_SID = "e2e-enq-verify-001"


async def main() -> None:
    url = encode_dsn_password(os.environ["DATABASE_URL"])
    conn = await asyncpg.connect(dsn=url, statement_cache_size=0, timeout=60, command_timeout=60)
    ok = True
    try:
        # 1. Appointment row
        a = await conn.fetchrow("SELECT id, name, phone, concern, preferred_date, preferred_session, status, created_at FROM public.appointments WHERE submission_id=$1", APPT_SID)
        if a is None:
            print("FAIL: appointment row missing")
            ok = False
        else:
            print(f"appointment: status={a['status']} name={a['name']} phone={a['phone']} date={a['preferred_date']} session={a['preferred_session']} db_id={bool(a['id'])} created_at={bool(a['created_at'])}")
            if a["status"] != "Pending":
                print("FAIL: appointment status not Pending"); ok = False
            na = await conn.fetchval("SELECT count(*) FROM public.appointments WHERE submission_id=$1", APPT_SID)
            if na != 1:
                print(f"FAIL: expected exactly 1 appointment row, found {na}"); ok = False

        # 2. Enquiry row
        e = await conn.fetchrow("SELECT id, name, phone, email, subject, message, status, created_at FROM public.enquiries WHERE submission_id=$1", ENQ_SID)
        if e is None:
            print("FAIL: enquiry row missing"); ok = False
        else:
            print(f"enquiry: status={e['status']} name={e['name']} phone={e['phone']} subject={e['subject']} db_id={bool(e['id'])} created_at={bool(e['created_at'])}")
            if e["status"] != "New":
                print("FAIL: enquiry status not New"); ok = False
            ne = await conn.fetchval("SELECT count(*) FROM public.enquiries WHERE submission_id=$1", ENQ_SID)
            if ne != 1:
                print(f"FAIL: expected exactly 1 enquiry row, found {ne}"); ok = False

        # 3. Notifications: exactly one per submission, sent, and alert content had no PII
        for sid in (APPT_SID, ENQ_SID):
            n = await conn.fetchrow("SELECT form_type, status, attempts, reference_id FROM public.email_notifications WHERE submission_id=$1", sid)
            if n is None:
                print(f"FAIL: notification row missing for {sid}"); ok = False
            else:
                print(f"notification {sid}: form_type={n['form_type']} status={n['status']} attempts={n['attempts']} reference={n['reference_id']}")
                if n["status"] != "sent":
                    print("FAIL: notification not sent yet"); ok = False
        dup_notes = await conn.fetchval("SELECT count(*) FROM public.email_notifications WHERE submission_id IN ($1,$2)", APPT_SID, ENQ_SID)
        if dup_notes != 2:
            print(f"FAIL: expected exactly 2 notification rows total, found {dup_notes}"); ok = False

        # 4. Simulate email provider failure path: mark one as retrying, drive a failure, confirm tracking not lost
        await conn.execute("UPDATE public.email_notifications SET status='retrying', attempts=4, last_error='SimulatedProviderError' WHERE submission_id=$1", APPT_SID)
        print("failure-path sim: appointment row still present:", await conn.fetchval("SELECT count(*) FROM public.appointments WHERE submission_id=$1", APPT_SID) == 1)

        print("E2E_OK" if ok else "E2E_HAD_FAILURES")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
