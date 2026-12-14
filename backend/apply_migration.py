"""One-off helper: apply the non-destructive forms migration to Supabase.

Reads DATABASE_URL from the backend environment. Never prints the URL.
Safe to re-run (create-if-missing / add-column-if-missing only).
"""
import asyncio
import os
import sys
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

from database import DATABASE_URL as _RAW_URL, encode_dsn_password

load_dotenv(Path(__file__).parent / ".env")

SQL_PATH = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/app/supabase/migration_forms.sql")


async def main() -> None:
    url = encode_dsn_password(_RAW_URL)
    if not url:
        print("FAIL: DATABASE_URL not set")
        sys.exit(1)
    sql = SQL_PATH.read_text()
    conn = await asyncpg.connect(dsn=url, statement_cache_size=0, timeout=60, command_timeout=60)
    try:
        await conn.execute(sql)
        # --- verification (prints only structural facts, never data or secrets) ---
        tables = await conn.fetch(
            "SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename IN ('appointments','enquiries','email_notifications') ORDER BY tablename"
        )
        print("tables:", sorted(r["tablename"] for r in tables))
        for t in ("appointments", "enquiries", "email_notifications"):
            rls = await conn.fetchval("SELECT relrowsecurity FROM pg_class WHERE relnamespace='public'::regnamespace AND relname=$1", t)
            priv = await conn.fetchval(
                "SELECT count(*) FROM information_schema.role_table_grants WHERE table_schema='public' AND table_name=$1 AND grantee IN ('anon','authenticated') AND privilege_type IN ('SELECT','INSERT','UPDATE','DELETE')",
                t,
            )
            policies = await conn.fetchval("SELECT count(*) FROM pg_policies WHERE schemaname='public' AND tablename=$1", t)
            print(f"{t}: rls={rls} anon_auth_grants={priv} policies={policies}")
        cols_a = await conn.fetch("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name='appointments' ORDER BY ordinal_position")
        print("appointments columns:", [r["column_name"] for r in cols_a])
        cols_e = await conn.fetch("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name='enquiries' ORDER BY ordinal_position")
        print("enquiries columns:", [r["column_name"] for r in cols_e])
        print("MIGRATION_OK")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
