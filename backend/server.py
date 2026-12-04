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
    "users": [IndexModel([("email", ASCENDING)], name="email", unique=True)],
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
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")
OWNER_EMAIL = os.environ.get("OWNER_EMAIL", ADMIN_EMAIL)

# ---------------------------------------------------------------------------
# Transactional email: direct Resend (RESEND_API_KEY) with the Emergent
# managed proxy as fallback. All keys stay server-side.
# ---------------------------------------------------------------------------
EMAIL_BASE_URL = "https://integrations.emergentagent.com"
EMAIL_KEY = os.environ["EMERGENT_EMAIL_KEY"]
EMAIL_FROM_NAME = os.environ["EMAIL_FROM_NAME"]
EMAIL_REPLY_TO = os.environ.get("EMAIL_REPLY_TO")

RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "")
RESEND_FROM_EMAIL = os.environ.get("RESEND_FROM_EMAIL", "")
# Clinic destination for form alerts (explicitly requested by the clinic owner)
CLINIC_NOTIFICATION_EMAIL = os.environ.get("CLINIC_NOTIFICATION_EMAIL", "vasudhaskinclinic@gmail.com")

# Protected admin: Supabase Auth + ID allowlist (server-side only)
def _supabase_project_url(raw: str) -> str:
    """Accept the project URL, or derive it from a pasted connection string."""
    url = (raw or "").strip().rstrip("/")
    if url.startswith("https://") and ".supabase.co" in url:
        return url
    if url.startswith(("postgresql://", "postgres://")):
        try:
            userinfo = url.split("//", 1)[1].rsplit("@", 1)[0]
            ref = userinfo.split(":", 1)[0].split(".", 1)[-1]
            if ref and ref != userinfo:
                return f"https://{ref}.supabase.co"
        except Exception:
            pass
    return url


SUPABASE_URL = _supabase_project_url(os.environ.get("SUPABASE_URL", ""))
SUPABASE_SERVICE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
ADMIN_AUTH_EMAIL = os.environ.get("ADMIN_AUTH_EMAIL", "")
ADMIN_LOGIN_ALIAS = "vasudhaskinandhairclinic"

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


def create_access_token(user_id: str, email: str) -> str:
    payload = {"sub": user_id, "email": email, "exp": datetime.now(timezone.utc) + timedelta(minutes=60), "type": "access"}
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def create_refresh_token(user_id: str) -> str:
    payload = {"sub": user_id, "exp": datetime.now(timezone.utc) + timedelta(days=7), "type": "refresh"}
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def _set_auth_cookies(response, access_token: str, refresh_token: str):
    response.set_cookie(key="access_token", value=access_token, httponly=True, secure=True, samesite="none", max_age=3600, path="/")
    response.set_cookie(key="refresh_token", value=refresh_token, httponly=True, secure=True, samesite="none", max_age=604800, path="/")


async def get_current_admin(request: Request) -> dict:
    token = request.cookies.get("access_token")
    if not token:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:]
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        if payload.get("type") != "access":
            raise HTTPException(status_code=401, detail="Invalid token type")
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")
    user = await db.users.find_one({"id": payload["sub"]}, {"_id": 0})
    if not user or user.get("role") != "admin":
        raise HTTPException(status_code=401, detail="Not authorised")
    user.pop("password_hash", None)
    return user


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


class EnquiryStatusIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    status: str = Field(pattern="^(new|reviewed)$")


class ServiceIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(min_length=10, max_length=1200)
    image: str = Field(default="", max_length=1000)
    order: int = Field(default=99)
    active: bool = True


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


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
# Protected admin: Supabase Auth + ID allowlist (enforced at API and DB level)
# ---------------------------------------------------------------------------


class AdminLoginIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    identifier: str = Field(min_length=3, max_length=120)
    password: str = Field(min_length=6, max_length=128)


