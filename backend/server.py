import os
import re
import ipaddress
import logging
import uuid
from contextlib import suppress
from datetime import datetime, timedelta, timezone
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from typing import List, Optional
from urllib.parse import urlparse

import asyncio
import time
from collections import deque

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

import bcrypt
import httpx
import jwt
from fastapi import Depends, FastAPI, APIRouter, HTTPException, Query, Request, Response
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from pymongo import ASCENDING, DESCENDING, IndexModel
from sqlalchemy import text
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse

from database import DATABASE_URL, SessionLocal, dispose_engine

ROOT_DIR = Path(__file__).parent

mongo_url = os.environ["MONGO_URL"]
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ["DB_NAME"]]

INDEXES: dict = {
    "enquiries": [
        IndexModel([("created_at", DESCENDING)], name="created_at_desc"),
        IndexModel([("status", ASCENDING)], name="status"),
    ],
    "services": [IndexModel([("order", ASCENDING)], name="order")],
    "login_attempts": [IndexModel([("identifier", ASCENDING)], name="identifier")],
}

async def ensure_indexes() -> None:
    for collection, models in INDEXES.items():
        for model in models:
            try:
                await db[collection].create_indexes([model])
            except Exception as exc:
                logging.getLogger(__name__).error("ensure_indexes(%s): %s", collection, exc)

app = FastAPI()
api_router = APIRouter(prefix="/api")

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

JWT_SECRET = os.environ["JWT_SECRET"]
JWT_ALGORITHM = "HS256"

# Rebuilt admin dashboard (2026-12): username/password stored as bcrypt in
# Supabase public.admin_accounts. Seeded ONCE on startup if the table is empty
# — never reconciled, so an in-app password change is never reverted.
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "").strip().lower()
ADMIN_INITIAL_PASSWORD = os.environ.get("ADMIN_INITIAL_PASSWORD", "")
ADMIN_ACCESS_TTL_MINUTES = 60
ADMIN_REFRESH_TTL_DAYS = 7

# ---------------------------------------------------------------------------
# Transactional email: direct Resend (RESEND_API_KEY) with the Emergent
# managed proxy as fallback. All keys stay server-side.
# ---------------------------------------------------------------------------
EMAIL_BASE_URL = "https://integrations.emergentagent.com"
EMAIL_FROM_NAME = os.environ["EMAIL_FROM_NAME"]
EMAIL_REPLY_TO = os.environ.get("EMAIL_REPLY_TO")

RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "")
RESEND_FROM_EMAIL = os.environ.get("RESEND_FROM_EMAIL", "")
# Clinic destination for form alerts (explicitly requested by the clinic owner)
CLINIC_NOTIFICATION_EMAIL = os.environ.get("CLINIC_NOTIFICATION_EMAIL", "vasudhaskinclinic@gmail.com")

_SHORTENERS = ("bit.ly", "tinyurl.com", "t.co", "is.gd", "cutt.ly", "goo.gl", "rebrand.ly")
_CRED_ASK = ("reply with your password", "reply with the code", "send your password", "cvv",
             "send us your password", "enter your password below", "confirm your card number",
             "your full card number", "seed phrase", "recovery phrase", "verify your card",
             "social security number", "confirm your bank details")
_HOSTISH = re.compile(r"\b(?:https?://)?((?:[a-z0-9-]+\.)+[a-z]{2,})", re.I)


def _host_ok(host: str) -> bool:
    if not host or "xn--" in host:
        return False
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        pass
    return not any(host == s or host.endswith("." + s) for s in _SHORTENERS)


def _same_site(shown: str, real: str) -> bool:
    return shown == real or real.endswith("." + shown) or shown.endswith("." + real)


class _EmailScan(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.urls, self.anchors = set(), [], []
        self._href, self._text = None, []

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag.lower())
        self.urls += [v for k, v in attrs if k.lower() in ("href", "src") and v]
        if tag.lower() == "a":
            self._href = dict((k.lower(), v) for k, v in attrs).get("href")
            self._text = []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag.lower() == "a" and self._href is not None:
            self.anchors.append((self._href, "".join(self._text)))
            self._href, self._text = None, []


def _assert_safe_email(subject: str, html: str) -> None:
    scan = _EmailScan()
    scan.feed(html)
    if scan.tags & {"form", "input", "textarea", "select"}:
        raise ValueError("No forms or input fields in email (G2)")
    body = f"{subject}\n{html}".lower()
    for p in _CRED_ASK:
        if p in body:
            raise ValueError(f"Email asks the recipient for credentials: {p!r} (G2)")
    for url in scan.urls:
        low = url.strip().lower()
        if low.startswith(("mailto:", "tel:", "cid:", "#")):
            continue
        if not low.startswith("https://"):
            raise ValueError(f"Email links/assets must be absolute https: {url!r} (G3)")
        host = urlparse(low).hostname or ""
        if not _host_ok(host) or urlparse(low).username is not None:
            raise ValueError(f"Shortened, numeric-host or credential-bearing URL: {url!r} (G3)")
    for href, anchor_text in scan.anchors:
        real = urlparse(href.strip().lower()).hostname or ""
        if not real:
            continue
        for m in _HOSTISH.finditer(anchor_text):
            if not _same_site(m.group(1).lower(), real):
                raise ValueError(f"Anchor text {m.group(1)!r} != real link host {real!r} (G3)")


