"""Messages to leads and clients, written by AI employees by their job (Phase 13.2).

  outreach, follow_up   Laila (sales-manager)       to a lead
  support_reply         Hassan (support-specialist) to a client or a lead, about what the CEO says they asked
  payment_reminder      Mona (finance-admin)        to an unpaid invoice's customer
  delivery              Karim (project-manager)     to a project's client

A message is drafted by the AI (in the background), then sent only with an approval request (action email.send):
- "approval" mode: the CEO approves it (on the message or on the approvals page), and it is sent right away;
- "auto" mode, turned on by the CEO for one employee: the approval is given by the CEO's standing permission,
  within the employee's daily limit; past the limit the message waits for the CEO like any other.
Never sent: to the do-not-contact list, during the emergency stop, without an email address. Outreach and follow-ups
carry an opt-out line (and a link when the website form is online); the link adds the address to do-not-contact.

Phase 15.1, WhatsApp: the same employees write a short WhatsApp message instead, to the record's mobile number. It is
never sent by the system: it waits as "ready", the CEO opens it in WhatsApp (a wa.me link, on his phone or WhatsApp
Web), sends it himself, and marks it sent. So there is no approval request, and no "auto" mode for WhatsApp.

Phase 15.3, scheduled follow-ups: when the CEO turns them on for Laila, a lead she wrote to who hasn't answered gets a
follow-up by itself after N days (at most M of them), on the channel of the last message, in working hours. It goes
the usual way: an email waits for approval (or goes out within the daily limit in auto mode); a WhatsApp message waits
for the CEO to send it. A reply (read from the inbox, Phase 15.2) moves the lead to "responded", which stops them.
"""

from __future__ import annotations

import logging
import secrets
import threading
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any
from urllib.parse import quote

import phonenumbers
from pydantic import field_validator
from sqlalchemy import exists, func, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.client import AIError, complete
from app.ai.runtime import RUNTIMES, _Lenient, _lines, _text, build_messages, mark_stale, memory_for_prompt
from app.core import audit
from app.core.approvals import ApprovalError, cancel, consume_approval, create_request, get_controls
from app.core.config import Settings
from app.core.email import EmailError, send
from app.core.leadkeys import dnc_matches, domain_of
from app.core.notify import notify, users_with_permission
from app.core.phone import InvalidPhone, normalize_phone
from app.models import (
    Agent,
    AgentTask,
    ApprovalRequest,
    Client,
    EmailMessage,
    Invoice,
    Lead,
    LeadActivity,
    LeadFinding,
    OutboundMessage,
    Project,
    Task,
    User,
)

logger = logging.getLogger("app.messaging")

KINDS: dict[str, dict[str, Any]] = {
    "outreach": {"agent": "sales-manager", "to": ("lead",), "marketing": True, "needs_text": False},
    "follow_up": {"agent": "sales-manager", "to": ("lead",), "marketing": True, "needs_text": False},
    "support_reply": {"agent": "support-specialist", "to": ("client", "lead"), "marketing": False, "needs_text": True},
    "payment_reminder": {"agent": "finance-admin", "to": ("invoice",), "marketing": False, "needs_text": False},
    "delivery": {"agent": "project-manager", "to": ("project",), "marketing": False, "needs_text": False},
}
AGENT_KINDS: dict[str, list[str]] = {}
for _k, _v in KINDS.items():
    AGENT_KINDS.setdefault(_v["agent"], []).append(_k)
OPEN = ("queued", "drafting", "pending_approval", "ready")
CHANNELS = ("email", "whatsapp")
PRE_CONTACT = ("new", "researching", "qualified", "contact_prepared")
FOLLOW_UP_AFTER = timedelta(days=4)
DEFAULT_DAILY_LIMIT = 20
FOLLOW_UP_DEFAULTS = {"on": False, "after_days": 4, "max": 2}
MAX_SCHEDULED_PER_PASS = 10
NO_REPLY_NOTE = "مفيش رد بعد المتابعات: اتصل بيه أو اقفله"
MAX_DAILY_LIMIT = 100
MAX_PER_PASS = 10


class MessageError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


class MessageDraft(_Lenient):
    subject: str
    body: str
    assumptions: list[str] = []
    questions: list[str] = []

    @classmethod
    def prompt_shape(cls) -> str:
        return ('{"subject":"short, specific, no clickbait","body":"the email itself, plain text with line breaks: greeting, '
                'message, one clear next step, signature","assumptions":["what you assumed because DATA did not say"],'
                '"questions":["what the CEO should check before sending"]} Use [] for empty lists.')

    @field_validator("subject", mode="before")
    @classmethod
    def _s(cls, v: Any) -> str:
        v = _text(v, 200)
        if not v:
            raise ValueError("subject is required")
        return v

    @field_validator("body", mode="before")
    @classmethod
    def _b(cls, v: Any) -> str:
        v = (v if isinstance(v, str) else _text(v, 5000)).strip()[:5000]
        if len(v) < 20:
            raise ValueError("body is required")
        return v

    @field_validator("assumptions", "questions", mode="before")
    @classmethod
    def _l(cls, v: Any) -> list[str]:
        return _lines(v, 6, 300)


