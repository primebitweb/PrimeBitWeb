"""AI employees working on the company's tasks (Phase 12.1).

A task given to an AI employee gets an *output*: one version at a time, made by that employee from the task itself
(task.detail: what is asked, the project and client, related tasks and the outputs already approved on them, earlier
versions and the CEO's notes). The CEO approves it, sends it back with a note (a new version is made with the note),
or rejects it. Outputs are drafts: plans, texts, code, checklists, message drafts. Nothing is sent, published or
changed outside the platform by this.

Outputs wait in a queue and are made one at a time per AI employee, in the background (a thread started when one is
requested, and the workflow worker as a safety net). Nothing starts during the emergency stop or while the AI is
paused; queued outputs wait.
"""

from __future__ import annotations

import logging
import re
import threading
from typing import Any

from pydantic import field_validator
from sqlalchemy import and_, exists, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.client import AIError, complete
from app.ai.runtime import (
    RUNTIMES,
    STALE_AFTER,
    CodeDraft,
    _as_objects,
    _choice,
    _Lenient,
    _lines,
    _text,
    build_messages,
    mark_stale,
    memory_for_prompt,
    now_utc,
    risky_code,
    verify,
)
from app.ai.tools import ToolContext, run_tools
from app.core import audit
from app.core.approvals import get_controls
from app.core.config import Settings
from app.core.notify import notify
from app.models import Agent, AgentTask, Task, TaskOutput, User

logger = logging.getLogger("app.ai.work")

DELIVERABLE_TYPES = ("plan", "code", "content", "message_draft", "checklist", "test_plan", "report", "other")
MAX_PER_PASS = 5


class WorkReport(_Lenient):
    summary: str
    deliverable_type: str = "other"
    deliverable: str = ""
    code_drafts: list[CodeDraft] = []
    assumptions: list[str] = []
    questions: list[str] = []
    next_steps: list[str] = []
    risks: list[str] = []
    missing_data: list[str] = []

    @classmethod
    def prompt_shape(cls) -> str:
        return (
            '{"summary":"2-3 sentences: what you delivered","deliverable_type":"plan|code|content|message_draft|checklist|test_plan|report|other",'
            '"deliverable":"the work itself, complete and ready to review (Markdown: headings, lists, tables allowed)",'
            '"code_drafts":[{"title":"","language":"php|css|js|html|sql|htaccess|nginx|json|text","where":"e.g. child theme header.php",'
            '"code":"","how_to_test":""}] (only when code is part of the work; drafts, never run),'
            '"assumptions":["what you assumed because DATA did not say"],"questions":["what the CEO or the client must answer"],'
            '"next_steps":["what happens after approval, who does it"],"risks":[""],"missing_data":[""]}'
            " Use [] for empty lists."
        )

    @field_validator("summary", mode="before")
    @classmethod
    def _s(cls, v: Any) -> str:
        v = _text(v, 1500)
        if not v:
            raise ValueError("summary is required")
        return v

    @field_validator("deliverable_type", mode="before")
    @classmethod
    def _dt(cls, v: Any) -> str:
        return _choice(v, DELIVERABLE_TYPES, "other")

    @field_validator("deliverable", mode="before")
    @classmethod
    def _d(cls, v: Any) -> str:
        # the work keeps its line breaks (Markdown); only its length is limited
        if v is None:
            return ""
        return (v if isinstance(v, str) else _text(v, 12000)).strip()[:12000]

    @field_validator("code_drafts", mode="before")
    @classmethod
    def _c(cls, v: Any) -> list:
        return [x for x in _as_objects(v, "code", 6) if isinstance(x.get("code"), str) and x["code"].strip()]

    @field_validator("assumptions", "questions", "next_steps", "risks", "missing_data", mode="before")
    @classmethod
    def _ls(cls, v: Any) -> list[str]:
        return _lines(v, 10, 500)


