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
# Managed email (Emergent Resend proxy)
# ---------------------------------------------------------------------------
EMAIL_BASE_URL = "https://integrations.emergentagent.com"
EMAIL_KEY = os.environ["EMERGENT_EMAIL_KEY"]
EMAIL_FROM_NAME = os.environ["EMAIL_FROM_NAME"]
EMAIL_REPLY_TO = os.environ.get("EMAIL_REPLY_TO")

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


async def send_email(*, to: str, subject: str, html: str, reply_to: str | None = None) -> str | None:
    _assert_safe_email(subject, html)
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
        if code in ("insufficient_credits", "integration_disabled", "daily_limit_reached"):
            logger.warning(f"Email paused: {code} ({e.response.status_code}): {e.response.json().get('message', '')}")
            raise HTTPException(status_code=503, detail="Email is temporarily unavailable")
        logger.error(f"Email send failed: {e.response.status_code} {e.response.text}")
        raise HTTPException(status_code=502, detail="Failed to send email")
    except Exception as e:
        logger.error(f"Email send error: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to send email")


def _ist(dt: datetime) -> str:
    ist = timezone(timedelta(hours=5, minutes=30))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(ist).strftime("%d %B %Y, %I:%M %p IST")


def _alert_subject(form_type: str) -> str:
    if form_type == "appointment":
        return "New appointment request | Vasudha Skin and Hair Clinic"
    return "New website enquiry | Vasudha Skin and Hair Clinic"


def _alert_email_html(form_type: str, reference_id: str, received_at: datetime) -> str:
    label = "appointment request" if form_type == "appointment" else "website enquiry"
    return (
        '<div style="background:#FAF9F6;padding:24px;font-family:Arial,sans-serif">'
        f'<div style="max-width:560px;margin:0 auto;background:#ffffff;border:1px solid #E5E0D8;border-radius:12px">'
        '<div style="padding:20px 24px;border-bottom:1px solid #E5E0D8">'
        f'<p style="margin:0;color:#E8785A;font-size:12px;letter-spacing:2px;text-transform:uppercase">{escape(EMAIL_FROM_NAME)}</p>'
        f'<h1 style="margin:6px 0 0;color:#2B241E;font-size:20px">New {escape(label)} received</h1>'
        '</div>'
        '<table role="presentation" style="border-collapse:collapse;width:100%;padding:8px 24px"><tbody>'
        f'<tr><td style="padding:8px 16px 8px 24px;color:#6B6258;font-size:13px;vertical-align:top">Reference ID</td>'
        f'<td style="padding:8px 24px 8px 0;color:#2B241E;font-size:14px;vertical-align:top">{escape(reference_id)}</td></tr>'
        f'<tr><td style="padding:8px 16px 8px 24px;color:#6B6258;font-size:13px;vertical-align:top">Received</td>'
        f'<td style="padding:8px 24px 8px 0;color:#2B241E;font-size:14px;vertical-align:top">{escape(_ist(received_at))}</td></tr>'
        '</tbody></table>'
        '<div style="padding:16px 24px 24px">'
        '<p style="margin:0;font-size:13px;color:#2B241E">Please sign in to the clinic&#39;s Supabase dashboard to view the full details.</p>'
        '<p style="margin:8px 0 0;font-size:12px;color:#8A8178">You are receiving this alert because a new entry was saved for the clinic. We never ask for your password or card details by email.</p>'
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

# Clinic destination for form alerts (explicitly requested by the clinic owner)
ALERT_EMAIL = os.environ.get("ALERT_EMAIL", "vasudhaskinclinic@gmail.com")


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


async def _supabase_insert_once(table: str, params: dict, unique_key: str = "submission_id") -> tuple:
    """Insert one row keyed on `unique_key`; returns (row, inserted).

    If a row with the same key already exists (double-click or network retry),
    the existing row is returned and nothing new is written.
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


async def _deliver_notification(submission_id: str) -> None:
    """Send the alert for one saved record and track it under a stable key."""
    row = None
    try:
        async with SessionLocal() as session:
            row = (
                await session.execute(
                    text("SELECT reference_id, form_type, received_at, attempts, status FROM public.email_notifications WHERE submission_id = :k"),
                    {"k": submission_id},
                )
            ).mappings().first()
    except Exception as exc:
        logger.warning("Notification lookup failed: %s", type(exc).__name__)
        return
    if not row or row["status"] == "sent":
        return
    try:
        await send_email(
            to=ALERT_EMAIL,
            subject=_alert_subject(row["form_type"]),
            html=_alert_email_html(row["form_type"], str(row["reference_id"] or submission_id), row["received_at"]),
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
            logger.error("Alert exhausted retries for %s", submission_id)
        return
    try:
        async with SessionLocal() as session:
            await session.execute(
                text("UPDATE public.email_notifications SET status = 'sent', attempts = attempts + 1, last_error = NULL, updated_at = now() WHERE submission_id = :k"),
                {"k": submission_id},
            )
            await session.commit()
    except Exception as exc:
        logger.warning("Notification sent-flag update failed: %s", type(exc).__name__)


async def _queue_notification(form_type: str, submission_id: str, reference_id: str) -> None:
    """Record the pending alert (unique per submission) and send it in the background."""
    if not DATABASE_URL or SessionLocal is None:
        logger.warning("Alert skipped: submission store not configured")
        return
    try:
        async with SessionLocal() as session:
            await session.execute(
                text(
                    "INSERT INTO public.email_notifications (submission_id, reference_id, form_type, status, attempts, received_at) "
                    "VALUES (:sid, :rid, :ft, 'pending', 0, now()) ON CONFLICT (submission_id) DO NOTHING"
                ),
                {"sid": submission_id, "rid": reference_id, "ft": form_type},
            )
            await session.commit()
    except Exception as exc:
        logger.warning("Notification record failed: %s", type(exc).__name__)
        return
    asyncio.create_task(_deliver_notification(submission_id))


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


async def _mirror_to_mongo(doc: dict) -> None:
    """Best-effort copy into the existing dashboard store; never blocks the visitor."""
    try:
        await db.enquiries.insert_one(doc)
    except Exception as exc:
        logger.warning("Dashboard mirror skipped: %s", type(exc).__name__)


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
    row, inserted = await _supabase_insert_once("appointments", params)
    if inserted:
        await _mirror_to_mongo({
            "id": str(row["id"]),
            "type": "appointment",
            "name": params["name"],
            "mobile": mobile,
            "email": params["email"],
            "service": params["concern"],
            "preferred_date": params["preferred_date"],
            "preferred_session": params["preferred_session"],
            "message": params["message"],
            "consent": True,
            "source": "Website appointment popup",
            "status": "Pending",
            "emailed": False,
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
        await _queue_notification("appointment", submission_id, str(row["id"]))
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
    row, inserted = await _supabase_insert_once("enquiries", params)
    if inserted:
        await _mirror_to_mongo({
            "id": str(row["id"]),
            "type": "enquiry",
            "name": params["name"],
            "mobile": phone or "",
            "email": params["email"],
            "service": params["subject"] or "General Consultation",
            "message": params["message"],
            "consent": False,
            "source": "Website contact form",
            "status": "new",
            "emailed": False,
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
        await _queue_notification("enquiry", submission_id, str(row["id"]))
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

origins = [o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]
if not origins:
    origins = [os.environ.get("FRONTEND_URL", "http://localhost:3000")]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