class WhatsAppDraft(_Lenient):
    body: str
    assumptions: list[str] = []
    questions: list[str] = []

    @classmethod
    def prompt_shape(cls) -> str:
        return ('{"body":"the WhatsApp message itself, plain text with line breaks","assumptions":["what you assumed because DATA '
                'did not say"],"questions":["what the CEO should check before sending"]} Use [] for empty lists.')

    @field_validator("body", mode="before")
    @classmethod
    def _b(cls, v: Any) -> str:
        v = (v if isinstance(v, str) else _text(v, 2000)).strip()[:2000]
        if len(v) < 20:
            raise ValueError("body is required")
        return v

    @field_validator("assumptions", "questions", mode="before")
    @classmethod
    def _l(cls, v: Any) -> list[str]:
        return _lines(v, 6, 300)


def whatsapp_number(raw: str | None) -> str:
    """The E.164 mobile number to write to on WhatsApp, or MessageError."""
    if not raw or not raw.strip():
        raise MessageError(409, "no_phone", "There is no phone number to write to on WhatsApp")
    try:
        e164 = normalize_phone(raw, None if raw.strip().startswith(("+", "00")) else "EG")
    except InvalidPhone:
        raise MessageError(409, "bad_phone", "The phone number is not valid") from None
    if phonenumbers.number_type(phonenumbers.parse(e164)) == phonenumbers.PhoneNumberType.FIXED_LINE:
        raise MessageError(409, "not_mobile", "This is a landline number; WhatsApp needs a mobile number")
    return e164


# ---------- who may send ----------

def setting(agent: Agent | None) -> dict[str, Any]:
    m = (agent.messaging if agent else None) or {}
    return {"mode": m.get("mode") or "off", "daily_limit": int(m.get("daily_limit") or DEFAULT_DAILY_LIMIT),
            "auto_by": m.get("auto_by"), "auto_at": m.get("auto_at"), "follow_ups": follow_ups(agent)}


def follow_ups(agent: Agent | None) -> dict[str, Any]:
    f = ((agent.messaging if agent else None) or {}).get("follow_ups") or {}
    return {**FOLLOW_UP_DEFAULTS, **{k: f[k] for k in ("on", "after_days", "max", "by", "at") if k in f}}


def set_follow_ups(db: Session, agent: Agent, on: bool, after_days: int, max_: int, user: User, request=None) -> dict[str, Any]:
    before = follow_ups(agent)
    agent.messaging = {**(agent.messaging or {"mode": "off"}),
                       "follow_ups": {"on": on, "after_days": after_days, "max": max_, "by": str(user.id), "at": datetime.now(timezone.utc).isoformat()}}
    audit.record(db, "agent.follow_ups_changed", request=request, user=user, entity_type="agent", entity_id=agent.id,
                 details={"key": agent.key, "before": {k: before[k] for k in ("on", "after_days", "max")},
                          "after": {"on": on, "after_days": after_days, "max": max_}})
    return follow_ups(agent)


def set_mode(db: Session, agent: Agent, mode: str, daily_limit: int, user: User, request=None) -> dict[str, Any]:
    """off / approval / auto. Sending needs the email.send permission, so it follows the mode."""
    before = setting(agent)
    perms = [p for p in (agent.permissions or []) if p != "email.send"]
    keep = {"follow_ups": (agent.messaging or {})["follow_ups"]} if (agent.messaging or {}).get("follow_ups") else {}
    if mode == "off":
        agent.messaging = {"mode": "off", **keep} if keep else None
    else:
        agent.messaging = {"mode": mode, "daily_limit": daily_limit, **keep,
                           **({"auto_by": str(user.id), "auto_at": datetime.now(timezone.utc).isoformat()} if mode == "auto" else {})}
        perms.append("email.send")
    agent.permissions = perms
    audit.record(db, "agent.messaging_changed", request=request, user=user, entity_type="agent", entity_id=agent.id,
                 details={"key": agent.key, "before": before["mode"], "mode": mode, "daily_limit": daily_limit,
                          **({"standing_approval": True} if mode == "auto" else {})})
    return setting(agent)


def sent_auto_today(db: Session, settings: Settings, agent: Agent) -> int:
    start = datetime.now(settings.company_tz).replace(hour=0, minute=0, second=0, microsecond=0)
    return db.scalar(select(func.count()).select_from(OutboundMessage).where(
        OutboundMessage.agent_id == agent.id, OutboundMessage.auto.is_(True), OutboundMessage.sent_at >= start)) or 0


# ---------- the recipient and what the writer may know ----------

def _company(settings: Settings) -> dict[str, Any]:
    return {"name": settings.company_name, "website": settings.company_website or None, "email": settings.company_email or None,
            "phone": settings.company_phone or None}


def _sent_before(db: Session, **where: Any) -> list[OutboundMessage]:
    q = select(OutboundMessage).where(OutboundMessage.status == "sent")
    for k, v in where.items():
        q = q.where(getattr(OutboundMessage, k) == v)
    return list(db.scalars(q.order_by(OutboundMessage.sent_at.desc()).limit(3)))


def _history(rows: list[OutboundMessage]) -> list[dict[str, Any]]:
    return [{"date": m.sent_at.date().isoformat() if m.sent_at else None, "kind": m.kind, "subject": m.subject,
             "body": (m.body or "")[:700]} for m in rows]


def _money(v) -> str:
    return f"{v:,.2f}"