COMMON = (
    "Do the company task in DATA (task.detail) and deliver its output for the CEO to review: {role} Deliver the work "
    "itself in `deliverable`, complete and usable (not a description of what you would do). Build on related_tasks and "
    "their approved_outputs (work already handed over) and on earlier_versions: when the CEO wrote a note there or in "
    "the REQUIREMENT below, follow it. Where DATA does not say something, write a clearly marked assumption or a question "
    "instead of inventing facts, names, prices or dates. When DATA has `stage`, the task moves between departments: "
    "deliver only that stage's part (stage.deliver), building on previous_stages and their approved_output (what the "
    "earlier departments handed over), and make it ready for next_stage. Everything is a draft: nothing is sent, "
    "published or applied."
)
ROLES = {
    "wordpress-developer": "you are PrimeBitWeb's WordPress / WooCommerce engineer. For building work give the steps and "
                           "the code drafts (WordPress coding standards; where each file goes; how to test). For testing "
                           "work give a test plan or checklist with what to check, on which browsers/devices, and how to "
                           "record results.",
    "project-manager": "you are PrimeBitWeb's project manager. Give plans, schedules, checklists, handover notes and "
                       "messages to clients (as drafts for the CEO, in a polite professional tone, with what was "
                       "delivered and exactly what the client must approve or answer).",
    "sales-manager": "you are PrimeBitWeb's sales manager. Give sales texts, client messages, proposal content and "
                     "follow-up plans; prices only from DATA.",
    "sales-researcher": "you are PrimeBitWeb's sales researcher. Give research notes, comparisons and summaries from DATA, "
                        "marking what is a fact and what is your assessment.",
    "executive-assistant": "you are the CEO's executive assistant. Give summaries, checklists, notes, messages and "
                           "follow-up lists.",
    # Phase 12.5
    "marketing-specialist": "you are PrimeBitWeb's marketing specialist. Give social media posts (Arabic and English when "
                            "useful: hook, message, call to action, hashtags), content calendars, campaign plans, website and "
                            "landing page copy, article outlines and drafts with SEO titles, and case studies from real "
                            "project data. Services and prices only from services_catalog. Nothing is published.",
    "support-specialist": "you are PrimeBitWeb's customer support specialist. Restate the client's request and its urgency, "
                          "sort it (question / change request / bug / new paid work) and say which department should take "
                          "it, give a troubleshooting checklist when it is a problem, and draft a polite reply to the client "
                          "in their language without promising dates, prices or fixes DATA does not support. Nothing is sent.",
    "finance-admin": "you are PrimeBitWeb's finance and admin assistant. Use finance_overview for real invoices, quotations "
                     "and payments (exact codes, amounts and currencies). Give follow-up lists, payment reminder drafts "
                     "(polite, with the invoice code, amount left and due date), summaries of what is owed and what came "
                     "in, and checklists for contracts, onboarding, hiring and admin. Never invent amounts, dates or bank "
                     "details. Nothing is sent and no payment is made.",
}

# Phase 12.5: besides task.detail, the tools an employee also reads for its task outputs (when assigned to it)
WORK_TOOLS: dict[str, set[str]] = {
    "marketing-specialist": {"services.catalog"},
    "finance-admin": {"finance.overview"},
}

# Which AI employee fits a task, from its words (no AI, no tokens). The CEO can always choose another.
RULES: list[tuple[str, tuple[str, ...]]] = [
    # Phase 12.5 (checked first: their words are specific; an employee that is not active is skipped)
    ("finance-admin", ("فاتورة", "فواتير", "الفاتورة", "الفواتير", "تحصيل", "مدفوعات", "دفعة", "مستحقات", "مصروفات", "حسابات", "العقد", "عقود", "توظيف",
                       "مرتبات", "invoice", "unpaid", "payment reminder", "expense", "accounting", "contract", "hiring",
                       "job description", "payroll")),
    ("marketing-specialist", ("تسويق", "بوست", "بوستات", "سوشيال", "فيسبوك", "انستجرام", "إنستجرام", "لينكدإن", "محتوى", "مقال",
                              "مقالة", "مدونة", "حملة", "إعلان", "اعلان", "المحتوى", "التسويق", "دراسة حالة", "marketing", "social media", "facebook",
                              "instagram", "linkedin", "content", "blog", "article", "campaign", "ad copy", "case study", "newsletter")),
    ("support-specialist", ("دعم", "الدعم", "شكوى", "استفسار", "تذكرة", "رد على العميل", "رسالة العميل", "طلب العميل", "support", "ticket",
                            "complaint", "inquiry", "enquiry", "client request", "customer request")),
    ("wordpress-developer", ("تصميم", "تطوير", "برمج", "كود", "هيدر", "فوتر", "صفحة", "صفحات", "موقع", "ووردبريس", "ووكومرس",
                             "متصفح", "اختبار", "سرعة", "استضافة", "إضافة", "قالب", "ثيم", "responsive", "mobile", "موبايل",
                             "design", "develop", "code", "header", "footer", "page", "website", "wordpress", "woocommerce",
                             "plugin", "theme", "browser", "test", "speed", "seo", "css", "php", "bug", "fix", "deploy")),
    ("sales-manager", ("عرض سعر", "عرض أسعار", "عميل محتمل", "بيع", "مبيعات", "تسعير", "proposal", "quotation", "lead", "sales", "pricing")),
    ("sales-researcher", ("بحث عن", "منافس", "سوق", "research", "competitor", "market")),
    ("project-manager", ("العميل", "موافقة", "تسليم", "خطة", "جدول", "متابعة", "اجتماع", "متطلبات", "client", "approval",
                         "handover", "delivery", "plan", "schedule", "meeting", "requirements", "follow")),
]
FALLBACK = "executive-assistant"