async def _send_via_proxy(to: str, subject: str, html: str, reply_to: str | None = None) -> str | None:
    """Emergent managed Resend proxy (always available; used directly or as fallback)."""
    payload = {"to": [to], "subject": subject, "html": html, "from_name": EMAIL_FROM_NAME}
    if reply_to or EMAIL_REPLY_TO:
        payload["contact_email"] = reply_to or EMAIL_REPLY_TO
    try:
        async with httpx.AsyncClient(timeout=30) as http_client:
            resp = await http_client.post(
                f"{EMAIL_BASE_URL}/api/v1/email/send",
                headers={"X-Email-Key": EMAIL_KEY},
                json=payload,
            )
        resp.raise_for_status()
        return resp.json().get("id")
    except httpx.HTTPStatusError as e:
        try:
            code = e.response.json().get("code", "")
        except ValueError:
            code = ""
        if code in ("insufficient_credits", "integration_disabled", "daily_limit_reached", "rate_limited"):
            logger.warning(f"Email paused: {code} ({e.response.status_code}): {e.response.json().get('message', '')}")
            raise HTTPException(status_code=503, detail="Email is temporarily unavailable")
        logger.error(f"Email send failed: {e.response.status_code} {e.response.text}")
        raise HTTPException(status_code=502, detail="Failed to send email")
    except Exception as e:
        logger.error(f"Email send error: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to send email")


async def send_email(*, to: str, subject: str, html: str, reply_to: str | None = None, idempotency_key: str | None = None) -> str | None:
    """Send an email via direct Resend when configured, else the managed proxy.

    Returns the provider message ID on acceptance (None if the provider does
    not return one). Never logs form contents.
    """
    _assert_safe_email(subject, html)
    if not RESEND_API_KEY:
        return await _send_via_proxy(to, subject, html, reply_to)
    from_email = RESEND_FROM_EMAIL or EMAIL_FROM_NAME
    payload = {"from": f"{EMAIL_FROM_NAME} <{from_email}>", "to": [to], "subject": subject, "html": html}
    if reply_to or EMAIL_REPLY_TO:
        payload["reply_to"] = reply_to or EMAIL_REPLY_TO
    headers = {"Authorization": f"Bearer {RESEND_API_KEY}", "Content-Type": "application/json"}
    if idempotency_key:
        # Stable per record; Resend deduplicates retries while the key is valid (24h).
        headers["Idempotency-Key"] = f"vasudha-alert-{idempotency_key}"
    try:
        async with httpx.AsyncClient(timeout=30) as http_client:
            resp = await http_client.post("https://api.resend.com/emails", headers=headers, json=payload)
        if resp.status_code >= 400:
            # Resend errors carry a message; log code only, never content.
            try:
                err_name = resp.json().get("name", "")
            except (ValueError, KeyError):
                err_name = "non-json-error-body"
            logger.error("Resend send failed: %s %s", resp.status_code, err_name)
            if resp.status_code in (401, 403, 404):
                # account/domain configuration problem — fall back to the
                # managed proxy so clinic alerts keep flowing; the owner
                # fixes the Resend setup (verified From domain / key).
                return await _send_via_proxy(to, subject, html, reply_to)
            raise HTTPException(status_code=502, detail="Failed to send email")
        return resp.json().get("id")
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Email send error: %s", type(e).__name__)
        raise HTTPException(status_code=502, detail="Failed to send email")


def _ist(dt: datetime) -> str:
    ist = timezone(timedelta(hours=5, minutes=30))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(ist).strftime("%d %B %Y, %I:%M %p IST")


def _alert_subject(form_type: str) -> str:
    if form_type == "appointment":
        return "New appointment request | Vasudha Skin and Hair Clinic"
    return "New website enquiry | Vasudha Skin and Hair Clinic"


def _admin_dashboard_url() -> str | None:
    base = (os.environ.get("FRONTEND_URL") or os.environ.get("PUBLIC_SITE_URL") or "").strip().rstrip("/")
    return f"{base}/admin" if base and base.startswith("https://") else None


def _alert_email_html(form_type: str, reference_id: str, received_at: datetime) -> str:
    label = "appointment request" if form_type == "appointment" else "website enquiry"
    admin_url = _admin_dashboard_url()
    admin_link = (
        f'<a href="{escape(admin_url)}" style="display:inline-block;margin-top:14px;background:#2F5D50;color:#ffffff;text-decoration:none;padding:10px 20px;border-radius:999px;font-size:13px;font-weight:600">Open the clinic admin dashboard</a>'
        if admin_url
        else '<p style="margin:0;font-size:13px;color:#2B241E">Sign in at /admin to review it.</p>'
    )
    return (
        '<div style="background:#FAF9F6;padding:24px;font-family:Arial,sans-serif">'
        f'<div style="max-width:560px;margin:0 auto;background:#ffffff;border:1px solid #E5E0D8;border-radius:12px">'
        '<div style="padding:20px 24px;border-bottom:1px solid #E5E0D8">'
        f'<p style="margin:0;color:#E8785A;font-size:12px;letter-spacing:2px;text-transform:uppercase">{escape(EMAIL_FROM_NAME)}</p>'
        f'<h1 style="margin:6px 0 0;color:#2B241E;font-size:20px">New {escape(label)} received</h1>'
        '</div>'
        '<table role="presentation" style="border-collapse:collapse;width:100%;padding:8px 24px"><tbody>'
        f'<tr><td style="padding:8px 16px 8px 24px;color:#6B6258;font-size:13px;vertical-align:top">Submission type</td>'
        f'<td style="padding:8px 24px 8px 0;color:#2B241E;font-size:14px;vertical-align:top">{escape(label.capitalize())}</td></tr>'
        f'<tr><td style="padding:8px 16px 8px 24px;color:#6B6258;font-size:13px;vertical-align:top">Reference ID</td>'
        f'<td style="padding:8px 24px 8px 0;color:#2B241E;font-size:14px;vertical-align:top">{escape(reference_id)}</td></tr>'
        f'<tr><td style="padding:8px 16px 8px 24px;color:#6B6258;font-size:13px;vertical-align:top">Received</td>'
        f'<td style="padding:8px 24px 8px 0;color:#2B241E;font-size:14px;vertical-align:top">{escape(_ist(received_at))}</td></tr>'
        '</tbody></table>'
        '<div style="padding:16px 24px 24px">'
        '<p style="margin:0;font-size:13px;color:#2B241E">The full details are visible only in the protected admin dashboard.</p>'
        f'{admin_link}'
        '<p style="margin:14px 0 0;font-size:12px;color:#8A8178">This is a request alert, not a confirmed booking. We never ask for your password or card details by email.</p>'
        '</div></div></div>'
    )