def resolve(db: Session, settings: Settings, kind: str, *, lead_id=None, client_id=None, invoice_id=None, project_id=None,
            instructions: str | None = None, exclude=None, channel: str = "email") -> dict[str, Any]:
    """Check the recipient for this kind of message and collect the facts the writer may use. Raises MessageError."""
    if channel not in CHANNELS:
        raise MessageError(422, "unknown_channel", "Choose email or WhatsApp")
    spec = KINDS.get(kind)
    if spec is None:
        raise MessageError(422, "unknown_message_kind", "Unknown kind of message")
    given = {k: v for k, v in (("lead", lead_id), ("client", client_id), ("invoice", invoice_id), ("project", project_id)) if v}
    if len(given) != 1 or next(iter(given)) not in spec["to"]:
        raise MessageError(422, "wrong_recipient", "Choose who this message is for")
    if spec["needs_text"] and not (instructions or "").strip():
        raise MessageError(422, "instructions_required", "Write what the client asked or what the reply should say")
    today = datetime.now(settings.company_tz).date()
    out: dict[str, Any] = {"kind": kind, "company": _company(settings)}
    what, rid = next(iter(given.items()))
    if what == "lead":
        x = db.get(Lead, rid)
        if x is None:
            raise MessageError(404, "lead_not_found", "Lead not found")
        if x.stage in ("won", "lost", "not_relevant"):
            raise MessageError(409, "lead_closed", "This lead is closed")
        email, phone, domain = x.email, x.phone, x.domain
        before = _sent_before(db, lead_id=x.id)
        if kind == "outreach" and any(m.kind in ("outreach", "follow_up") for m in before):
            raise MessageError(409, "already_contacted", "This lead already got a first message; write a follow-up")
        if kind == "follow_up" and not any(m.kind in ("outreach", "follow_up") for m in before):
            raise MessageError(409, "no_first_message", "Send a first message before a follow-up")
        findings = list(db.scalars(select(LeadFinding).where(LeadFinding.lead_id == x.id).order_by(LeadFinding.created_at.desc()).limit(8)))
        out.update(to_email=email, to_name=x.contact_name or x.name, language="ar", record={"lead_id": x.id},
                   data={"lead": {"name": x.name, "contact_name": x.contact_name, "industry": x.industry, "city": x.city, "country": x.country,
                                  "website": x.website, "service_they_may_need": x.service, "stage": x.stage,
                                  "why_they_fit": [r.get("factor") for r in (x.score_reasons or [])][:8],
                                  "website_findings": [f.statement[:300] for f in findings],
                                  "notes": (x.notes or "")[:600] or None},
                         "previous_messages": _history(before)})
        if kind == "outreach":
            from app.ai.tools import services_catalog

            out["data"]["services"] = services_catalog(SimpleNamespace(db=db))["services"][:12]
    elif what == "client":
        x = db.get(Client, rid)
        if x is None:
            raise MessageError(404, "client_not_found", "Client not found")
        email, phone, domain = x.email, x.phone, domain_of(getattr(x, "website", None))
        projects = list(db.scalars(select(Project).where(Project.client_id == x.id).order_by(Project.created_at.desc()).limit(5)))
        out.update(to_email=email, to_name=x.contact_name or x.name, language=x.preferred_language if x.preferred_language in ("ar", "en") else "ar",
                   record={"client_id": x.id},
                   data={"client": {"name": x.name, "contact_name": x.contact_name},
                         "projects": [{"code": p.code, "name": p.name, "status": p.status} for p in projects],
                         "previous_messages": _history(_sent_before(db, client_id=x.id))})
    elif what == "invoice":
        x = db.get(Invoice, rid)
        if x is None:
            raise MessageError(404, "invoice_not_found", "Invoice not found")
        if x.status != "issued":
            raise MessageError(409, "invoice_not_issued", "Only an issued invoice can be followed up")
        if x.amount_paid >= x.total:
            raise MessageError(409, "invoice_paid", "This invoice is paid")
        email, phone, domain = x.customer_email, x.customer_phone, None
        late = (today - x.due_date).days if x.due_date and x.due_date < today else 0
        out.update(to_email=email, to_name=x.customer_contact or x.customer_name, language=x.language if x.language in ("ar", "en") else "ar",
                   record={"invoice_id": x.id},
                   data={"invoice": {"code": x.code, "title": x.title, "customer": x.customer_name, "currency": x.currency,
                                     "total": _money(x.total), "paid": _money(x.amount_paid), "left": _money(x.total - x.amount_paid),
                                     "issue_date": x.issue_date.isoformat(), "due_date": x.due_date.isoformat() if x.due_date else None,
                                     "days_overdue": late or None},
                         "how_to_pay": settings.company_payment_info or None,
                         "previous_messages": _history(_sent_before(db, invoice_id=x.id))})
    else:
        x = db.get(Project, rid)
        if x is None:
            raise MessageError(404, "project_not_found", "Project not found")
        cl = db.get(Client, x.client_id) if x.client_id else None
        if cl is None:
            raise MessageError(409, "no_client", "This project has no client")
        email, phone, domain = cl.email, cl.phone, None
        done = list(db.scalars(select(Task).where(Task.project_id == x.id, Task.status == "done", Task.parent_task_id.is_(None))
                               .order_by(Task.completed_at.desc().nulls_last()).limit(15)))
        out.update(to_email=email, to_name=cl.contact_name or cl.name, language=cl.preferred_language if cl.preferred_language in ("ar", "en") else "ar",
                   record={"project_id": x.id},
                   data={"project": {"code": x.code, "name": x.name, "status": x.status, "description": (x.description or "")[:800],
                                     "due_date": x.due_date.isoformat() if x.due_date else None, "client": cl.name,
                                     "done_tasks": [t.title for t in done]},
                         "previous_messages": _history(_sent_before(db, project_id=x.id))})
    out["to_email"] = (out.get("to_email") or "").strip().lower() or None
    if channel == "whatsapp":
        out["to_phone"] = phone = whatsapp_number(phone)
    elif not out["to_email"]:
        raise MessageError(409, "no_email", "There is no email address to write to")
    email_domain = domain_of(out["to_email"].split("@")[1]) if out["to_email"] and "@" in out["to_email"] else None
    if dnc_matches(db, email=out["to_email"], phone=phone, domain=domain or email_domain):
        raise MessageError(409, "do_not_contact", "This address is on the do-not-contact list")
    rec = out["record"]
    col = getattr(OutboundMessage, next(iter(rec)))
    q = select(OutboundMessage.id).where(col == next(iter(rec.values())), OutboundMessage.kind == kind, OutboundMessage.status.in_(OPEN))
    if exclude is not None:
        q = q.where(OutboundMessage.id != exclude)
    if db.scalar(q.limit(1)):
        raise MessageError(409, "message_in_progress", "A message of this kind is already being written or waiting for approval")
    return out