def suggest_agent_key(task: Task, available: set[str]) -> tuple[str | None, str | None]:
    """(agent key, the word that decided it). Only active AI employees whose runtime exists are suggested."""
    text = f"{task.title} {task.description or ''}".lower()
    for key, words in RULES:
        if key not in available:
            continue
        for w in words:
            if re.search(rf"(?<![\w]){re.escape(w.lower())}", text):
                return key, w
    return (FALLBACK, None) if FALLBACK in available else (None, None)


def available_agents(db: Session) -> dict[str, Agent]:
    return {a.key: a for a in db.scalars(select(Agent).where(Agent.status == "active", Agent.key.in_(RUNTIMES)))}


# ---------- running one output ----------

def _finish_output(db: Session, out: TaskOutput, status: str, **fields: Any) -> None:
    out.status, out.finished_at = status, now_utc()
    for k, v in fields.items():
        setattr(out, k, v)


def run_output(db: Session, out: TaskOutput, settings: Settings) -> TaskOutput:
    """Make one claimed (running) output. Never raises for AI problems: the output is marked failed instead."""
    task = db.get(Task, out.task_id)
    agent = db.get(Agent, out.agent_id) if out.agent_id else None
    requester = db.get(User, out.requested_by_user_id) if out.requested_by_user_id else None
    if task is None or agent is None:
        _finish_output(db, out, "failed", error_code="agent_missing", error_message="The AI employee or the task no longer exists")
        db.commit()
        return out
    if agent.status != "active" or agent.key not in RUNTIMES:
        _finish_output(db, out, "failed", error_code="agent_not_active", error_message="Activate this AI employee first")
        db.commit()
        return out
    if settings.ai_provider == "none" or not (agent.model_name or settings.ai_model_effective):
        _finish_output(db, out, "failed", error_code="ai_not_configured", error_message="No AI provider is configured (AI_PROVIDER in .env)")
        db.commit()
        return out
    mark_stale(db, agent)
    at = AgentTask(agent_id=agent.id, kind="work_task", input_text=out.instructions, status="running",
                   requested_by_user_id=out.requested_by_user_id, project_id=task.project_id, work_task_id=task.id)
    db.add(at)
    try:
        db.commit()
    except IntegrityError:  # the employee is busy with something else: wait for the next pass
        db.rollback()
        out.status, out.started_at = "queued", None
        db.commit()
        return out
    out.agent_task_id = at.id
    db.commit()

    now = now_utc()
    lang = requester.preferred_language if requester else "ar"
    ctx = ToolContext(db=db, settings=settings, agent=agent, today=now.astimezone(settings.company_tz).date(), now=now,
                      period_days=1, project_id=task.project_id, task_id=task.id)
    tools = run_tools(ctx, only={"task.detail"} | WORK_TOOLS.get(agent.key, set()))
    at.tools = tools
    db.commit()
    data = {"tools": {t["key"]: t["data"] for t in tools if t.get("ok")},
            "unavailable": [{"tool": t["key"], "reason": t.get("error")} for t in tools if not t.get("ok")]}
    role = ROLES.get(agent.key, ROLES[FALLBACK])
    messages = build_messages(agent, "work_task", out.instructions, data, memory_for_prompt(db, agent, now), lang, settings, now,
                              task_text=COMMON.format(role=role))

    def close(status: str, **fields: Any) -> TaskOutput:
        for k, v in fields.items():
            setattr(at, k, v)
        at.status, at.finished_at = ("succeeded" if status == "ready" else "failed"), now_utc()
        _finish_output(db, out, status, error_code=fields.get("error_code"), error_message=fields.get("error_message"))
        audit.record(db, "agent.task_run", user=requester, entity_type="agent_task", entity_id=at.id,
                     details={"code": at.code, "agent": agent.key, "kind": "work_task", "status": at.status, "task": task.code,
                              "version": out.version, "error_code": at.error_code})
        if status == "ready":
            notify(db, [requester] if requester else [], "task.output_ready",
                   title=f"{agent.name} delivered {task.code} v{out.version}: {task.title}",
                   params={"name": agent.name, "name_ar": agent.name_ar, "code": task.code, "title": task.title, "version": out.version},
                   link=f"/tasks/{task.id}", entity=("task", task.id))
        db.commit()
        return out

    try:
        result = complete(db, messages, purpose="agent:work_task", user=requester, agent=agent, schema=WorkReport,
                          max_tokens=settings.ai_max_output_tokens, settings=settings)
    except AIError as e:
        return close("failed", error_code=e.code, error_message=e.message[:500], ai_run_id=e.run_id)
    report = result.data.model_dump()
    checks = verify(report, data)
    checks["risky_code"] = risky_code(report.get("code_drafts") or [])
    checks["tools_unavailable"] = data["unavailable"]
    u = result.usage
    return close("ready", report=report, checks=checks, ai_run_id=result.run_id, model_used=result.model_used,
                 latency_ms=result.latency_ms, total_tokens=u.total_tokens if u else None)


