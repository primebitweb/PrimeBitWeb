"""Tools an AI employee can use (Phase 7). All read-only: they read company data, never change it.

Each tool needs one of the agent's own permissions (app.ai.policy) AND must be assigned to the
agent. The runtime calls the tools itself and gives their results to the model as data; the model
never calls a tool directly and can never reach something outside this list.

Results are small and bounded (lists capped, no contact details such as emails or phone numbers),
and every task keeps exactly what was given to the model, so the CEO can check a report against it.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.ai.siteaudit import audit_site
from app.ai.webcheck import check_site
from app.core.config import Settings
from app.models import (
    AgentTask,
    Agent,
    ApprovalRequest,
    AuditLog,
    Client,
    Lead,
    LeadActivity,
    Project,
    ProjectMilestone,
    Service,
    SystemControl,
    Task,
    User,
)
from app.models.leads import OPEN_STAGES
from app.models.projects import ACTIVE_PROJECT_STATUSES
from app.models.tasks import OPEN_TASK_STATUSES

LIST_CAP = 15
TASK_CODE_RE = re.compile(r"\bTSK-(\d{4,})\b")


@dataclass
class ToolContext:
    db: Session
    settings: Settings
    agent: Agent
    today: date
    now: datetime
    period_days: int  # 1 for a daily brief, 7 for a weekly report
    project_id: uuid.UUID | None = None  # the project a project review / plan is about (Phase 9.1)
    lead_id: uuid.UUID | None = None     # the lead a lead strategy is about (Phase 9.2)
    task_id: uuid.UUID | None = None     # the company task an output is for (Phase 12.1)


@dataclass
class Tool:
    key: str
    permission: str
    description: str
    run: Callable[[ToolContext], dict[str, Any]]
    needs_project: bool = False  # only runs when the task is about one project
    needs_lead: bool = False     # only runs when the task is about one lead
    needs_task: bool = False     # only runs for an output on one company task (Phase 12.1)
    builtin: bool = False        # part of the job itself (the task being worked on): needs no assignment, only the permission


def _names(db: Session, ids: set) -> dict:
    ids = {i for i in ids if i}
    return {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}


def _iso(d: date | datetime | None) -> str | None:
    return d.isoformat() if d else None


def _money(v: Decimal | None) -> str | None:
    return None if v is None else f"{v:.2f}"


# ---------- tools ----------

def tasks_overview(ctx: ToolContext) -> dict[str, Any]:
    db, today = ctx.db, ctx.today
    open_q = select(Task).where(Task.status.in_(OPEN_TASK_STATUSES))
    by_status = dict(db.execute(select(Task.status, func.count()).where(Task.status.in_(OPEN_TASK_STATUSES)).group_by(Task.status)).all())
    overdue = list(db.scalars(open_q.where(Task.due_date < today).order_by(Task.due_date, Task.number).limit(LIST_CAP)))
    due_today = list(db.scalars(open_q.where(Task.due_date == today).order_by(Task.number).limit(LIST_CAP)))
    soon = list(db.scalars(open_q.where(Task.due_date > today, Task.due_date <= today + timedelta(days=7)).order_by(Task.due_date).limit(LIST_CAP)))
    unassigned = list(db.scalars(open_q.where(Task.assignee_user_id.is_(None), Task.priority.in_(("high", "urgent"))).order_by(Task.number).limit(10)))
    since = ctx.now - timedelta(days=ctx.period_days)
    done_recent = db.scalar(select(func.count()).select_from(Task).where(Task.status == "done", Task.completed_at >= since)) or 0
    count = lambda cond: db.scalar(select(func.count()).select_from(Task).where(Task.status.in_(OPEN_TASK_STATUSES), cond)) or 0  # noqa: E731
    rows = overdue + due_today + soon + unassigned
    names = _names(db, {t.assignee_user_id for t in rows})
    projects = {p.id: p.code for p in db.scalars(select(Project).where(Project.id.in_({t.project_id for t in rows if t.project_id})))} if rows else {}

    def row(t: Task) -> dict[str, Any]:
        r = {"code": t.code, "title": t.title, "status": t.status, "priority": t.priority, "due_date": _iso(t.due_date),
             "assignee": names.get(t.assignee_user_id), "project": projects.get(t.project_id)}
        if t.due_date and t.due_date < today:
            r["days_overdue"] = (today - t.due_date).days
        return r

    return {
        "open_by_status": by_status,
        "open_total": sum(by_status.values()),
        "overdue_total": count(Task.due_date < today),
        "due_today_total": count(Task.due_date == today),
        "due_next_7_days_total": count(and_(Task.due_date > today, Task.due_date <= today + timedelta(days=7))),
        f"completed_last_{ctx.period_days}_days": done_recent,
        "overdue": [row(t) for t in overdue],
        "due_today": [row(t) for t in due_today],
        "due_next_7_days": [row(t) for t in soon],
        "unassigned_high_priority": [row(t) for t in unassigned],
    }


def projects_overview(ctx: ToolContext) -> dict[str, Any]:
    db, today = ctx.db, ctx.today
    by_status = dict(db.execute(select(Project.status, func.count()).group_by(Project.status)).all())
    active = list(db.scalars(select(Project).where(Project.status.in_(ACTIVE_PROJECT_STATUSES))
                             .order_by(Project.due_date.is_(None), Project.due_date, Project.number).limit(20)))
    clients = {c.id: c.name for c in db.scalars(select(Client).where(Client.id.in_({p.client_id for p in active if p.client_id})))} if active else {}
    managers = _names(db, {p.manager_user_id for p in active})
    out = []
    for p in active:
        ms = list(db.scalars(select(ProjectMilestone).where(ProjectMilestone.project_id == p.id).order_by(ProjectMilestone.position)))
        nxt = next((m for m in ms if not m.done), None)
        r = {"code": p.code, "name": p.name, "status": p.status, "priority": p.priority, "due_date": _iso(p.due_date),
             "client": clients.get(p.client_id), "manager": managers.get(p.manager_user_id),
             "milestones_done": sum(1 for m in ms if m.done), "milestones_total": len(ms),
             "next_milestone": {"title": nxt.title, "due_date": _iso(nxt.due_date)} if nxt else None}
        if p.due_date:
            r["days_to_due"] = (p.due_date - today).days
        out.append(r)
    overdue = db.scalar(select(func.count()).select_from(Project).where(Project.status.in_(ACTIVE_PROJECT_STATUSES), Project.due_date < today)) or 0
    return {"by_status": by_status, "active_total": sum(v for k, v in by_status.items() if k in ACTIVE_PROJECT_STATUSES),
            "overdue_total": overdue, "active": out}


def leads_overview(ctx: ToolContext) -> dict[str, Any]:
    db = ctx.db
    by_stage = dict(db.execute(select(Lead.stage, func.count()).group_by(Lead.stage)).all())
    value = db.execute(select(Lead.currency, func.sum(Lead.estimated_value)).where(Lead.stage.in_(OPEN_STAGES), Lead.estimated_value.is_not(None))
                       .group_by(Lead.currency)).all()
    due = list(db.scalars(select(Lead).where(Lead.stage.in_(OPEN_STAGES), Lead.next_follow_up_at.is_not(None), Lead.next_follow_up_at <= ctx.now)
                          .order_by(Lead.next_follow_up_at).limit(LIST_CAP)))
    upcoming = list(db.scalars(select(Lead).where(Lead.stage.in_(OPEN_STAGES), Lead.next_follow_up_at > ctx.now,
                                                  Lead.next_follow_up_at <= ctx.now + timedelta(days=ctx.period_days))
                               .order_by(Lead.next_follow_up_at).limit(LIST_CAP)))
    names = _names(db, {lead.owner_user_id for lead in due + upcoming})
    since = ctx.now - timedelta(days=max(ctx.period_days, 7))

    def row(lead: Lead) -> dict[str, Any]:
        return {"name": lead.name, "stage": lead.stage, "service": lead.service, "owner": names.get(lead.owner_user_id),
                "follow_up_at": _iso(lead.next_follow_up_at), "follow_up_note": lead.next_follow_up_note,
                "estimated_value": _money(lead.estimated_value), "currency": lead.currency if lead.estimated_value is not None else None}

    return {
        "by_stage": by_stage,
        "open_estimated_value": {cur: _money(v) for cur, v in value},
        "follow_ups_due": [row(x) for x in due],
        "follow_ups_upcoming": [row(x) for x in upcoming],
        f"new_last_{max(ctx.period_days, 7)}_days": db.scalar(select(func.count()).select_from(Lead).where(Lead.created_at >= since)) or 0,
        "won_last_30_days": db.scalar(select(func.count()).select_from(Lead).where(Lead.stage == "won", Lead.updated_at >= ctx.now - timedelta(days=30))) or 0,
        "lost_last_30_days": db.scalar(select(func.count()).select_from(Lead).where(Lead.stage == "lost", Lead.updated_at >= ctx.now - timedelta(days=30))) or 0,
    }


def approvals_overview(ctx: ToolContext) -> dict[str, Any]:
    db = ctx.db
    pending_q = select(ApprovalRequest).where(ApprovalRequest.status == "pending", ApprovalRequest.expires_at > ctx.now)
    pending = list(db.scalars(pending_q.order_by(ApprovalRequest.expires_at).limit(LIST_CAP)))
    users = _names(db, {r.requested_by_user_id for r in pending})
    agents = {a.id: a.name for a in db.scalars(select(Agent).where(Agent.id.in_({r.requested_by_agent_id for r in pending if r.requested_by_agent_id})))} if pending else {}
    c = db.get(SystemControl, 1)
    total = db.scalar(select(func.count()).select_from(ApprovalRequest).where(ApprovalRequest.status == "pending", ApprovalRequest.expires_at > ctx.now)) or 0
    return {
        "pending_total": total,
        "pending": [{"code": r.code, "title": r.title, "action": r.action, "risk": r.risk, "expires_at": _iso(r.expires_at),
                     "requested_by": users.get(r.requested_by_user_id) or agents.get(r.requested_by_agent_id)} for r in pending],
        "expiring_within_24h": sum(1 for r in pending if r.expires_at <= ctx.now + timedelta(hours=24)),
        "high_risk": sum(1 for r in pending if r.risk == "high"),
        "emergency_stop": bool(c and c.emergency_stop),
        "ai_paused": bool(c and c.ai_paused),
    }


# Activity that matters to the CEO; sign-ins, profile and preference changes are left out.
# The AI's own housekeeping (connection tests, its tasks and memory) is not company work either.
NOISE = ("auth.", "user.preferences", "user.profile", "permission.denied", "ai.", "agent.task_run", "agent.memory")
DETAIL_FIELDS = ("code", "title", "name", "key", "status", "stage", "action")


def activity_recent(ctx: ToolContext) -> dict[str, Any]:
    db = ctx.db
    since = ctx.now - timedelta(days=ctx.period_days)
    not_noise = and_(*[~AuditLog.action.startswith(n) for n in NOISE])
    counts = db.execute(select(AuditLog.action, func.count()).where(AuditLog.occurred_at >= since, not_noise)
                        .group_by(AuditLog.action).order_by(func.count().desc()).limit(15)).all()
    events = list(db.scalars(select(AuditLog).where(AuditLog.occurred_at >= since, not_noise).order_by(AuditLog.occurred_at.desc()).limit(12)))

    def summary(e: AuditLog) -> dict[str, Any]:
        d = e.details or {}
        small = {k: d[k] for k in DETAIL_FIELDS if isinstance(d.get(k), (str, int))}
        return {"at": e.occurred_at.astimezone(ctx.settings.company_tz).strftime("%Y-%m-%d %H:%M"), "action": e.action,
                "by": e.actor_label or e.actor_type, **small}

    return {"since": _iso(since), "by_action": dict(counts), "total": sum(n for _, n in counts), "recent": [summary(e) for e in events]}


def project_detail(ctx: ToolContext) -> dict[str, Any]:
    """One project in full: milestones and every task, with what is late. Names only, never contact details."""
    db, today = ctx.db, ctx.today
    p = db.get(Project, ctx.project_id)
    if p is None:
        raise LookupError("project not found")
    ms = list(db.scalars(select(ProjectMilestone).where(ProjectMilestone.project_id == p.id).order_by(ProjectMilestone.position)))
    tasks = list(db.scalars(select(Task).where(Task.project_id == p.id).order_by(Task.number).limit(80)))
    names = _names(db, {t.assignee_user_id for t in tasks} | {p.manager_user_id})
    client = db.get(Client, p.client_id) if p.client_id else None
    codes = {t.id: t.code for t in tasks}
    ms_titles = {m.id: m.title for m in ms}

    def task_row(t: Task) -> dict[str, Any]:
        r = {"code": t.code, "title": t.title, "status": t.status, "priority": t.priority, "due_date": _iso(t.due_date),
             "assignee": names.get(t.assignee_user_id), "subtask_of": codes.get(t.parent_task_id),
             "milestone": ms_titles.get(t.milestone_id)}
        if t.status != "done" and t.due_date and t.due_date < today:
            r["days_overdue"] = (today - t.due_date).days
        return r

    open_tasks = [t for t in tasks if t.status in OPEN_TASK_STATUSES]
    out: dict[str, Any] = {
        "code": p.code, "name": p.name, "type": p.type, "status": p.status, "priority": p.priority,
        "description": (p.description or "")[:1500], "start_date": _iso(p.start_date), "due_date": _iso(p.due_date),
        "client": client.name if client else None, "client_website": client.website if client else None,
        "manager": names.get(p.manager_user_id), "latest_site_audit": latest_site_audit(db, p.id),
        "milestones": [{"title": m.title, "due_date": _iso(m.due_date), "done": m.done,
                        **({"days_overdue": (today - m.due_date).days} if not m.done and m.due_date and m.due_date < today else {})}
                       for m in ms],
        "tasks_total": len(tasks), "tasks_done": len(tasks) - len(open_tasks),
        "tasks_overdue": sum(1 for t in open_tasks if t.due_date and t.due_date < today),
        "tasks_unassigned": sum(1 for t in open_tasks if t.assignee_user_id is None),
        "tasks": [task_row(t) for t in tasks],
    }
    if p.due_date:
        out["days_to_due"] = (p.due_date - today).days
    return out


def _output_brief(db: Session, task_id: uuid.UUID, statuses: tuple[str, ...], limit: int, size: int,
                  stage_id: uuid.UUID | None = None) -> list[dict[str, Any]]:
    from app.models import TaskOutput

    q = select(TaskOutput).where(TaskOutput.task_id == task_id, TaskOutput.status.in_(statuses))
    if stage_id is not None:
        q = q.where(TaskOutput.stage_id == stage_id)
    rows = list(db.scalars(q.order_by(TaskOutput.version.desc()).limit(limit)))
    reports = {t.id: t.report for t in db.scalars(select(AgentTask).where(AgentTask.id.in_([r.agent_task_id for r in rows if r.agent_task_id])))}
    out = []
    for r in rows:
        rep = reports.get(r.agent_task_id) or {}
        out.append({"version": r.version, "status": r.status, "summary": rep.get("summary"),
                    "deliverable": (rep.get("deliverable") or "")[:size], "ceo_note": r.review_note,
                    "code_titles": [c.get("title") for c in rep.get("code_drafts") or [] if isinstance(c, dict)]})
    return out


def task_detail(ctx: ToolContext) -> dict[str, Any]:
    """The company task being worked on (Phase 12.1): what is asked, its project and client, related tasks with their
    approved outputs (the work handed over), and this task's earlier versions with the CEO's notes. Names only."""
    db, today = ctx.db, ctx.today
    t = db.get(Task, ctx.task_id)
    if t is None:
        raise LookupError("task not found")
    p = db.get(Project, t.project_id) if t.project_id else None
    client = db.get(Client, p.client_id) if p is not None and p.client_id else None
    subtasks = list(db.scalars(select(Task).where(Task.parent_task_id == t.id).order_by(Task.position).limit(30)))
    names = _names(db, {t.assignee_user_id} | {x.assignee_user_id for x in subtasks})
    related_numbers = {int(n) for n in TASK_CODE_RE.findall(f"{t.title} {t.description or ''}")} - {t.number}
    related = list(db.scalars(select(Task).where(Task.number.in_(related_numbers)).limit(8))) if related_numbers else []
    if t.parent_task_id:
        parent = db.get(Task, t.parent_task_id)
        if parent is not None and parent not in related:
            related.insert(0, parent)
    out: dict[str, Any] = {
        "code": t.code, "title": t.title, "description": (t.description or "")[:3000], "status": t.status, "priority": t.priority,
        "due_date": _iso(t.due_date), "responsible_person": names.get(t.assignee_user_id),
        "subtasks": [{"code": x.code, "title": x.title, "status": x.status, "assignee": names.get(x.assignee_user_id)} for x in subtasks],
        "related_tasks": [{"code": r.code, "title": r.title, "status": r.status, "description": (r.description or "")[:800],
                           "approved_outputs": _output_brief(db, r.id, ("approved",), 1, 3000)} for r in related],
    }
    # Phase 12.4: a task with stages — this stage's part only, built on what earlier stages handed over
    from app.models import Department, TaskStage

    stages = list(db.scalars(select(TaskStage).where(TaskStage.task_id == t.id).order_by(TaskStage.position)))
    current = next((x for x in stages if x.status == "active"), None)
    out["earlier_versions"] = _output_brief(db, t.id, ("ready", "approved", "changes_requested", "rejected"), 2, 2500,
                                            current.id if current else None)
    if current is not None:
        depts = {d.id: d.name_en for d in db.scalars(select(Department).where(Department.id.in_({x.department_id for x in stages if x.department_id})))}
        out["stage"] = {"number": current.position + 1, "of": len(stages), "title": current.title,
                        "department": depts.get(current.department_id), "deliver": current.deliver or current.title}
        out["previous_stages"] = [
            {"number": x.position + 1, "title": x.title, "department": depts.get(x.department_id), "status": x.status,
             "approved_output": (_output_brief(db, t.id, ("approved",), 1, 4000, x.id) or [None])[0]}
            for x in stages if x.position < current.position]
        out["next_stage"] = next(({"title": x.title, "department": depts.get(x.department_id)} for x in stages
                                  if x.position > current.position and x.status == "waiting"), None)
    if t.status != "done" and t.due_date and t.due_date < today:
        out["days_overdue"] = (today - t.due_date).days
    if p is not None:
        out["project"] = {"code": p.code, "name": p.name, "type": p.type, "status": p.status, "description": (p.description or "")[:1200],
                          "due_date": _iso(p.due_date), "client": client.name if client else None,
                          "client_website": client.website if client else None}
    return out


def team_workload(ctx: ToolContext) -> dict[str, Any]:
    """Who can take work: each active person's open tasks (overdue, due this week, urgent). Names only."""
    db, today = ctx.db, ctx.today
    people = list(db.scalars(select(User).where(User.is_active.is_(True)).order_by(User.full_name)))
    open_q = select(Task.assignee_user_id, func.count()).where(Task.status.in_(OPEN_TASK_STATUSES)).group_by(Task.assignee_user_id)
    total = dict(db.execute(open_q).all())
    overdue = dict(db.execute(open_q.where(Task.due_date < today)).all())
    week = dict(db.execute(open_q.where(Task.due_date >= today, Task.due_date <= today + timedelta(days=7))).all())
    urgent = dict(db.execute(open_q.where(Task.priority.in_(("high", "urgent")))).all())
    return {
        "people": [{"name": u.full_name, "open_tasks": total.get(u.id, 0), "overdue": overdue.get(u.id, 0),
                    "due_next_7_days": week.get(u.id, 0), "high_or_urgent": urgent.get(u.id, 0)} for u in people],
        "unassigned_open_tasks": total.get(None, 0),
    }