def writer(db: Session, kind: str, channel: str = "email") -> Agent:
    key = KINDS[kind]["agent"]
    a = db.scalar(select(Agent).where(Agent.key == key))
    if a is None or a.status != "active" or a.key not in RUNTIMES:
        raise MessageError(409, "agent_not_available", "The AI employee for this message is not active")
    if channel == "email" and setting(a)["mode"] == "off":   # WhatsApp is only written; the CEO sends it himself
        raise MessageError(409, "agent_cannot_send", "This AI employee is not allowed to send messages yet (employee page → Messages)")
    return a


def queue(db: Session, settings: Settings, kind: str, user: User, *, instructions: str | None = None, request=None,
          channel: str = "email", scheduled: bool = False, **target: Any) -> OutboundMessage:
    agent = writer(db, kind, channel)
    r = resolve(db, settings, kind, instructions=instructions, channel=channel, **target)
    m = OutboundMessage(kind=kind, status="queued", agent_id=agent.id, channel=channel, to_email=r["to_email"], to_phone=r.get("to_phone"),
                        to_name=(r["to_name"] or "")[:200] or None, language=r["language"], instructions=(instructions or "").strip() or None,
                        requested_by_user_id=user.id, scheduled=scheduled,
                        unsubscribe_token=secrets.token_urlsafe(24) if KINDS[kind]["marketing"] and channel == "email" else None, **r["record"])
    db.add(m)
    db.flush()
    audit.record(db, "message.requested", request=request, user=user, entity_type="message", entity_id=m.id,
                 details={"code": m.code, "kind": kind, "agent": agent.key, "channel": channel, "to": m.to_phone or m.to_email,
                          **({"scheduled": True} if scheduled else {})})
    return m


# ---------- writing (background) ----------

TASK = {
    "outreach": "Write a first email from PrimeBitWeb to this business (DATA.lead). Short (under 150 words), warm and specific: "
                "mention one or two real things from why_they_fit or website_findings, say plainly how PrimeBitWeb can help "
                "(services only from DATA.services, no prices unless they are there), and end with one easy next step "
                "(a reply or a short call). No pressure, no exaggeration, no attachments.",
    "follow_up": "Write a short, polite follow-up (under 90 words) to the earlier email in previous_messages that got no reply: "
                 "remind them in one line, add one useful point, and leave an easy way to say yes or no.",
    "support_reply": "Write the reply to the client about what the CEO says they asked (REQUIREMENT). Restate their request in "
                     "one line, say what happens next and who handles it, ask for anything missing. Never promise dates, "
                     "prices or fixes DATA does not support.",
    "payment_reminder": "Write a polite payment reminder for DATA.invoice: the invoice code, the amount left with its currency, "
                        "the due date (and how late it is, gently), how to pay (how_to_pay, if given) and a thank-you. "
                        "Never threaten; offer to answer questions. If previous_messages has reminders, make this one a "
                        "little firmer but still polite.",
    "delivery": "Write the delivery email for DATA.project: what was delivered (from done_tasks), what the client should check "
                "now, how to send feedback, and what happens after approval (support / care plan, without prices).",
}
COMMON = (" Use only DATA; never invent names, numbers, prices, dates or links. Write as the employee for PrimeBitWeb, "
          "sign with your name and 'PrimeBitWeb' and the company contacts from DATA.company. The CEO reviews it before it is sent.")
WHATSAPP = (" IMPORTANT: this goes on WhatsApp, not by email (where the task says email, read WhatsApp message). No subject, "
            "no email formulas and no signature block: a short, friendly WhatsApp message of 2 to 5 short lines (first messages "
            "and follow-ups under 60 words, others under 100), at most one emoji, ending with your first name from PrimeBitWeb. "
            "Use only DATA; never invent names, numbers, prices, dates or links (the website in DATA.company is the only link "
            "allowed). The CEO reads it and sends it himself from WhatsApp.")


