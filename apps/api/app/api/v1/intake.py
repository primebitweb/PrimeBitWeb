"""Website contact form (Phase 11.4): a message sent from the company website becomes a new lead.

Public endpoints (no sign-in), reachable from the internet through Tailscale Funnel:
  GET  /intake/ping     -> {"ok": true, "enabled": ...}   (to check the public address works)
  POST /intake/website  -> {"ok": true}                    (form fields, url-encoded or JSON)

Protection, since anyone can post: the form is off until INTAKE_KEY is set and every post must carry it;
browsers may post only from INTAKE_ORIGINS; a hidden field that people never fill catches bots; and
posts are limited per address and per hour (counted from the audit log, so no extra storage). Nothing
here contacts the visitor: the lead waits for a person.

GET /online/status (settings.manage) tells the Settings screen how outside access is set up.
"""

import hmac
import json
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.audit import client_ip
from app.core.deps import AuthContext, get_db, require_permission
from app.core.email import now_utc, public_url
from app.core.notify import notify, users_with_permission
from app.core.phone import InvalidPhone, normalize_phone
from app.models import AuditLog
from app.models.leads import OPEN_STAGES, Lead, LeadActivity

router = APIRouter(prefix="/intake", tags=["website form"])
status_router = APIRouter(prefix="/online", tags=["online access"])

MAX_BODY = 16_384
LIMITS = {"name": 120, "email": 254, "phone": 30, "company": 200, "service": 200, "message": 4000, "page": 300}
HONEYPOT = "url"        # hidden in the form; people leave it empty, bots fill it
RECENT = timedelta(days=30)  # a second message within this time is added to the same open lead
EMAIL = TypeAdapter(EmailStr)


def _answer(status: int, body: dict[str, Any], origin: str | None) -> JSONResponse:
    headers = {"Access-Control-Allow-Origin": origin, "Vary": "Origin"} if origin else {"Vary": "Origin"}
    return JSONResponse(status_code=status, content=body, headers=headers)


def _error(status: int, code: str, message: str, origin: str | None, field: str | None = None) -> JSONResponse:
    detail: dict[str, Any] = {"code": code, "message": message}
    if field:
        detail["field"] = field
    return _answer(status, {"detail": detail}, origin)


async def _fields(request: Request) -> dict[str, str] | None:
    raw = await request.body()
    if len(raw) > MAX_BODY:
        raise ValueError("too_large")
    kind = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    try:
        if kind == "application/json":
            data = json.loads(raw or b"{}")
            if not isinstance(data, dict):
                return None
            return {str(k): str(v) for k, v in data.items() if isinstance(v, (str, int, float))}
        if kind in ("application/x-www-form-urlencoded", "text/plain", ""):
            return {k: v[0] for k, v in parse_qs(raw.decode("utf-8"), keep_blank_values=True).items()}
    except (ValueError, UnicodeDecodeError):
        return None
    return None


def _recent_posts(db: Session, ip: str | None) -> tuple[int, int]:
    since = now_utc() - timedelta(hours=1)
    base = select(func.count()).select_from(AuditLog).where(
        AuditLog.action.in_(("intake.received", "intake.spam")), AuditLog.occurred_at >= since)
    total = db.scalar(base) or 0
    mine = db.scalar(base.where(AuditLog.ip_address == ip)) if ip else 0
    return total, mine or 0


@router.get("/ping")
def ping(request: Request) -> dict[str, Any]:
    return {"ok": True, "enabled": request.app.state.settings.intake_enabled}


@router.get("/unsubscribe", include_in_schema=False)
def unsubscribe(t: str = "", db: Session = Depends(get_db)):
    """Phase 13.2: the opt-out link in a message from PrimeBitWeb. Public (through the Funnel), so it says nothing about
    the system; the address joins the do-not-contact list."""
    from fastapi.responses import HTMLResponse

    from app.core.messaging import unsubscribe as do_unsubscribe

    ok = bool(t) and len(t) <= 64 and do_unsubscribe(db, t) is not None
    text = ("تم. مش هتوصلك رسايل تانية مننا. — Done: you won't get any more emails from us." if ok
            else "الرابط ده مش صالح. — This link is not valid.")
    page = (f"<!doctype html><html lang='ar' dir='rtl'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width'>"
            f"<title>PrimeBitWeb</title></head><body style='font-family:system-ui;max-width:32rem;margin:4rem auto;padding:1rem'>"
            f"<h1>PrimeBitWeb</h1><p>{text}</p></body></html>")
    return HTMLResponse(page, status_code=200 if ok else 404)