def _days(since: datetime | None, now: datetime) -> int | None:
    return (now - since).days if since else None


def leads_pipeline(ctx: ToolContext) -> dict[str, Any]:
    """Every open lead with what sales needs to decide the next step. Never contact details."""
    db, now = ctx.db, ctx.now
    leads = list(db.scalars(select(Lead).where(Lead.stage.in_(OPEN_STAGES))
                            .order_by(Lead.next_follow_up_at.is_(None), Lead.next_follow_up_at, Lead.created_at).limit(40)))
    last = dict(db.execute(select(LeadActivity.lead_id, func.max(LeadActivity.occurred_at))
                           .where(LeadActivity.lead_id.in_([x.id for x in leads])).group_by(LeadActivity.lead_id)).all()) if leads else {}
    names = _names(db, {x.owner_user_id for x in leads})
    rows = []
    for x in leads:
        r = {"name": x.name, "stage": x.stage, "service": x.service, "source": x.source, "country": x.country,
             "estimated_value": _money(x.estimated_value), "currency": x.currency if x.estimated_value is not None else None,
             "owner": names.get(x.owner_user_id), "days_in_pipeline": _days(x.created_at, now),
             "days_since_last_contact": _days(last.get(x.id), now), "follow_up_at": _iso(x.next_follow_up_at),
             "follow_up_note": x.next_follow_up_note}
        if x.next_follow_up_at and x.next_follow_up_at < now:
            r["follow_up_overdue_days"] = (now - x.next_follow_up_at).days
        rows.append(r)
    month = now - timedelta(days=30)
    won = db.scalar(select(func.count()).select_from(Lead).where(Lead.stage == "won", Lead.updated_at >= month)) or 0
    lost = db.scalar(select(func.count()).select_from(Lead).where(Lead.stage == "lost", Lead.updated_at >= month)) or 0
    reasons = [r for (r,) in db.execute(select(Lead.lost_reason).where(Lead.stage == "lost", Lead.updated_at >= month,
                                                                     Lead.lost_reason.is_not(None)).limit(10)).all()]
    return {"open_leads": rows, "open_total": db.scalar(select(func.count()).select_from(Lead).where(Lead.stage.in_(OPEN_STAGES))) or 0,
            "won_last_30_days": won, "lost_last_30_days": lost, "lost_reasons_last_30_days": reasons,
            "no_contact_14_days": sum(1 for r in rows if (r["days_since_last_contact"] or r["days_in_pipeline"] or 0) >= 14)}