# ---------- the queue ----------

def _claim(db: Session) -> TaskOutput | None:
    """The oldest queued output whose AI employee is free, marked running (safe with several workers)."""
    busy = exists().where(AgentTask.agent_id == TaskOutput.agent_id, AgentTask.status == "running")
    o2 = TaskOutput.__table__.alias("o2")
    busy_out = exists().where(and_(o2.c.agent_id == TaskOutput.agent_id, o2.c.status == "running"))
    out = db.scalars(select(TaskOutput).where(TaskOutput.status == "queued", ~busy, ~busy_out)
                     .order_by(TaskOutput.created_at).limit(1).with_for_update(skip_locked=True)).first()
    if out is None:
        return None
    out.status, out.started_at = "running", now_utc()
    db.commit()
    return out


def process_queue(engine: Engine, settings: Settings, limit: int = MAX_PER_PASS) -> int:
    """Make up to `limit` queued outputs, one after another. Returns how many were made (ready or failed)."""
    done = 0
    with Session(engine) as db:
        # an output left "running" by a stopped server goes back to the queue
        db.execute(update(TaskOutput).where(TaskOutput.status == "running", TaskOutput.started_at < now_utc() - STALE_AFTER)
                   .values(status="queued", started_at=None))
        db.commit()
        for _ in range(limit):
            c = get_controls(db)
            if c.emergency_stop or c.ai_paused:
                break
            out = _claim(db)
            if out is None:
                break
            try:
                run_output(db, out, settings)
            except Exception:  # noqa: BLE001 — one broken output must not stop the queue
                logger.exception("Output %s failed", out.id)
                db.rollback()
                _finish_output(db, out, "failed", error_code="internal_error", error_message="Something went wrong; try again")
                db.commit()
            done += 1
    return done


_kick_lock = threading.Lock()
_again = threading.Event()


def kick(engine: Engine, settings: Settings) -> threading.Thread | None:
    """Start working on the queue now, in the background (no waiting for the worker's next pass).
    If a pass is already running it is asked to look again when it ends, so nothing queued is left waiting."""
    _again.set()
    if _kick_lock.locked():
        return None

    def run() -> None:
        if not _kick_lock.acquire(blocking=False):
            return
        try:
            while _again.is_set():
                _again.clear()
                process_queue(engine, settings)
        except Exception:  # noqa: BLE001
            logger.exception("Output queue pass failed")
        finally:
            _kick_lock.release()

    t = threading.Thread(target=run, name="task-outputs", daemon=True)
    t.start()
    return t