def _claim(db: Session) -> OutboundMessage | None:
    busy = exists().where(AgentTask.agent_id == OutboundMessage.agent_id, AgentTask.status == "running")
    m = db.scalars(select(OutboundMessage).where(OutboundMessage.status == "queued", ~busy).order_by(OutboundMessage.created_at)
                   .limit(1).with_for_update(skip_locked=True)).first()
    if m is None:
        return None
    m.status = "drafting"
    db.commit()
    return m


def _target_kwargs(m: OutboundMessage) -> dict[str, Any]:
    return {k: getattr(m, k) for k in ("lead_id", "client_id", "invoice_id", "project_id") if getattr(m, k)}


def draft(db: Session, settings: Settings, m: OutboundMessage) -> None:
    agent = db.get(Agent, m.agent_id) if m.agent_id else None
    requester = db.get(User, m.requested_by_user_id) if m.requested_by_user_id else None

    def fail(code: str, msg: str) -> None:
        m.status, m.error_code, m.error_message = "draft_failed", code, msg[:500]
        db.commit()

    if agent is None or agent.status != "active":
        return fail("agent_not_available", "The AI employee is not active")
    if settings.ai_provider == "none":
        return fail("ai_not_configured", "No AI provider is configured (AI_PROVIDER in .env)")
    wa = m.channel == "whatsapp"
    try:   # the facts as they are now (and the recipient still allowed)
        r = resolve(db, settings, m.kind, instructions=m.instructions, exclude=m.id, channel=m.channel, **_target_kwargs(m))
    except MessageError as e:
        return fail(e.code, e.message)
    mark_stale(db, agent)
    at = AgentTask(agent_id=agent.id, kind="message", input_text=m.instructions or m.kind, status="running",
                   requested_by_user_id=m.requested_by_user_id, lead_id=m.lead_id, project_id=m.project_id)
    db.add(at)
    try:
        db.commit()
    except IntegrityError:          # the employee is busy: wait for the next pass
        db.rollback()
        m.status = "queued"
        db.commit()
        return
    m.agent_task_id = at.id
    now = datetime.now(timezone.utc)
    data = {"kind": m.kind, "channel": m.channel, "write_in": "Arabic" if m.language == "ar" else "English",
            "to": {"name": m.to_name, **({"whatsapp": m.to_phone} if wa else {"email": m.to_email})}, **r["data"], "company": r["company"]}
    messages = build_messages(agent, "message", m.instructions, data, memory_for_prompt(db, agent, now), m.language, settings, now,
                              task_text=TASK[m.kind] + (WHATSAPP if wa else COMMON))
    try:
        result = complete(db, messages, purpose="agent:message", user=requester, agent=agent, schema=WhatsAppDraft if wa else MessageDraft,
                          max_tokens=min(settings.ai_max_output_tokens, 1200 if wa else 2000), settings=settings)
    except AIError as e:
        at.status, at.finished_at, at.error_code, at.error_message, at.ai_run_id = "failed", datetime.now(timezone.utc), e.code, e.message[:500], e.run_id
        return fail(e.code, e.message)
    d = result.data
    at.report, at.status, at.finished_at = d.model_dump(), "succeeded", datetime.now(timezone.utc)
    at.ai_run_id, at.model_used, at.latency_ms = result.run_id, result.model_used, result.latency_ms
    at.total_tokens = result.usage.total_tokens if result.usage else None
    m.subject = None if wa else d.subject
    m.body, m.notes, m.drafted_at = d.body, {"assumptions": d.assumptions, "questions": d.questions}, now
    audit.record(db, "agent.task_run", user=requester, entity_type="agent_task", entity_id=at.id,
                 details={"code": at.code, "agent": agent.key, "kind": "message", "status": "succeeded", "message": m.code})
    db.flush()
    if wa:   # waits for the CEO to send it himself from WhatsApp
        m.status = "ready"
        notify(db, users_with_permission(db, "approvals.decide"), "message.ready",
               title=f"WhatsApp message ready: {m.code} {agent.name} → {m.to_name or m.to_phone}",
               params={"code": m.code, "agent": agent.name, "agent_ar": agent.name_ar, "name": m.to_name or m.to_phone},
               link=f"/messages/{m.id}", entity=("message", m.id), need="approvals.decide")
        db.commit()
        return
    ask_approval(db, settings, m, agent)


def payload(m: OutboundMessage) -> dict[str, Any]:
    return {"message": m.code, "to": m.to_email, "subject": m.subject, "body": m.body}


def ask_approval(db: Session, settings: Settings, m: OutboundMessage, agent: Agent, *, user: User | None = None) -> None:
    """The draft waits for the CEO, or goes out at once on the employee's standing approval (auto mode, within the limit)."""
    try:
        r = create_request(db, action="email.send", title=f"{agent.name} → {m.to_email}: {m.subject}"[:200], payload=payload(m),
                           requested_by_agent=None if user else agent, requested_by_user=user, related=("message", m.id))
    except ApprovalError as e:
        m.status, m.error_code, m.error_message = "draft_failed", e.code, e.message[:500]
        db.commit()
        return
    m.approval_id, m.status = r.id, "pending_approval"
    s = setting(agent)
    standing = db.get(User, s["auto_by"]) if s["mode"] == "auto" and s["auto_by"] else None
    if (user is None and standing is not None and standing.is_active and not get_controls(db).emergency_stop
            and settings.email_configured and sent_auto_today(db, settings, agent) < s["daily_limit"]):
        r.status, r.decided_by_user_id, r.decided_at = "approved", standing.id, datetime.now(timezone.utc)
        r.decision_note = f"Standing approval: {agent.name} sends automatically (turned on by {standing.full_name})"
        audit.record(db, "approval.approved", actor_type="system", actor_label="automatic sending", entity_type="approval", entity_id=r.id,
                     details={"code": r.code, "action": r.action, "title": r.title, "payload_hash": r.payload_hash, "standing": True,
                              "agent": agent.key, "granted_by": standing.email})
        m.auto = True
        db.commit()
        deliver(db, settings, m, executor=f"automatic sending ({agent.key})", user=None)
        return
    db.commit()