def lead_detail(ctx: ToolContext) -> dict[str, Any]:
    """One lead and its history (calls, messages, meetings, notes). Never the email, phone or contact person."""
    db, now = ctx.db, ctx.now
    x = db.get(Lead, ctx.lead_id)
    if x is None:
        raise LookupError("lead not found")
    acts = list(db.scalars(select(LeadActivity).where(LeadActivity.lead_id == x.id).order_by(LeadActivity.occurred_at.desc()).limit(20)))
    names = _names(db, {x.owner_user_id} | {a.created_by_user_id for a in acts})
    return {
        "name": x.name, "stage": x.stage, "service": x.service, "source": x.source, "country": x.country, "city": x.city,
        "website": x.website, "estimated_value": _money(x.estimated_value), "currency": x.currency if x.estimated_value is not None else None,
        "owner": names.get(x.owner_user_id), "notes": (x.notes or "")[:1500], "lost_reason": x.lost_reason,
        "days_in_pipeline": _days(x.created_at, now), "follow_up_at": _iso(x.next_follow_up_at), "follow_up_note": x.next_follow_up_note,
        "has_email": bool(x.email), "has_phone": bool(x.phone), "has_website": bool(x.website),
        "latest_research": latest_research(db, x.id),
        "history": [{"kind": a.kind, "date": _iso(a.occurred_at), "by": names.get(a.created_by_user_id), "text": a.body[:400]} for a in acts],
    }