async def _verify_admin_token(token: str) -> dict:
    """Verify a Supabase Auth access token and enforce the ID allowlist."""
    if not SUPABASE_URL or not SUPABASE_SERVICE_KEY:
        raise HTTPException(status_code=503, detail="Admin portal is not configured")
    user = None
    last_error = None
    for attempt in range(3):
        try:
            headers = {"apikey": SUPABASE_SERVICE_KEY}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            async with httpx.AsyncClient(timeout=20) as http_client:
                resp = await http_client.get(f"{SUPABASE_URL}/auth/v1/user", headers=headers)
            if resp.status_code in (401, 403):
                raise HTTPException(status_code=401, detail="Session expired. Please sign in again.")
            if resp.status_code == 200:
                user = resp.json()
                break
            logger.warning("Admin token verification unexpected status: %s", resp.status_code)
            last_error = f"status_{resp.status_code}"
        except HTTPException:
            raise
        except Exception as exc:
            # transient pod DNS/network blips — retry briefly before failing
            last_error = type(exc).__name__
            logger.warning("Admin token verification attempt %s failed: %s", attempt + 1, last_error)
        await asyncio.sleep(1.5)
    if user is None:
        if last_error and last_error.startswith("status_"):
            raise HTTPException(status_code=401, detail="Session expired. Please sign in again.")
        raise HTTPException(status_code=502, detail="Could not verify your session. Please sign in again.")
    user_id, email = user.get("id"), (user.get("email") or "").lower()
    if not user_id:
        raise HTTPException(status_code=401, detail="Session expired. Please sign in again.")
    try:
        async with SessionLocal() as session:
            allowed = (
                await session.execute(
                    text("SELECT 1 FROM public.admin_users WHERE auth_user_id = :uid"),
                    {"uid": user_id},
                )
            ).first()
            await session.commit()
    except Exception as exc:
        logger.error("Admin allowlist lookup failed: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Could not verify your access. Please try again.")
    if not allowed:
        logger.warning("Admin access denied for non-allowlisted user")
        raise HTTPException(status_code=403, detail="This account is not authorised for the admin dashboard.")
    return {"id": user_id, "email": email}


@api_router.post("/admin/auth/login")
async def admin_login(input: AdminLoginIn, response: Response):
    if not SUPABASE_URL or not SUPABASE_SERVICE_KEY or not ADMIN_AUTH_EMAIL:
        raise HTTPException(status_code=503, detail="Admin portal is not configured. Please contact the clinic administrator.")
    identifier = input.identifier.strip()
    # Server-side alias mapping: the login name maps to the verified clinic Auth account.
    if identifier.lower() == ADMIN_LOGIN_ALIAS:
        identifier = ADMIN_AUTH_EMAIL
    try:
        async with httpx.AsyncClient(timeout=20) as http_client:
            resp = await http_client.post(
                f"{SUPABASE_URL}/auth/v1/token?grant_type=password",
                headers={"apikey": SUPABASE_SERVICE_KEY, "Content-Type": "application/json"},
                json={"email": identifier, "password": input.password},
            )
    except Exception as exc:
        logger.warning("Admin login provider error: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Could not sign you in right now. Please try again.")
    if resp.status_code != 200:
        raise HTTPException(status_code=401, detail="Incorrect sign-in details")
    data = resp.json()
    user = data.get("user") or {}
    user_id, email = user.get("id"), (user.get("email") or "").lower()
    if not user_id:
        raise HTTPException(status_code=401, detail="Incorrect sign-in details")
    try:
        async with SessionLocal() as session:
            allowed = (
                await session.execute(
                    text("SELECT 1 FROM public.admin_users WHERE auth_user_id = :uid"),
                    {"uid": user_id},
                )
            ).first()
            await session.commit()
    except Exception as exc:
        logger.error("Admin allowlist lookup failed: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Could not verify your access. Please try again.")
    if not allowed:
        logger.warning("Admin login denied for non-allowlisted user")
        raise HTTPException(status_code=403, detail="This account is not authorised for the admin dashboard.")
    # never cache session-bearing responses
    response.headers["Cache-Control"] = "no-store"
    return {
        "ok": True,
        "access_token": data.get("access_token"),
        "refresh_token": data.get("refresh_token"),
        "expires_in": data.get("expires_in", 3600),
        "user": {"id": user_id, "email": email},
    }


@api_router.post("/admin/auth/logout")
async def admin_logout(request: Request, response: Response):
    auth_header = request.headers.get("Authorization", "")
    token = auth_header[7:] if auth_header.startswith("Bearer ") else None
    if token and SUPABASE_URL and SUPABASE_SERVICE_KEY:
        with suppress(Exception):
            async with httpx.AsyncClient(timeout=10) as http_client:
                await http_client.post(
                    f"{SUPABASE_URL}/auth/v1/logout",
                    headers={"apikey": SUPABASE_SERVICE_KEY, "Authorization": f"Bearer {token}"},
                )
    response.headers["Cache-Control"] = "no-store"
    return {"ok": True}