# ---------- sending ----------

def footer(settings: Settings, m: OutboundMessage) -> str:
    if not KINDS[m.kind]["marketing"]:
        return ""
    if m.channel == "whatsapp":
        return ("\n\nلو مش حابب توصلك رسايل تانية مننا، ابعت «إلغاء»." if m.language == "ar"
                else '\n\nIf you\'d rather not hear from us again, reply "stop".')
    base = settings.intake_url[: -len("/website")] if settings.intake_enabled and settings.intake_url else None
    link = f"{base}/unsubscribe?t={m.unsubscribe_token}" if base and m.unsubscribe_token else None
    if m.language == "ar":
        return "\n\n—\nلو مش حابب توصلك رسايل تانية مننا، رد على الإيميل ده بكلمة «إلغاء»" + (f" أو افتح الرابط ده: {link}" if link else "") + "."
    return "\n\n—\nIf you'd rather not hear from us again, reply with \"unsubscribe\"" + (f" or open this link: {link}" if link else "") + "."


def deliver(db: Session, settings: Settings, m: OutboundMessage, *, executor: str, user: User | None) -> None:
    """Send an approved message now (uses the approval once). On a mail error the approval stays unused, so it can be
    sent again. Raises MessageError for a refused approval or a recipient that became do-not-contact."""
    if m.approval_id is None:
        raise MessageError(409, "not_approved", "This message has no approval")
    if dnc_matches(db, email=m.to_email, phone=None, domain=domain_of(m.to_email.split("@")[1])):
        m.status, m.error_code, m.error_message = "cancelled", "do_not_contact", "The address was added to the do-not-contact list"
        r = db.get(ApprovalRequest, m.approval_id)
        if r is not None and r.status in ("pending", "approved") and user is not None:
            cancel(db, r, user=user, note="Recipient is on the do-not-contact list")
        db.commit()
        raise MessageError(409, "do_not_contact", "This address is on the do-not-contact list")
    try:
        consume_approval(db, m.approval_id, action="email.send", payload=payload(m), executor=executor)
    except ApprovalError as e:
        db.rollback()
        raise MessageError(e.status, e.code, e.message) from None
    text_body = m.body + footer(settings, m)
    row = EmailMessage(to_address=m.to_email, subject=m.subject, body_text=text_body, kind="message", status="queued", attempts=1,
                       user_id=user.id if user else None, entity_type="message", entity_id=m.id)
    db.add(row)
    db.flush()
    try:
        ref = send(settings, m.to_email, m.subject, text_body, None, automated=False, reply_to=settings.company_email or None)
    except EmailError as e:
        db.rollback()                                   # the approval stays approved and unused
        m = db.get(OutboundMessage, m.id)
        m.status, m.error_code, m.error_message = "send_failed", e.code, e.message[:500]
        db.add(EmailMessage(to_address=m.to_email, subject=m.subject, body_text=text_body, kind="message", status="failed", attempts=1,
                            error_code=e.code, error_message=e.message[:500], user_id=user.id if user else None, entity_type="message",
                            entity_id=m.id))
        audit.record(db, "message.send_failed", user=user, actor_type=None if user else "system", actor_label=None if user else executor,
                     entity_type="message", entity_id=m.id, details={"code": m.code, "to": m.to_email, "error": e.code})
        db.commit()
        return
    now = datetime.now(timezone.utc)
    row.status, row.sent_at = "sent", now
    m.status, m.sent_at, m.email_message_id, m.error_code, m.error_message = "sent", now, row.id, None, None
    m.email_ref = (ref or "")[:255] or None     # Phase 15.2: replies point to it
    m.decided_by_user_id = user.id if user else m.decided_by_user_id
    agent = db.get(Agent, m.agent_id) if m.agent_id else None
    _on_lead(db, m, agent, user, now)
    audit.record(db, "message.sent", user=user, actor_type=None if user else "system", actor_label=None if user else executor,
                 entity_type="message", entity_id=m.id,
                 details={"code": m.code, "kind": m.kind, "to": m.to_email, "subject": m.subject, "agent": agent.key if agent else None,
                          "automatic": m.auto})
    db.commit()