def latest_site_audit(db: Session, project_id: uuid.UUID) -> dict[str, Any] | None:
    """The newest finished site audit of a project in short (Phase 9.4), so a plan builds on it without re-reading the site."""
    t = db.scalar(select(AgentTask).where(AgentTask.project_id == project_id, AgentTask.kind == "site_audit",
                                          AgentTask.status == "succeeded").order_by(AgentTask.started_at.desc()).limit(1))
    if t is None or not t.report:
        return None
    findings = t.report.get("findings") or []
    return {"task": t.code, "date": _iso(t.finished_at or t.started_at), "summary": t.report.get("summary"),
            "findings": [{"severity": f.get("severity"), "area": f.get("area"), "title": f.get("title")} for f in findings[:8]],
            "estimate_hours": (t.checks or {}).get("estimate_hours")}


def site_audit(ctx: ToolContext) -> dict[str, Any]:
    """The project client's public website reviewed like a visitor's browser sees it (see app/ai/siteaudit.py)."""
    p = ctx.db.get(Project, ctx.project_id)
    if p is None:
        raise LookupError("project not found")
    client = ctx.db.get(Client, p.client_id) if p.client_id else None
    if client is None or not client.website:
        return {"site": None, "note": "the project's client has no website saved"}
    return audit_site(client.website, max_pages=min(3, ctx.settings.research_max_pages), allow_private=ctx.settings.research_allow_private_hosts)