# ---------------------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------------------
def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------
class AppointmentIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str = Field(min_length=2, max_length=100)
    phone: str = Field(min_length=7, max_length=15)
    email: EmailStr
    concern: str = Field(min_length=1, max_length=160)
    preferred_date: str = Field(min_length=10, max_length=10)
    preferred_session: str = Field(min_length=3, max_length=60)
    message: Optional[str] = Field(default=None, max_length=2000)
    consent: bool = False
    submission_id: Optional[str] = Field(default=None, max_length=64)


class ContactEnquiryIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str = Field(min_length=2, max_length=100)
    phone: Optional[str] = Field(default=None, max_length=15)
    email: Optional[EmailStr] = None
    subject: Optional[str] = Field(default=None, max_length=160)
    message: Optional[str] = Field(default=None, max_length=2000)
    submission_id: Optional[str] = Field(default=None, max_length=64)


# ---------------------------------------------------------------------------
# Public routes
# ---------------------------------------------------------------------------
@api_router.get("/")
async def root():
    return {"message": "Vasudha Skin and Hair Clinic API", "status": "ok"}


@api_router.get("/services")
async def get_services():
    services = await db.services.find({"active": True}, {"_id": 0}).sort("order", ASCENDING).to_list(100)
    return services


PHONE_RE = re.compile(r"^(\+91|0)?[6-9]\d{9}$")
ALLOWED_SESSIONS = {"Morning: 11:00 AM to 2:00 PM", "Evening: 5:30 PM to 8:30 PM"}
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_NOTIFY_ATTEMPTS = 5


class _SlidingWindowLimiter:
    """Small in-process per-IP rate limiter for public form submissions."""

    def __init__(self, max_events: int, window_seconds: float):
        self.max_events = max_events
        self.window = window_seconds
        self._events: dict = {}
        self._lock = asyncio.Lock()

    async def allow(self, key: str) -> bool:
        now = time.monotonic()
        async with self._lock:
            bucket = self._events.get(key)
            if bucket is None:
                bucket = deque()
                self._events[key] = bucket
            while bucket and now - bucket[0] > self.window:
                bucket.popleft()
            if len(bucket) >= self.max_events:
                return False
            bucket.append(now)
            if len(self._events) > 10000:
                for k in [k for k, b in self._events.items() if not b][: 5000]:
                    self._events.pop(k, None)
            return True


FORM_LIMITER = _SlidingWindowLimiter(max_events=5, window_seconds=300)


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _clean_submission_id(raw: Optional[str]) -> str:
    value = (raw or "").strip()[:64]
    return value if value else str(uuid.uuid4())


async def _supabase_insert_once(table: str, params: dict, form_type: str | None = None, unique_key: str = "submission_id") -> tuple:
    """Insert one row keyed on `unique_key`; returns (row, inserted).

    When `form_type` is given, the pending email-notification row is recorded
    in the SAME database transaction as the submission. If a row with the same
    key already exists (double-click or network retry), the existing row is
    returned and nothing new is written.
    """
    if not DATABASE_URL or SessionLocal is None:
        raise HTTPException(status_code=503, detail="Submission service is temporarily unavailable. Please try again shortly.")
    cols = list(params.keys())
    col_sql = ", ".join(cols)
    bind_sql = ", ".join(f":{c}" for c in cols)
    # matches the partial unique index created by the migration
    conflict_where = f"WHERE {unique_key} IS NOT NULL"
    try:
        async with SessionLocal() as session:
            result = await session.execute(
                text(f"INSERT INTO public.{table} ({col_sql}) VALUES ({bind_sql}) ON CONFLICT ({unique_key}) {conflict_where} DO NOTHING"),
                params,
            )
            inserted = (result.rowcount or 0) == 1
            row = (
                await session.execute(
                    text(f"SELECT id, created_at FROM public.{table} WHERE {unique_key} = :k"),
                    {"k": params[unique_key]},
                )
            ).mappings().first()
            if inserted and form_type:
                # pending alert recorded atomically with the submission
                await session.execute(
                    text(
                        "INSERT INTO public.email_notifications (submission_id, reference_id, form_type, status, attempts, received_at) "
                        "VALUES (:sid, :rid, :ft, 'pending', 0, now()) ON CONFLICT (submission_id) DO NOTHING"
                    ),
                    {"sid": params[unique_key], "rid": str(row["id"]), "ft": form_type},
                )
            await session.commit()
            if row is None:
                raise HTTPException(status_code=502, detail="We could not submit your request right now. Please try again.")
            return dict(row), inserted
    except HTTPException:
        raise
    except Exception as exc:
        # Never log form contents; only the failure type.
        logger.error("Supabase insert failed for %s: %s", table, type(exc).__name__)
        raise HTTPException(status_code=502, detail="We could not submit your request right now. Please try again.") from None


# Resend idempotency keys are deduplicated for 24 hours; bound retries to that window.
NOTIFY_RETRY_WINDOW = timedelta(hours=24)