def _on_lead(db: Session, m: OutboundMessage, agent: Agent | None, user: User | None, now: datetime) -> None:
    """A sent message shows on the lead's history; a first message or follow-up moves it to contacted and sets the next follow-up."""
    lead = db.get(Lead, m.lead_id) if m.lead_id else None
    if lead is None:
        return
    wa = m.channel == "whatsapp"
    what = ((m.body or "").splitlines() or [""])[0][:120] if wa else m.subject
    db.add(LeadActivity(lead_id=lead.id, kind="whatsapp" if wa else "email", body=f"{m.code} ({agent.name if agent else 'AI'}): {what}",
                        occurred_at=now, created_by_user_id=user.id if user else None))
    if m.kind in ("outreach", "follow_up"):
        if lead.stage in PRE_CONTACT:
            lead.stage = "contacted"
        f = follow_ups(agent)
        lead.next_follow_up_at = now + (timedelta(days=f["after_days"]) if f["on"] else FOLLOW_UP_AFTER)
        lead.next_follow_up_note = (("Follow up the WhatsApp message" if wa else "Follow up the email") if m.language == "en"
                                    else ("تابع رسالة الواتساب" if wa else "تابع الإيميل"))
        if f["on"] and _follow_ups_sent(db, lead.id) < f["max"]:
            lead.next_follow_up_note += f" — {agent.name_ar or agent.name if agent else 'ليلى'} هتكتب متابعة لوحدها" if m.language != "en" else " — an automatic follow-up will be written"


def _follow_ups_sent(db: Session, lead_id) -> int:
    return db.scalar(select(func.count()).select_from(OutboundMessage).where(
        OutboundMessage.lead_id == lead_id, OutboundMessage.kind == "follow_up", OutboundMessage.status == "sent")) or 0


def in_work_hours(settings: Settings, now: datetime) -> bool:
    days, first, end = settings.follow_up_window   # FOLLOW_UP_DAYS / FOLLOW_UP_HOURS (Sunday–Thursday, 9–18)
    local = now.astimezone(settings.company_tz)
    return local.weekday() in days and first <= local.hour < end


def schedule_follow_ups(db: Session, settings: Settings, now: datetime | None = None) -> dict[str, Any]:
    """Ask for the follow-ups that are due (Phase 15.3). Returns {"queued": [...], "skipped": {...}, "no_reply": n}."""
    now = now or datetime.now(timezone.utc)
    out: dict[str, Any] = {"queued": [], "skipped": {}, "no_reply": 0}
    agent = db.scalar(select(Agent).where(Agent.key == KINDS["follow_up"]["agent"]))
    f = follow_ups(agent)
    if agent is None or not f["on"] or agent.status != "active" or not in_work_hours(settings, now):
        return out
    user = db.get(User, f["by"]) if f.get("by") else None
    if user is None or not user.is_active:
        return out
    due = db.scalars(select(Lead).where(Lead.stage == "contacted", Lead.next_follow_up_at.is_not(None), Lead.next_follow_up_at <= now)
                     .order_by(Lead.next_follow_up_at).limit(100))
    for lead in due:
        if len(out["queued"]) >= MAX_SCHEDULED_PER_PASS:
            break
        last = db.scalar(select(OutboundMessage).where(OutboundMessage.lead_id == lead.id, OutboundMessage.status == "sent",
                                                       OutboundMessage.kind.in_(("outreach", "follow_up")))
                         .order_by(OutboundMessage.sent_at.desc()).limit(1))
        if last is None:        # contacted by phone or by hand: the CEO follows up himself
            continue
        if db.scalar(select(OutboundMessage.id).where(OutboundMessage.lead_id == lead.id, OutboundMessage.status.in_(OPEN)).limit(1)):
            continue
        if _follow_ups_sent(db, lead.id) >= f["max"]:
            # the last one got no answer either: the CEO decides (a call, or close it); asked once
            made = notify(db, users_with_permission(db, "approvals.decide"), "lead.no_reply",
                          title=f"{lead.name}: no reply after {f['max']} follow-ups", params={"name": lead.name, "n": f["max"]},
                          link=f"/leads/{lead.id}", entity=("lead", lead.id), need="leads.read", dedupe_key=f"noreply:{lead.id}:{last.id}")
            if lead.next_follow_up_note != NO_REPLY_NOTE:   # due today, for the CEO (shown on the lead and in the reports)
                lead.next_follow_up_note, lead.next_follow_up_at = NO_REPLY_NOTE, now
            out["no_reply"] += made > 0
            continue
        try:
            with db.begin_nested():
                m = queue(db, settings, "follow_up", user, channel=last.channel, scheduled=True, lead_id=lead.id)
            out["queued"].append(m.code)
        except MessageError as e:
            out["skipped"][e.code] = out["skipped"].get(e.code, 0) + 1
            if e.code in ("do_not_contact", "lead_closed", "no_email", "no_phone", "not_mobile"):
                lead.next_follow_up_at = None   # nothing to follow up by message; not asked again
    db.commit()
    return out


_schedule_lock = threading.Lock()
_schedule_last: list[datetime] = []
SCHEDULE_EVERY = timedelta(minutes=5)


def maybe_schedule(engine: Engine, settings: Settings) -> None:
    """Called by the worker on every tick; looks for due follow-ups every 5 minutes. Never raises."""
    now = datetime.now(timezone.utc)
    if _schedule_last and now - _schedule_last[-1] < SCHEDULE_EVERY:
        return
    if not _schedule_lock.acquire(blocking=False):
        return
    _schedule_last[:] = [now]
    try:
        with Session(engine) as db:
            r = schedule_follow_ups(db, settings)
        if r["queued"]:
            kick(engine, settings)
    except Exception:  # noqa: BLE001
        logger.exception("Scheduling follow-ups failed")
    finally:
        _schedule_lock.release()


def whatsapp_text(settings: Settings, m: OutboundMessage) -> str:
    return (m.body or "") + footer(settings, m)