def services_catalog(ctx: ToolContext) -> dict[str, Any]:
    """PrimeBitWeb's active services and packages with their prices (Phase 10.1): the only prices a quotation may use."""
    rows = list(ctx.db.scalars(select(Service).where(Service.active.is_(True)).order_by(Service.sort_order, Service.name).limit(40)))
    return {"services": [{"code": s.code, "name": s.name, "name_ar": s.name_ar, "category": s.category, "pricing": s.pricing,
                          "prices": {p.currency: _money(p.amount) for p in s.prices}, "delivery_days": s.delivery_days,
                          "includes": list(s.includes or [])[:10], "description": (s.description or "")[:300] or None} for s in rows],
            "note": "pricing: fixed = the price; starting_from = minimum; hourly / monthly / yearly = per hour / month / year"}


def finance_overview(ctx: ToolContext) -> dict[str, Any]:
    """Money in and owed (Phase 12.5): issued invoices not fully paid, sent quotations, payments in the last 30 days,
    drafts waiting. Customer names and amounts only: never emails, phones or payment references."""
    from app.models import Invoice, Payment, Quotation

    db, today = ctx.db, ctx.today
    unpaid = list(db.scalars(select(Invoice).where(Invoice.status == "issued", Invoice.amount_paid < Invoice.total)
                             .order_by(Invoice.due_date, Invoice.number).limit(40)))

    def inv(i: Invoice) -> dict[str, Any]:
        r = {"code": i.code, "customer": i.customer_name, "title": i.title, "currency": i.currency, "total": _money(i.total),
             "paid": _money(i.amount_paid), "left": _money(i.total - i.amount_paid), "due_date": _iso(i.due_date)}
        if i.due_date and i.due_date < today:
            r["days_overdue"] = (today - i.due_date).days
        return r

    sent = list(db.scalars(select(Quotation).where(Quotation.status == "sent").order_by(Quotation.valid_until).limit(30)))
    since = today - timedelta(days=30)
    paid = db.execute(select(Invoice.currency, func.sum(Payment.amount), func.count()).join(Invoice, Payment.invoice_id == Invoice.id)
                      .where(Payment.paid_on >= since).group_by(Invoice.currency)).all()
    owed: dict[str, Decimal] = {}
    for i in unpaid:
        owed[i.currency] = owed.get(i.currency, Decimal(0)) + (i.total - i.amount_paid)
    return {
        "unpaid_invoices": [inv(i) for i in unpaid],
        "owed_total": {c: _money(v) for c, v in owed.items()},
        "overdue_count": sum(1 for i in unpaid if i.due_date and i.due_date < today),
        "sent_quotations": [{"code": q.code, "customer": q.customer_name, "title": q.title, "currency": q.currency, "total": _money(q.total),
                             "valid_until": _iso(q.valid_until), **({"expired_days_ago": (today - q.valid_until).days} if q.valid_until < today else {})}
                            for q in sent],
        "payments_last_30_days": {c: {"amount": _money(v), "count": n} for c, v, n in paid},
        "draft_invoices": db.scalar(select(func.count()).select_from(Invoice).where(Invoice.status == "draft")) or 0,
        "draft_quotations": db.scalar(select(func.count()).select_from(Quotation).where(Quotation.status == "draft")) or 0,
    }