@router.post("/website")
async def website_form(request: Request, db: Session = Depends(get_db)) -> JSONResponse:
    settings = request.app.state.settings
    origin = (request.headers.get("origin") or "").rstrip("/").lower() or None
    allowed = {o.lower() for o in settings.intake_origins} | ({settings.app_origin} if settings.app_origin else set())
    cors = origin if origin in allowed else None

    if not settings.intake_enabled:
        return _error(404, "intake_disabled", "The website form is not turned on", cors)
    if origin and origin not in allowed:
        return _error(403, "origin_not_allowed", "This website may not send the form", None)
    try:
        data = await _fields(request)
    except ValueError:
        return _error(413, "too_large", "The message is too long", cors)
    if data is None:
        return _error(422, "bad_form", "Send the form fields as a form or as JSON", cors)
    if not hmac.compare_digest(data.get("key", "").encode(), settings.intake_key.encode()):
        return _error(401, "intake_key_invalid", "The form key is wrong", cors)

    ip = client_ip(request)
    total, mine = _recent_posts(db, ip)
    if total >= settings.intake_per_hour or mine >= settings.intake_per_address_per_hour:
        return _error(429, "too_many", "Too many messages. Please try again later.", cors)

    if data.get(HONEYPOT, "").strip():  # a bot: answer like success so it learns nothing, keep no lead
        audit.record(db, "intake.spam", request=request, actor_type="system", actor_label="website form",
                     details={"reason": "hidden_field"})
        db.commit()
        return _answer(200, {"ok": True}, cors)

    f = {k: " ".join(data.get(k, "").split()) if k != "message" else data.get(k, "").strip() for k in LIMITS}
    for k, limit in LIMITS.items():
        if len(f[k]) > limit:
            return _error(422, "too_long", f"{k} is too long (at most {limit} characters)", cors, k)
    if not f["name"]:
        return _error(422, "name_required", "Write your name", cors, "name")
    if not f["email"] and not f["phone"]:
        return _error(422, "contact_required", "Write an email or a phone number", cors, "email")
    email = None
    if f["email"]:
        try:
            email = str(EMAIL.validate_python(f["email"])).lower()
        except ValidationError:
            return _error(422, "email_invalid", "This email address is not valid", cors, "email")
    phone, phone_note = None, None
    if f["phone"]:
        try:
            phone = normalize_phone(f["phone"], None if f["phone"].startswith(("+", "00")) else "EG")
        except InvalidPhone:
            phone_note = f["phone"]  # keep what they wrote; a person can fix it

    lines = [f["message"]] if f["message"] else []
    if phone_note:
        lines.append(f"Phone as written: {phone_note}")
    if f["page"]:
        lines.append(f"Sent from: {f['page']}")
    text = "\n\n".join(lines) or "(no message)"

    match = [Lead.email == email] if email else []
    if phone:
        match.append(Lead.phone == phone)
    lead = db.scalars(select(Lead).where(or_(*match), Lead.stage.in_(OPEN_STAGES), Lead.created_at >= now_utc() - RECENT)
                      .order_by(Lead.created_at.desc()).limit(1)).first() if match else None
    repeat = lead is not None
    if lead is None:
        lead = Lead(name=f["company"] or f["name"], contact_name=f["name"] if f["company"] else None, email=email, phone=phone,
                    service=f["service"] or None, source="website", stage="new", notes=text)
        db.add(lead)
        db.flush()
    else:
        db.add(LeadActivity(lead_id=lead.id, kind="note", body=f"New message from the website form:\n\n{text}"))

    audit.record(db, "intake.received", request=request, actor_type="system", actor_label="website form",
                 entity_type="lead", entity_id=lead.id, details={"repeat": repeat, "origin": origin})
    notify(db, users_with_permission(db, "leads.read"), "lead.received",
           title=f"New website message: {f['name']}",
           params={"name": f["name"], "company": f["company"] or None, "service": f["service"] or None,
                   "message": f["message"][:300] or None, "repeat": repeat},
           link=f"/leads/{lead.id}", entity=("lead", lead.id), need="leads.read")
    db.commit()
    return _answer(200, {"ok": True}, cors)


@status_router.get("/status")
def online_status(request: Request, db: Session = Depends(get_db),
                  _: AuthContext = Depends(require_permission("settings.manage"))) -> dict[str, Any]:
    s = request.app.state.settings
    since = now_utc() - RECENT
    received = db.scalar(select(func.count()).select_from(AuditLog)
                         .where(AuditLog.action == "intake.received", AuditLog.occurred_at >= since)) or 0
    last = db.scalar(select(func.max(AuditLog.occurred_at)).where(AuditLog.action == "intake.received"))
    return {
        "app_url": s.app_url,
        "https": s.app_url.lower().startswith("https://"),
        "reachable_outside": public_url(s.app_url) is not None,
        "secure_cookies": s.cookie_secure,
        "intake_enabled": s.intake_enabled,
        "intake_key_too_short": bool(s.intake_key) and not s.intake_enabled,
        "intake_url": s.intake_url,
        "intake_origins": s.intake_origins,
        "intake_key": s.intake_key if s.intake_enabled else None,
        "per_address_per_hour": s.intake_per_address_per_hour,
        "per_hour": s.intake_per_hour,
        "received_30_days": received,
        "last_received_at": last.isoformat() if last else None,
    }