async def _deliver_notification(submission_id: str) -> None:
    """Send the alert for one saved record and track it under a stable key."""
    row = None
    try:
        async with SessionLocal() as session:
            row = (
                await session.execute(
                    text("SELECT reference_id, form_type, received_at, attempts, status, provider_message_id FROM public.email_notifications WHERE submission_id = :k"),
                    {"k": submission_id},
                )
            ).mappings().first()
    except Exception as exc:
        logger.warning("Notification lookup failed: %s", type(exc).__name__)
        return
    if not row or row["status"] == "sent":
        return
    age = datetime.now(timezone.utc) - (row["received_at"] if row["received_at"].tzinfo else row["received_at"].replace(tzinfo=timezone.utc))
    if age > NOTIFY_RETRY_WINDOW:
        # outside Resend's deduplication window — stop retrying, surface to admins
        try:
            async with SessionLocal() as session:
                await session.execute(
                    text("UPDATE public.email_notifications SET status = 'failed', last_error = 'RetryWindowExceeded', updated_at = now() WHERE submission_id = :k AND status <> 'sent'"),
                    {"k": submission_id},
                )
                await session.commit()
        except Exception:
            logger.error("Notification expire update failed for %s", submission_id)
        logger.error("Alert exceeded retry window for %s", submission_id)
        return
    message_id = None
    try:
        message_id = await send_email(
            to=CLINIC_NOTIFICATION_EMAIL,
            subject=_alert_subject(row["form_type"]),
            html=_alert_email_html(row["form_type"], str(row["reference_id"] or submission_id), row["received_at"]),
            idempotency_key=submission_id,
        )
    except Exception as exc:
        attempts = (row["attempts"] or 0) + 1
        status = "retrying" if attempts < MAX_NOTIFY_ATTEMPTS else "failed"
        try:
            async with SessionLocal() as session:
                await session.execute(
                    text("UPDATE public.email_notifications SET attempts = :a, status = :s, last_error = :e, updated_at = now() WHERE submission_id = :k"),
                    {"a": attempts, "s": status, "e": type(exc).__name__, "k": submission_id},
                )
                await session.commit()
        except Exception:
            logger.error("Notification status update failed for %s", submission_id)
        if status == "retrying":
            await asyncio.sleep(min(30 * attempts, 300))
            await _deliver_notification(submission_id)
        else:
            logger.error("Alert exhausted retries for %s (visible in admin dashboard)", submission_id)
        return
    try:
        async with SessionLocal() as session:
            await session.execute(
                text("UPDATE public.email_notifications SET status = 'sent', attempts = attempts + 1, last_error = NULL, provider_message_id = :m, updated_at = now() WHERE submission_id = :k"),
                {"m": message_id, "k": submission_id},
            )
            await session.commit()
    except Exception as exc:
        logger.warning("Notification sent-flag update failed: %s", type(exc).__name__)


def _trigger_notification(submission_id: str) -> None:
    """Fire background delivery for the pending alert row (recorded atomically)."""
    if not DATABASE_URL or SessionLocal is None:
        logger.warning("Alert skipped: submission store not configured")
        return
    asyncio.create_task(_deliver_notification(submission_id))


# ---------------------------------------------------------------------------
# Rebuilt admin auth (2026-12): username + bcrypt password in
# public.admin_accounts (server-side only), JWT HS256 access/refresh tokens.
# ---------------------------------------------------------------------------
ADMIN_APPT_STATUSES = ("Pending", "Confirmed", "Completed", "Cancelled")
ADMIN_ENQ_STATUSES = ("New", "Contacted", "Resolved")


class AdminLoginIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    username: str = Field(min_length=3, max_length=64)
    # min_length 1: short guesses must still reach the brute-force counter,
    # never bounce off validation with unlimited uncounted attempts
    password: str = Field(min_length=1, max_length=128)


class AdminStatusIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    status: str = Field(min_length=2, max_length=20)


class AdminPasswordChangeIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    current_password: str = Field(min_length=6, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


def create_admin_tokens(username: str) -> tuple[str, str]:
    now = datetime.now(timezone.utc)
    access = jwt.encode(
        {"sub": username, "type": "access", "exp": now + timedelta(minutes=ADMIN_ACCESS_TTL_MINUTES)},
        JWT_SECRET, algorithm=JWT_ALGORITHM,
    )
    refresh = jwt.encode(
        {"sub": username, "type": "admin_refresh", "exp": now + timedelta(days=ADMIN_REFRESH_TTL_DAYS)},
        JWT_SECRET, algorithm=JWT_ALGORITHM,
    )
    return access, refresh


def _decode_admin_token(token: str, expected_type: str) -> dict:
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Session expired. Please sign in again.")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid session. Please sign in again.")
    if payload.get("type") != expected_type or not payload.get("sub"):
        raise HTTPException(status_code=401, detail="Invalid session. Please sign in again.")
    return payload


async def require_admin(request: Request) -> dict:
    """Verify the Bearer access token and that the account still exists."""
    header = request.headers.get("Authorization", "")
    token = header[7:] if header.startswith("Bearer ") else ""
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    payload = _decode_admin_token(token, "access")
    username = payload["sub"]
    async with SessionLocal() as session:
        row = (
            await session.execute(
                text("SELECT username FROM public.admin_accounts WHERE username = :u"), {"u": username}
            )
        ).first()
        await session.commit()
    if not row:
        raise HTTPException(status_code=401, detail="Not authorised")
    return {"username": username}