def website_check(ctx: ToolContext) -> dict[str, Any]:
    """The public website saved on the lead: a few pages read safely (see app/ai/webcheck.py)."""
    x = ctx.db.get(Lead, ctx.lead_id)
    if x is None:
        raise LookupError("lead not found")
    if not x.website:
        return {"site": None, "note": "this lead has no website saved"}
    return check_site(x.website, max_pages=ctx.settings.research_max_pages, allow_private=ctx.settings.research_allow_private_hosts)


def latest_research(db: Session, lead_id: uuid.UUID) -> dict[str, Any] | None:
    """The newest finished Sales Researcher report on a lead, in short (Phase 9.3), so others build on it."""
    t = db.scalar(select(AgentTask).where(AgentTask.lead_id == lead_id, AgentTask.kind == "lead_research",
                                          AgentTask.status == "succeeded").order_by(AgentTask.started_at.desc()).limit(1))
    if t is None or not t.report:
        return None
    r = t.report
    return {"task": t.code, "date": _iso(t.finished_at or t.started_at), "score": (t.checks or {}).get("score"), "summary": r.get("summary"),
            "opportunities": [o.get("service") for o in (r.get("opportunities") or [])[:4]],
            "questions": (r.get("questions") or [])[:4]}


def clients_overview(ctx: ToolContext) -> dict[str, Any]:
    db = ctx.db
    since = ctx.now - timedelta(days=30)
    return {
        "total": db.scalar(select(func.count()).select_from(Client)) or 0,
        "new_last_30_days": db.scalar(select(func.count()).select_from(Client).where(Client.created_at >= since)) or 0,
        "with_active_projects": db.scalar(select(func.count(func.distinct(Project.client_id))).where(Project.status.in_(ACTIVE_PROJECT_STATUSES), Project.client_id.is_not(None))) or 0,
    }