def whatsapp_link(settings: Settings, m: OutboundMessage) -> str | None:
    """Opens WhatsApp (app on the phone, WhatsApp Web on a computer) on this number with the message typed in."""
    if m.channel != "whatsapp" or not m.to_phone or not m.body:
        return None
    return f"https://wa.me/{m.to_phone.lstrip('+')}?text={quote(whatsapp_text(settings, m), safe='')}"


def mark_whatsapp_sent(db: Session, settings: Settings, m: OutboundMessage, user: User, *, body: str | None = None, request=None) -> None:
    """The CEO sent it from WhatsApp himself: record it (with his edits, if any)."""
    if m.channel != "whatsapp" or m.status != "ready":
        raise MessageError(409, "message_not_waiting", "This message is not waiting to be sent")
    if dnc_matches(db, email=m.to_email, phone=m.to_phone, domain=None):
        m.status, m.error_code, m.error_message = "cancelled", "do_not_contact", "The number was added to the do-not-contact list"
        db.commit()
        raise MessageError(409, "do_not_contact", "This number is on the do-not-contact list")
    edited = body is not None and body.strip() != (m.body or "")
    if edited:
        m.body = body.strip()
    now = datetime.now(timezone.utc)
    m.status, m.sent_at, m.decided_by_user_id = "sent", now, user.id
    agent = db.get(Agent, m.agent_id) if m.agent_id else None
    _on_lead(db, m, agent, user, now)
    audit.record(db, "message.sent", request=request, user=user, entity_type="message", entity_id=m.id,
                 details={"code": m.code, "kind": m.kind, "channel": "whatsapp", "to": m.to_phone, "agent": agent.key if agent else None,
                          "sent_by": "ceo_from_whatsapp", "edited": edited})
    db.commit()


def on_decided(db: Session, settings: Settings, r: ApprovalRequest, user: User) -> None:
    """Called after an approval about a message is approved, rejected or cancelled on the approvals page."""
    m = db.scalar(select(OutboundMessage).where(OutboundMessage.approval_id == r.id))
    if m is None or m.status != "pending_approval":
        return
    if r.status == "approved":
        try:
            deliver(db, settings, m, executor=f"approved by {user.email}", user=user)
        except MessageError:
            pass
    elif r.status in ("rejected", "cancelled"):
        m.status, m.decided_by_user_id = ("rejected" if r.status == "rejected" else "cancelled"), user.id
        db.commit()


def sync_expired(db: Session) -> None:
    """Messages whose approval expired."""
    rows = db.execute(select(OutboundMessage, ApprovalRequest.status).join(ApprovalRequest, OutboundMessage.approval_id == ApprovalRequest.id)
                      .where(OutboundMessage.status == "pending_approval", ApprovalRequest.status.in_(("expired", "rejected", "cancelled")))).all()
    for m, st in rows:
        m.status = {"expired": "expired", "rejected": "rejected", "cancelled": "cancelled"}[st]


# ---------- the queue ----------

def process_queue(engine: Engine, settings: Settings, limit: int = MAX_PER_PASS) -> int:
    done = 0
    with Session(engine) as db:
        stale = datetime.now(timezone.utc) - timedelta(minutes=15)
        for m in db.scalars(select(OutboundMessage).where(OutboundMessage.status == "drafting", OutboundMessage.updated_at < stale)):
            m.status = "queued"
        db.commit()
        for _ in range(limit):
            c = get_controls(db)
            if c.emergency_stop or c.ai_paused:
                break
            m = _claim(db)
            if m is None:
                break
            try:
                draft(db, settings, m)
            except Exception:  # noqa: BLE001
                logger.exception("Message %s failed", m.id)
                db.rollback()
                m = db.get(OutboundMessage, m.id)
                m.status, m.error_code, m.error_message = "draft_failed", "internal_error", "Something went wrong; try again"
                db.commit()
            done += 1
    return done


_lock = threading.Lock()
_again = threading.Event()


def kick(engine: Engine, settings: Settings) -> threading.Thread | None:
    _again.set()
    if _lock.locked():
        return None

    def run() -> None:
        if not _lock.acquire(blocking=False):
            return
        try:
            while _again.is_set():
                _again.clear()
                process_queue(engine, settings)
        except Exception:  # noqa: BLE001
            logger.exception("Message queue pass failed")
        finally:
            _lock.release()

    t = threading.Thread(target=run, name="messages", daemon=True)
    t.start()
    return t


def unsubscribe(db: Session, token: str) -> OutboundMessage | None:
    from app.models import DoNotContact

    m = db.scalar(select(OutboundMessage).where(OutboundMessage.unsubscribe_token == token))
    if m is None or not m.to_email:
        return None
    if not db.scalar(select(DoNotContact).where(DoNotContact.kind == "email", DoNotContact.value == m.to_email)):
        db.add(DoNotContact(kind="email", value=m.to_email, reason=f"Unsubscribed with the link in {m.code}"))
        audit.record(db, "do_not_contact.unsubscribed", actor_type="system", actor_label="unsubscribe link", entity_type="message",
                     entity_id=m.id, details={"code": m.code, "email": m.to_email})
    for o in db.scalars(select(OutboundMessage).where(OutboundMessage.to_email == m.to_email, OutboundMessage.status.in_(OPEN))):
        o.status, o.error_code, o.error_message = "cancelled", "do_not_contact", "Unsubscribed"
    db.commit()
    return m