@api_router.post("/admin/auth/login")
async def admin_login(input: AdminLoginIn, request: Request, response: Response):
    if not DATABASE_URL or SessionLocal is None:
        raise HTTPException(status_code=503, detail="Admin portal is not configured. Please contact the clinic administrator.")
    username = input.username.strip().lower()
    # brute-force lockout: 5 failed attempts per IP+username -> 15 minutes
    ident = f"admin:{_client_ip(request)}:{username}"
    attempt = await db.login_attempts.find_one({"identifier": ident})
    if attempt and attempt.get("locked_until"):
        locked_until = datetime.fromisoformat(attempt["locked_until"])
        if datetime.now(timezone.utc) < locked_until:
            raise HTTPException(status_code=429, detail="Too many attempts. Try again in 15 minutes.")
    try:
        async with SessionLocal() as session:
            row = (
                await session.execute(
                    text("SELECT username, password_hash FROM public.admin_accounts WHERE username = :u"),
                    {"u": username},
                )
            ).mappings().first()
            await session.commit()
    except Exception:
        logger.error("Admin login account lookup failed")
        raise HTTPException(status_code=502, detail="Could not sign you in right now. Please try again.")
    if not row or not verify_password(input.password, row["password_hash"]):
        count = ((attempt or {}).get("count") or 0) + 1
        await db.login_attempts.update_one(
            {"identifier": ident},
            {
                "$inc": {"count": 1},
                "$set": {
                    "locked_until": (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat()
                    if count >= 5
                    else None,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                },
            },
            upsert=True,
        )
        raise HTTPException(status_code=401, detail="Incorrect username or password")
    await db.login_attempts.delete_one({"identifier": ident})
    access, refresh = create_admin_tokens(username)
    try:
        async with SessionLocal() as session:
            await session.execute(
                text("UPDATE public.admin_accounts SET last_login_at = now(), updated_at = now() WHERE username = :u"),
                {"u": username},
            )
            await session.commit()
    except Exception:
        logger.warning("Admin last_login_at update failed (non-fatal)")
    # never cache session-bearing responses
    response.headers["Cache-Control"] = "no-store"
    return {
        "ok": True,
        "access_token": access,
        "refresh_token": refresh,
        "expires_in": ADMIN_ACCESS_TTL_MINUTES * 60,
        "user": {"username": username},
    }


@api_router.post("/admin/auth/logout")
async def admin_logout(response: Response):
    # stateless JWT: the client discards the session; nothing to revoke server-side
    response.headers["Cache-Control"] = "no-store"
    return {"ok": True}


@api_router.get("/admin/auth/me")
async def admin_me(response: Response, admin: dict = Depends(require_admin)):
    response.headers["Cache-Control"] = "no-store"
    return {"ok": True, "user": admin}


@api_router.post("/admin/auth/refresh")
async def admin_refresh(request: Request, response: Response):
    header = request.headers.get("Authorization", "")
    token = header[7:] if header.startswith("Bearer ") else ""
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    payload = _decode_admin_token(token, "admin_refresh")
    username = payload["sub"]
    async with SessionLocal() as session:
        row = (
            await session.execute(
                text("SELECT username FROM public.admin_accounts WHERE username = :u"), {"u": username}
            )
        ).first()
        await session.commit()
    if not row:
        raise HTTPException(status_code=401, detail="Not authorised")
    access, _ = create_admin_tokens(username)
    response.headers["Cache-Control"] = "no-store"
    return {"ok": True, "access_token": access, "expires_in": ADMIN_ACCESS_TTL_MINUTES * 60}


@api_router.post("/admin/auth/change-password")
async def admin_change_password(input: AdminPasswordChangeIn, request: Request, response: Response, admin: dict = Depends(require_admin)):
    username = admin["username"]
    async with SessionLocal() as session:
        row = (
            await session.execute(
                text("SELECT password_hash FROM public.admin_accounts WHERE username = :u"), {"u": username}
            )
        ).mappings().first()
        if not row or not verify_password(input.current_password, row["password_hash"]):
            raise HTTPException(status_code=400, detail="Your current password is incorrect")
        await session.execute(
            text("UPDATE public.admin_accounts SET password_hash = :h, updated_at = now() WHERE username = :u"),
            {"h": hash_password(input.new_password), "u": username},
        )
        await session.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"ok": True}


def _admin_list_filters(table: str, q: str, status: str, date_from: str, date_to: str):
    where, binds = [], {}
    if q.strip():
        like = f"%{q.strip()[:60]}%"
        if table == "appointments":
            where.append("(name ILIKE :q OR phone ILIKE :q OR email ILIKE :q OR concern ILIKE :q)")
        else:
            where.append("(name ILIKE :q OR phone ILIKE :q OR email ILIKE :q OR subject ILIKE :q OR message ILIKE :q)")
        binds["q"] = like
    if status.strip():
        where.append("t.status = :status")
        binds["status"] = status.strip()[:20]
    if DATE_RE.match(date_from or ""):
        where.append("(t.submitted_at::date >= :date_from::date)")
        binds["date_from"] = date_from
    if DATE_RE.match(date_to or ""):
        where.append("(t.submitted_at::date <= :date_to::date)")
        binds["date_to"] = date_to
    where_sql = (" WHERE " + " AND ".join(where)) if where else ""
    return where_sql, binds


async def _admin_list(table: str, page: int, per_page: int, q: str, status: str, date_from: str, date_to: str):
    where_sql, binds = _admin_list_filters(table, q, status, date_from, date_to)
    offset = (page - 1) * per_page
    async with SessionLocal() as session:
        items = (
            await session.execute(
                text(
                    f"SELECT t.*, n.status AS alert_status FROM public.{table} t "
                    f"LEFT JOIN public.email_notifications n ON n.submission_id = t.submission_id"
                    f"{where_sql} ORDER BY t.submitted_at DESC LIMIT :lim OFFSET :off"
                ),
                {**binds, "lim": per_page, "off": offset},
            )
        ).mappings().all()
        total = (
            await session.execute(
                text(f"SELECT count(*) FROM public.{table} t{where_sql}"), binds
            )
        ).scalar()
        await session.commit()
    rows = []
    for r in items:
        d = dict(r)
        d["submitted_at"] = d["submitted_at"].isoformat() if d.get("submitted_at") else None
        d["created_at"] = d["created_at"].isoformat() if d.get("created_at") is not None else None
        rows.append(d)
    return {"ok": True, "page": page, "per_page": per_page, "total": total or 0, "items": rows}


@api_router.get("/admin/appointments")
async def admin_appointments(
    response: Response,
    admin: dict = Depends(require_admin),
    page: int = Query(1, ge=1),
    per_page: int = Query(25, ge=1, le=100),
    q: str = Query("", max_length=80),
    status: str = Query("", max_length=20),
    date_from: str = Query("", max_length=10),
    date_to: str = Query("", max_length=10),
):
    response.headers["Cache-Control"] = "no-store"
    try:
        return await _admin_list("appointments", page, per_page, q, status, date_from, date_to)
    except HTTPException:
        raise
    except Exception:
        logger.error("Admin appointments query failed")
        raise HTTPException(status_code=502, detail="Could not load records right now.")