TOOLS: list[Tool] = [
    Tool("tasks.overview", "company.read", "Open tasks: overdue, due today and in the next 7 days, unassigned urgent ones", tasks_overview),
    Tool("projects.overview", "company.read", "Active projects: status, due dates, milestones, clients", projects_overview),
    Tool("leads.overview", "company.read", "Sales pipeline: leads by stage, follow-ups due, estimated value", leads_overview),
    Tool("approvals.overview", "company.read", "Approval requests waiting for a decision; emergency stop and AI pause", approvals_overview),
    Tool("clients.overview", "company.read", "Client counts", clients_overview),
    Tool("task.detail", "company.read", "The company task being worked on: what is asked, its project, related tasks and their approved outputs, earlier versions and the CEO's notes",
         task_detail, needs_task=True, builtin=True),
    Tool("project.detail", "company.read", "One project in full: milestones and all its tasks (only for a task about a project)", project_detail, needs_project=True),
    Tool("team.workload", "company.read", "Each person's open tasks: overdue, due this week, urgent; unassigned tasks", team_workload),
    Tool("leads.pipeline", "company.read", "Every open lead: stage, value, last contact, follow-up; won and lost in 30 days", leads_pipeline),
    Tool("lead.detail", "company.read", "One lead and its history of calls, messages and meetings (only for a task about a lead)", lead_detail, needs_lead=True),
    Tool("website.check", "research.public", "The lead's public website: a few pages read safely, with sources (only for a task about a lead)",
         website_check, needs_lead=True),
    Tool("site.audit", "research.public", "The project client's public website: WordPress, plugins, security headers, speed, SEO (only for a task about a project)",
         site_audit, needs_project=True),
    Tool("services.catalog", "company.read", "PrimeBitWeb's services and packages with their prices", services_catalog),
    Tool("finance.overview", "finance.read", "Unpaid invoices (overdue first), sent quotations, payments in the last 30 days, drafts waiting", finance_overview),
    Tool("activity.recent", "audit.read", "What happened in the company in the period (from the activity log, without sign-ins)", activity_recent),
]
BY_KEY = {t.key: t for t in TOOLS}


