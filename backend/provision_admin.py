"""One-off private provisioning of the clinic's Supabase Auth admin account.

Creates the Auth user (email confirmed, NO password seeded) if missing, sends
an invite so the clinic owner sets their own password, and adds the user to
the public.admin_users allowlist. Prints the invite link once.
Idempotent: safe to re-run.
"""
import asyncio
import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

sys.path.insert(0, str(Path(__file__).parent))
from database import SessionLocal  # noqa: E402
from sqlalchemy import text  # noqa: E402

SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
if not SUPABASE_URL.startswith("https://"):
    # tolerate a pasted connection string: derive the project URL from the ref
    try:
        _userinfo = SUPABASE_URL.split("//", 1)[1].rsplit("@", 1)[0]
        _ref = _userinfo.split(":", 1)[0].split(".", 1)[-1]
        if _ref and _ref != _userinfo:
            SUPABASE_URL = f"https://{_ref}.supabase.co"
    except Exception:
        pass
SUPABASE_URL = SUPABASE_URL.rstrip("/")
KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
ADMIN_EMAIL = os.environ["ADMIN_AUTH_EMAIL"]


async def main() -> None:
    headers = {"apikey": KEY, "Authorization": f"Bearer {KEY}", "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=30) as http:
        # 1. Look up the user by email (paginated list filtered server-side)
        resp = await http.get(
            f"{SUPABASE_URL}/auth/v1/admin/users",
            params={"page": "1", "per_page": "200"},
            headers=headers,
        )
        resp.raise_for_status()
        users = resp.json().get("users", [])
        user = next((u for u in users if (u.get("email") or "").lower() == ADMIN_EMAIL.lower()), None)

        invited = False
        if user is None:
            # 2. Create without a password; email confirmed so no verification friction
            resp = await http.post(
                f"{SUPABASE_URL}/auth/v1/admin/users",
                headers=headers,
                json={"email": ADMIN_EMAIL, "email_confirm": True},
            )
            resp.raise_for_status()
            user = resp.json()
            invited = True

        user_id = user["id"]
        print("auth user:", user_id, "| email:", user.get("email"))

        # 3. Send the invite link (the owner sets their own password privately)
        if not user.get("invited_at"):
            resp = await http.post(
                f"{SUPABASE_URL}/auth/v1/admin/generate_link",
                headers=headers,
                json={"type": "invite", "email": ADMIN_EMAIL},
            )
            if resp.status_code == 200:
                link = resp.json().get("properties", {}).get("action_link", "")
                print("INVITE LINK (give to the clinic owner, valid once):")
                print(link)
            else:
                print("invite link generation failed:", resp.status_code, resp.text[:200])

        # 4. Allowlist the user ID
        async with SessionLocal() as session:
            await session.execute(
                text(
                    "INSERT INTO public.admin_users (auth_user_id, email, label) "
                    "VALUES (:uid, :em, 'Clinic owner') ON CONFLICT (auth_user_id) DO NOTHING"
                ),
                {"uid": user_id, "em": ADMIN_EMAIL},
            )
            await session.commit()
        print("allowlist row ensured")
        print("PROVISION_OK (invited fresh: %s)" % invited)


if __name__ == "__main__":
    asyncio.run(main())