@api_router.get("/admin/enquiries")
async def admin_enquiries(
    response: Response,
    admin: dict = Depends(require_admin),
    page: int = Query(1, ge=1),
    per_page: int = Query(25, ge=1, le=100),
    q: str = Query("", max_length=80),
    status: str = Query("", max_length=20),
    date_from: str = Query("", max_length=10),
    date_to: str = Query("", max_length=10),
):
    response.headers["Cache-Control"] = "no-store"
    try:
        return await _admin_list("enquiries", page, per_page, q, status, date_from, date_to)
    except HTTPException:
        raise
    except Exception:
        logger.error("Admin enquiries query failed")
        raise HTTPException(status_code=502, detail="Could not load records right now.")


@api_router.get("/admin/overview")
async def admin_overview(response: Response, admin: dict = Depends(require_admin)):
    response.headers["Cache-Control"] = "no-store"
    try:
        async with SessionLocal() as session:
            a = (
                await session.execute(
                    text(
                        "SELECT count(*) AS total, "
                        "count(*) FILTER (WHERE status = 'Pending') AS pending, "
                        "count(*) FILTER (WHERE status = 'Confirmed') AS confirmed, "
                        "count(*) FILTER (WHERE status = 'Completed') AS completed, "
                        "count(*) FILTER (WHERE status = 'Cancelled') AS cancelled, "
                        "count(*) FILTER (WHERE status = 'Pending' AND submitted_at >= now() - interval '7 days') AS new_7d "
                        "FROM public.appointments"
                    )
                )
            ).mappings().first()
            e = (
                await session.execute(
                    text(
                        "SELECT count(*) AS total, "
                        "count(*) FILTER (WHERE status = 'New') AS new, "
                        "count(*) FILTER (WHERE status = 'Contacted') AS contacted, "
                        "count(*) FILTER (WHERE status = 'Resolved') AS resolved "
                        "FROM public.enquiries"
                    )
                )
            ).mappings().first()
            await session.commit()
    except HTTPException:
        raise
    except Exception:
        logger.error("Admin overview query failed")
        raise HTTPException(status_code=502, detail="Could not load dashboard counts right now.")
    return {"ok": True, "appointments": dict(a), "enquiries": dict(e)}


def _parse_row_id(row_id: str) -> str:
    try:
        return str(uuid.UUID(row_id))
    except (ValueError, AttributeError, TypeError):
        raise HTTPException(status_code=404, detail="Record not found")


async def _admin_set_status(table: str, allowed: tuple, row_id: str, status: str):
    if status not in allowed:
        raise HTTPException(status_code=422, detail="Invalid status")
    rid = _parse_row_id(row_id)
    async with SessionLocal() as session:
        row = (
            await session.execute(
                text(f"UPDATE public.{table} SET status = :s WHERE id = :i RETURNING *"), {"s": status, "i": rid}
            )
        ).mappings().first()
        await session.commit()
    if not row:
        raise HTTPException(status_code=404, detail="Record not found")
    d = dict(row)
    d["submitted_at"] = d["submitted_at"].isoformat() if d.get("submitted_at") else None
    d["created_at"] = d["created_at"].isoformat() if d.get("created_at") is not None else None
    return {"ok": True, "record": d}


@api_router.patch("/admin/appointments/{row_id}")
async def admin_update_appointment(row_id: str, input: AdminStatusIn, response: Response, admin: dict = Depends(require_admin)):
    response.headers["Cache-Control"] = "no-store"
    return await _admin_set_status("appointments", ADMIN_APPT_STATUSES, row_id, input.status)


@api_router.patch("/admin/enquiries/{row_id}")
async def admin_update_enquiry(row_id: str, input: AdminStatusIn, response: Response, admin: dict = Depends(require_admin)):
    response.headers["Cache-Control"] = "no-store"
    return await _admin_set_status("enquiries", ADMIN_ENQ_STATUSES, row_id, input.status)


async def _admin_delete_row(table: str, row_id: str):
    """Explicit-admin-action delete: narrowly filtered by id, plus the matching
    notification-tracking row so no orphan is left behind."""
    rid = _parse_row_id(row_id)
    async with SessionLocal() as session:
        deleted = (
            await session.execute(
                text(f"DELETE FROM public.{table} WHERE id = :i RETURNING submission_id"), {"i": rid}
            )
        ).mappings().first()
        if deleted and deleted["submission_id"]:
            await session.execute(
                text("DELETE FROM public.email_notifications WHERE submission_id = :s"), {"s": deleted["submission_id"]}
            )
        await session.commit()
    if not deleted:
        raise HTTPException(status_code=404, detail="Record not found")
    return {"ok": True}


@api_router.delete("/admin/appointments/{row_id}")
async def admin_delete_appointment(row_id: str, response: Response, admin: dict = Depends(require_admin)):
    response.headers["Cache-Control"] = "no-store"
    return await _admin_delete_row("appointments", row_id)


@api_router.delete("/admin/enquiries/{row_id}")
async def admin_delete_enquiry(row_id: str, response: Response, admin: dict = Depends(require_admin)):
    response.headers["Cache-Control"] = "no-store"
    return await _admin_delete_row("enquiries", row_id)