@api_router.get("/admin/submissions")
async def admin_submissions(
    response: Response,
    request: Request,
    tab: str = Query("appointments"),
    page: int = Query(1, ge=1),
    per_page: int = Query(25, ge=1, le=100),
    q: str = Query("", max_length=80),
    status: str = Query("", max_length=30),
    date_from: str = Query("", max_length=10),
    date_to: str = Query("", max_length=10),
):
    token = (request.headers.get("Authorization", "") or "")[7:]
    admin = await _verify_admin_token(token)
    response.headers["Cache-Control"] = "no-store"
    table = {"appointments": "appointments", "enquiries": "enquiries"}.get(tab)
    if not table:
        raise HTTPException(status_code=400, detail="Unknown tab")
    where, binds = [], {}
    if q.strip():
        like = f"%{q.strip()[:60]}%"
        where.append("(name ILIKE :q OR phone ILIKE :q OR email ILIKE :q)")
        binds["q"] = like
    if status.strip():
        where.append("status = :status")
        binds["status"] = status.strip()[:30]
    if DATE_RE.match(date_from or ""):
        where.append("submitted_at::date >= :date_from::date")
        binds["date_from"] = date_from
    if DATE_RE.match(date_to or ""):
        where.append("submitted_at::date <= :date_to::date")
        binds["date_to"] = date_to
    where_sql = (" WHERE " + " AND ".join(where)) if where else ""
    offset = (page - 1) * per_page
    try:
        async with SessionLocal() as session:
            items = (
                await session.execute(
                    text(
                        f"SELECT t.*, n.status AS notification_status, n.provider_message_id, n.attempts AS notification_attempts "
                        f"FROM public.{table} t LEFT JOIN public.email_notifications n ON n.submission_id = t.submission_id"
                        f"{where_sql} ORDER BY t.submitted_at DESC LIMIT :lim OFFSET :off"
                    ),
                    {**binds, "lim": per_page, "off": offset},
                )
            ).mappings().all()
            total = (
                await session.execute(
                    text(f"SELECT count(*) FROM public.{table}{where_sql}"), binds
                )
            ).scalar()
            await session.commit()
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Admin submissions query failed: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Could not load records right now.")
    rows = []
    for r in items:
        d = dict(r)
        d["submitted_at"] = d["submitted_at"].isoformat() if d.get("submitted_at") else None
        d["created_at"] = d["created_at"].isoformat() if d.get("created_at") is not None else None
        rows.append(d)
    return {"ok": True, "tab": tab, "page": page, "per_page": per_page, "total": total or 0, "items": rows}