def run_tools(ctx: ToolContext, only: set[str] | None = None) -> list[dict[str, Any]]:
    """Run every tool assigned to the agent that its permissions allow. One failing tool does not stop the others.

    only: the tools this kind of task needs (the rest are not run, so their data costs no tokens).
    A project tool runs only when the task is about a project."""
    out = []
    assigned = set(ctx.agent.tools or [])
    perms = set(ctx.agent.permissions or [])
    for tool in TOOLS:
        if ((tool.key not in assigned and not tool.builtin) or (only is not None and tool.key not in only)
                or (tool.needs_project and ctx.project_id is None) or (tool.needs_lead and ctx.lead_id is None)
                or (tool.needs_task and ctx.task_id is None)):
            continue
        entry: dict[str, Any] = {"key": tool.key, "permission": tool.permission}
        if tool.permission not in perms:
            entry.update(ok=False, permitted=False, error="not_permitted")
            out.append(entry)
            continue
        try:
            with ctx.db.begin_nested():
                entry.update(ok=True, permitted=True, data=tool.run(ctx))
        except Exception as e:  # noqa: BLE001 - recorded, the report says the data is missing
            entry.update(ok=False, permitted=True, error=type(e).__name__)
        out.append(entry)
    return out


def now_utc() -> datetime:
    return datetime.now(timezone.utc)