@api_router.get("/admin/reports")
async def admin_reports(
    response: Response,
    admin: dict = Depends(require_admin),
    period: str = Query("month", pattern="^(day|week|month|all)$"),
    date_from: str = Query("", max_length=10),
    date_to: str = Query("", max_length=10),
):
    response.headers["Cache-Control"] = "no-store"
    # window: explicit date range wins, otherwise the named period
    if DATE_RE.match(date_from or "") and DATE_RE.match(date_to or ""):
        window_sql = "submitted_at::date >= :start::date AND submitted_at::date <= :end::date"
        binds = {"start": date_from, "end": date_to}
        window_label = f"{date_from} to {date_to}"
    else:
        interval = {"day": "1 day", "week": "7 days", "month": "30 days", "all": None}[period]
        if interval is None:
            window_sql = "TRUE"
            binds = {}
        else:
            window_sql = f"submitted_at >= now() - interval '{interval}'"
            binds = {}
        window_label = period
    try:
        async with SessionLocal() as session:
            appt = (
                await session.execute(
                    text(
                        "SELECT count(*) AS total, "
                        "count(*) FILTER (WHERE status = 'Pending') AS pending, "
                        "count(*) FILTER (WHERE status = 'Confirmed') AS confirmed, "
                        "count(*) FILTER (WHERE status = 'Completed') AS completed, "
                        "count(*) FILTER (WHERE status = 'Cancelled') AS cancelled, "
                        "count(*) FILTER (WHERE preferred_session LIKE 'Morning%') AS morning, "
                        "count(*) FILTER (WHERE preferred_session LIKE 'Evening%') AS evening "
                        f"FROM public.appointments WHERE {window_sql}"
                    ),
                    binds,
                )
            ).mappings().first()
            enq = (
                await session.execute(
                    text(
                        "SELECT count(*) AS total, "
                        "count(*) FILTER (WHERE status = 'New') AS new, "
                        "count(*) FILTER (WHERE status = 'Contacted') AS contacted, "
                        "count(*) FILTER (WHERE status = 'Resolved') AS resolved "
                        f"FROM public.enquiries WHERE {window_sql}"
                    ),
                    binds,
                )
            ).mappings().first()
            series = (
                await session.execute(
                    text(
                        "SELECT to_char(date_trunc('day', submitted_at AT TIME ZONE 'Asia/Kolkata'), 'YYYY-MM-DD') AS bucket, "
                        "count(*) FILTER (WHERE x.kind = 'appointment') AS appointments, "
                        "count(*) FILTER (WHERE x.kind = 'enquiry') AS enquiries "
                        "FROM (SELECT submitted_at, 'appointment' AS kind FROM public.appointments "
                        f"UNION ALL SELECT submitted_at, 'enquiry' FROM public.enquiries) x WHERE {window_sql} "
                        "GROUP BY 1 ORDER BY 1"
                    ),
                    binds,
                )
            ).mappings().all()
            concerns = (
                await session.execute(
                    text(
                        "SELECT concern, count(*) AS count FROM public.appointments "
                        f"WHERE {window_sql} GROUP BY concern ORDER BY count DESC, concern LIMIT 8"
                    ),
                    binds,
                )
            ).mappings().all()
            await session.commit()
    except HTTPException:
        raise
    except Exception:
        logger.error("Admin reports query failed")
        raise HTTPException(status_code=502, detail="Could not load reports right now.")
    return {
        "ok": True,
        "window": window_label,
        "appointments": dict(appt),
        "enquiries": dict(enq),
        "series": [dict(r) for r in series],
        "top_concerns": [dict(r) for r in concerns],
    }


async def retry_pending_notifications() -> None:
    """Re-drive alerts that were never sent (server restart / earlier failure)."""
    if not DATABASE_URL or SessionLocal is None:
        return
    try:
        async with SessionLocal() as session:
            rows = (
                await session.execute(
                    text("SELECT submission_id FROM public.email_notifications WHERE status IN ('pending', 'retrying') ORDER BY received_at LIMIT 50")
                )
            ).mappings().all()
    except Exception as exc:
        logger.warning("Notification sweep skipped: %s", type(exc).__name__)
        return
    for r in rows:
        asyncio.create_task(_deliver_notification(r["submission_id"]))


@api_router.post("/appointments")
async def create_appointment(input: AppointmentIn, request: Request):
    if not await FORM_LIMITER.allow(_client_ip(request)):
        raise HTTPException(status_code=429, detail="Too many requests. Please try again in a few minutes.")
    mobile = re.sub(r"[\s\-]", "", input.phone.strip())
    if not PHONE_RE.match(mobile):
        raise HTTPException(status_code=422, detail="Please enter a valid Indian mobile number")
    if not DATE_RE.match(input.preferred_date):
        raise HTTPException(status_code=422, detail="Please choose a valid appointment date")
    today_ist = datetime.now(timezone(timedelta(hours=5, minutes=30))).date().isoformat()
    if input.preferred_date < today_ist:
        raise HTTPException(status_code=422, detail="Please choose today or a future date")
    if input.preferred_session not in ALLOWED_SESSIONS:
        raise HTTPException(status_code=422, detail="Invalid consultation session")
    if not input.consent:
        raise HTTPException(status_code=422, detail="Consent is required to request an appointment")
    submission_id = _clean_submission_id(input.submission_id)
    params = {
        "submission_id": submission_id,
        "name": input.name.strip(),
        "phone": mobile,
        "email": str(input.email).lower(),
        "concern": input.concern.strip(),
        "preferred_date": input.preferred_date,
        "preferred_session": input.preferred_session,
        "message": (input.message or "").strip() or None,
        "consent": True,
        "status": "Pending",  # always set server-side; visitors never confirm the booking
    }
    row, inserted = await _supabase_insert_once("appointments", params, form_type="appointment")
    if inserted:
        _trigger_notification(submission_id)
    return {"ok": True, "id": str(row["id"]), "duplicated": not inserted}


@api_router.post("/enquiries")
async def create_enquiry(input: ContactEnquiryIn, request: Request):
    if not await FORM_LIMITER.allow(_client_ip(request)):
        raise HTTPException(status_code=429, detail="Too many requests. Please try again in a few minutes.")
    phone = None
    if (input.phone or "").strip():
        phone = re.sub(r"[\s\-]", "", input.phone.strip())
        if not PHONE_RE.match(phone):
            raise HTTPException(status_code=422, detail="Please enter a valid Indian mobile number")
    if not phone and not input.email:
        raise HTTPException(status_code=422, detail="Please share a phone number or email so we can reply")
    submission_id = _clean_submission_id(input.submission_id)
    params = {
        "submission_id": submission_id,
        "name": input.name.strip(),
        "phone": phone,
        "email": str(input.email).lower() if input.email else None,
        "subject": (input.subject or "").strip() or None,
        "message": (input.message or "").strip() or None,
        "status": "New",  # database default; always set server-side
    }
    row, inserted = await _supabase_insert_once("enquiries", params, form_type="enquiry")
    if inserted:
        _trigger_notification(submission_id)
    return {"ok": True, "id": str(row["id"]), "duplicated": not inserted}