@api_router.get("/admin/stats")
async def admin_stats(response: Response, request: Request, tab: str = Query("appointments")):
    token = (request.headers.get("Authorization", "") or "")[7:]
    admin = await _verify_admin_token(token)
    response.headers["Cache-Control"] = "no-store"
    table = {"appointments": "appointments", "enquiries": "enquiries"}.get(tab)
    if not table:
        raise HTTPException(status_code=400, detail="Unknown tab")
    # rolling counts over the ENTIRE table from submitted_at, independent of filters/pagination
    try:
        async with SessionLocal() as session:
            result = (
                await session.execute(
                    text(
                        f"SELECT "
                        f"count(*) FILTER (WHERE submitted_at >= now() - interval '24 hours') AS h24, "
                        f"count(*) FILTER (WHERE submitted_at >= now() - interval '7 days') AS d7, "
                        f"count(*) FILTER (WHERE submitted_at >= now() - interval '30 days') AS d30, "
                        f"count(*) AS all_time FROM public.{table}"
                    )
                )
            ).mappings().first()
            await session.commit()
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Admin stats query failed: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Could not load counts right now.")
    r = dict(result)
    return {"ok": True, "tab": tab, "h24": r["h24"], "d7": r["d7"], "d30": r["d30"], "all_time": r["all_time"]}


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
# Auth routes
# ---------------------------------------------------------------------------
@api_router.post("/auth/login")
async def login(input: LoginIn, request: Request, response: Response):
    email = input.email.lower().strip()
    identifier = f"{request.client.host}:{email}"
    attempt = await db.login_attempts.find_one({"identifier": identifier})
    if attempt and attempt.get("locked_until"):
        locked_until = datetime.fromisoformat(attempt["locked_until"])
        if datetime.now(timezone.utc) < locked_until:
            raise HTTPException(status_code=429, detail="Too many attempts. Try again in 15 minutes.")
    user = await db.users.find_one({"email": email})
    if not user or not verify_password(input.password, user.get("password_hash", "")):
        await db.login_attempts.update_one(
            {"identifier": identifier},
            {
                "$inc": {"count": 1},
                "$set": {
                    "locked_until": (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat()
                    if (attempt or {}).get("count", 0) + 1 >= 5
                    else None,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                },
            },
            upsert=True,
        )
        raise HTTPException(status_code=401, detail="Invalid email or password")
    await db.login_attempts.delete_one({"identifier": identifier})
    access_token = create_access_token(user["id"], user["email"])
    refresh_token = create_refresh_token(user["id"])
    _set_auth_cookies(response, access_token, refresh_token)
    return {"id": user["id"], "email": user["email"], "name": user.get("name", "Admin"), "role": user.get("role", "admin")}


@api_router.post("/auth/refresh")
async def refresh(request: Request):
    token = request.cookies.get("refresh_token")
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        if payload.get("type") != "refresh":
            raise HTTPException(status_code=401, detail="Invalid token type")
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")
    user = await db.users.find_one({"id": payload["sub"]}, {"_id": 0})
    if not user or user.get("role") != "admin":
        raise HTTPException(status_code=401, detail="Not authorised")
    response = JSONResponse({"id": user["id"], "email": user["email"], "name": user.get("name", "Admin"), "role": "admin"})
    _set_auth_cookies(response, create_access_token(user["id"], user["email"]), token)
    return response


@api_router.post("/auth/logout")
async def logout(request: Request):
    response = JSONResponse({"ok": True})
    response.delete_cookie("access_token", path="/")
    response.delete_cookie("refresh_token", path="/")
    return response


@api_router.get("/auth/me")
async def me(user: dict = Depends(get_current_admin)):
    return user


# ---------------------------------------------------------------------------
# Admin routes
# ---------------------------------------------------------------------------
@api_router.get("/admin/enquiries")
async def list_enquiries(status: Optional[str] = Query(None), limit: int = Query(100, ge=1, le=500), user: dict = Depends(get_current_admin)):
    query = {"status": status} if status else {}
    enquiries = await db.enquiries.find(query, {"_id": 0}).sort("created_at", DESCENDING).limit(limit).to_list(limit)
    return enquiries


@api_router.patch("/admin/enquiries/{enquiry_id}")
async def update_enquiry(enquiry_id: str, input: EnquiryStatusIn, user: dict = Depends(get_current_admin)):
    result = await db.enquiries.update_one({"id": enquiry_id}, {"$set": {"status": input.status}})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Enquiry not found")
    return {"ok": True}


@api_router.get("/admin/services")
async def admin_list_services(user: dict = Depends(get_current_admin)):
    return await db.services.find({}, {"_id": 0}).sort("order", ASCENDING).to_list(200)


@api_router.post("/admin/services")
async def admin_create_service(input: ServiceIn, user: dict = Depends(get_current_admin)):
    doc = {"id": str(uuid.uuid4()), **input.model_dump()}
    await db.services.insert_one(doc)
    return {k: v for k, v in doc.items()}


@api_router.put("/admin/services/{service_id}")
async def admin_update_service(service_id: str, input: ServiceIn, user: dict = Depends(get_current_admin)):
    result = await db.services.update_one({"id": service_id}, {"$set": input.model_dump()})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Service not found")
    return {"ok": True}


@api_router.delete("/admin/services/{service_id}")
async def admin_delete_service(service_id: str, user: dict = Depends(get_current_admin)):
    result = await db.services.delete_one({"id": service_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Service not found")
    return {"ok": True}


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


async def seed_admin():
    admin_email = ADMIN_EMAIL.lower()
    existing = await db.users.find_one({"email": admin_email})
    if existing is None:
        await db.users.insert_one({
            "id": str(uuid.uuid4()),
            "email": admin_email,
            "password_hash": hash_password(ADMIN_PASSWORD),
            "name": "Dr. Vasudha Varada",
            "role": "admin",
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
        logger.info("Admin user seeded")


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
    await seed_admin()
    await seed_services()
    await cleanup_removed_services()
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
origins = [o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]
allow_all = not origins

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins if origins else ["*"],
    allow_origin_regex=r"https://([a-z0-9-]+\.)*(netlify\.app|emergentagent\.com|vercel\.app|pages\.dev)",
    allow_credentials=not allow_all,
    allow_methods=["*"],
    allow_headers=["*"],
)