# ---------------------------------------------------------------------------
# Seeds
# ---------------------------------------------------------------------------
SEED_SERVICES = [
    {"name": "Acne & Pimple Treatment", "description": "Medical evaluation and treatment for acne, pimples and oil-prone skin, tailored to your skin type to clear breakouts and prevent scarring.", "image": "https://images.unsplash.com/photo-1570172619644-dfd03ed5d881?crop=entropy&cs=srgb&fm=jpg&q=85&w=1200&auto=format&fit=crop", "order": 1},
    {"name": "Hair Fall & Hair Loss Treatment", "description": "Diagnosis and medically proven treatment for hair fall, thinning and hair-loss conditions, helping you regain stronger, healthier hair.", "image": "https://images.unsplash.com/photo-1522337360788-8b13dee7a37e?crop=entropy&cs=srgb&fm=jpg&q=85&w=1200&auto=format&fit=crop", "order": 2},
    {"name": "Pigmentation & Dark Spots", "description": "Treatment for melasma, tanning, dark spots and uneven skin tone to restore clear, even-toned and radiant skin.", "image": "https://images.unsplash.com/photo-1643684391140-c5056cfd3436?crop=entropy&cs=srgb&fm=jpg&q=85&w=1200&auto=format&fit=crop", "order": 3},
    {"name": "Chemical Peels", "description": "Medical-grade peels that gently exfoliate and renew dull, rough or blemish-prone skin for a fresh, healthy glow.", "image": "https://images.unsplash.com/photo-1616394584738-fc6e612e71b9?crop=entropy&cs=srgb&fm=jpg&q=85&w=1200&auto=format&fit=crop", "order": 4},
    {"name": "Anti-Ageing & Skin Rejuvenation", "description": "Advanced rejuvenation treatments including botox and skin-renewal procedures to soften fine lines and restore youthful skin.", "image": "https://images.unsplash.com/photo-1670201203208-055d6d79db4a?crop=entropy&cs=srgb&fm=jpg&q=85&w=1200&auto=format&fit=crop", "order": 6},
    {"name": "PRP & GFC Hair Therapy", "description": "Regenerative growth-factor therapies that stimulate natural hair growth and improve hair density in thinning areas.", "image": "https://images.unsplash.com/photo-1564141696939-9eb6e957ccfc?crop=entropy&cs=srgb&fm=jpg&q=85&w=1200&auto=format&fit=crop", "order": 7},
    {"name": "Skin Allergy & Eczema Care", "description": "Diagnosis and long-term management of eczema, allergies, rashes and other chronic skin conditions for lasting relief.", "image": "https://images.unsplash.com/photo-1693004927824-f2623bbedc8b?crop=entropy&cs=srgb&fm=jpg&q=85&w=1200&auto=format&fit=crop", "order": 8},
]


async def seed_admin_account():
    """Seed the rebuilt admin account (username + bcrypt) ONCE — only when the
    table is empty. Never reconciled afterwards, so a password changed in-app
    (or via set_admin_password.py) is never reverted by a restart."""
    if not DATABASE_URL or SessionLocal is None or not ADMIN_USERNAME or not ADMIN_INITIAL_PASSWORD:
        return
    async with SessionLocal() as session:
        count = (await session.execute(text("SELECT count(*) FROM public.admin_accounts"))).scalar()
        if count:
            return
        await session.execute(
            text(
                "INSERT INTO public.admin_accounts (username, password_hash, label) "
                "VALUES (:u, :h, :l) ON CONFLICT (username) DO NOTHING"
            ),
            {"u": ADMIN_USERNAME, "h": hash_password(ADMIN_INITIAL_PASSWORD), "l": "Clinic administrator"},
        )
        await session.commit()
    logger.info("Admin dashboard account seeded")


async def seed_services():
    count = await db.services.count_documents({})
    if count == 0:
        for s in SEED_SERVICES:
            await db.services.insert_one({"id": str(uuid.uuid4()), "active": True, **s})
        logger.info("Services seeded")


async def cleanup_removed_services():
    result = await db.services.delete_many({"name": {"$regex": "laser", "$options": "i"}})
    if result.deleted_count:
        logger.info(f"Removed {result.deleted_count} laser service record(s) per clinic request")


@app.on_event("startup")
async def startup():
    app.state.index_task = asyncio.create_task(ensure_indexes())
    await seed_services()
    await cleanup_removed_services()
    await seed_admin_account()
    app.state.notify_sweep_task = asyncio.create_task(retry_pending_notifications())


@app.on_event("shutdown")
async def shutdown_db_client():
    app.state.index_task.cancel()
    with suppress(asyncio.CancelledError):
        await app.state.index_task
    await dispose_engine()
    client.close()


app.include_router(api_router)

# CORS: the frontend may be hosted anywhere (Netlify, preview, custom domain).
# The app authenticates with Bearer tokens (no cookies) for all public flows.
# CORS_ORIGINS can pin exact origins; the regex additionally allows common
# static-host subdomains (Netlify previews, Emergent previews, etc.).

# ---------------------------------------------------------------------------
# CORS CONFIGURATION
# ---------------------------------------------------------------------------

origins = [
    "https://vasudhaskinandhairclinic.com",
    "https://www.vasudhaskinandhairclinic.com",
    "http://localhost:3000",
    "http://localhost:5173",
]

# Allow additional origins configured in Render environment variables.
extra_origins = [
    origin.strip().rstrip("/")
    for origin in os.environ.get("CORS_ORIGINS", "").split(",")
    if origin.strip()
]

origins = list(dict.fromkeys(origins + extra_origins))

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=[
        "GET",
        "POST",
        "PUT",
        "PATCH",
        "DELETE",
        "OPTIONS",
    ],
    allow_headers=[
        "Accept",
        "Authorization",
        "Content-Type",
        "X-Requested-With",
    ],
)

