"""Team leaders (Phase 12.3): each department's lead AI employee (departments.head_agent_id) follows up its work.

The follow-up uses rules, not the AI (no tokens):
- a department's tasks are those its AI employees work on, plus unassigned ones whose words point to it;
- the lead gives the department's unassigned tasks that are overdue or due within DUE_SOON_DAYS days to the right
  employee in the team (the same word rules, limited to the team; otherwise the lead takes it)   [auto_assign];
- optionally asks each newly given overdue task for an output (uses the AI, a few per department per day) [auto_start];
- and reports: overdue, waiting for the CEO's review, failed, being worked on, nobody on it.

Run on demand from the department page, or daily by the "team-leads-daily" workflow. Nothing here contacts anyone
outside; starting outputs follows the queue's rules (not during the emergency stop or while the AI is paused).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.work import available_agents, suggest_agent_key
from app.core import audit
from app.core.approvals import get_controls
from app.core.config import Settings
from app.models import Agent, Department, Task, TaskOutput, User
from app.models.tasks import OPEN_TASK_STATUSES

DUE_SOON_DAYS = 2
MAX_ASSIGN = 20
MAX_START = 3
LIST_CAP = 10


def team(db: Session, d: Department) -> tuple[Agent | None, list[Agent]]:
    """(lead, active members that can work). The lead is the department's head AI employee if active, else the first member."""
    avail = available_agents(db)
    members = sorted((a for a in avail.values() if a.department_id == d.id), key=lambda a: a.name)
    lead = next((a for a in members if a.id == d.head_agent_id), members[0] if members else None)
    return lead, members


def pick_member(task: Task, members: list[Agent], lead: Agent) -> Agent:
    """The team member whose words match the task best; when none does, the lead takes it."""
    key, _ = suggest_agent_key(task, {a.key for a in members})
    return next((a for a in members if a.key == key), lead)


def _latest(db: Session, ids: list) -> dict:
    if not ids:
        return {}
    newest = (select(TaskOutput.task_id, func.max(TaskOutput.version).label("v")).where(TaskOutput.task_id.in_(ids))
              .group_by(TaskOutput.task_id).subquery())
    return dict(db.execute(select(TaskOutput.task_id, TaskOutput.status)
                           .join(newest, (TaskOutput.task_id == newest.c.task_id) & (TaskOutput.version == newest.c.v))).all())


def _row(t: Task, agents: dict, today: date) -> dict[str, Any]:
    a = agents.get(t.assignee_agent_id)
    r = {"id": str(t.id), "code": t.code, "title": t.title, "due_date": t.due_date.isoformat() if t.due_date else None,
         "agent": {"key": a.key, "name": a.name, "name_ar": a.name_ar} if a else None}
    if t.due_date and t.due_date < today:
        r["days_overdue"] = (today - t.due_date).days
    return r


def followup(db: Session, settings: Settings, d: Department, *, apply: bool, user: User | None, today: date,
             request=None) -> dict[str, Any]:
    """One department's follow-up. apply=False only looks (for the department page)."""
    lead, members = team(db, d)
    out: dict[str, Any] = {"department": {"key": d.key, "name": d.name_en, "name_ar": d.name_ar},
                           "lead": {"id": str(lead.id), "key": lead.key, "name": lead.name, "name_ar": lead.name_ar} if lead else None,
                           "members": [{"id": str(a.id), "key": a.key, "name": a.name, "name_ar": a.name_ar} for a in members],
                           "auto_assign": d.auto_assign, "auto_start": d.auto_start,
                           "assigned": [], "started": [], "overdue": [], "waiting_review": [], "failed": [], "working": [],
                           "unassigned": []}
    if lead is None:
        return out
    member_ids = {a.id for a in members}
    agents = {a.id: a for a in members}
    open_q = select(Task).where(Task.status.in_(OPEN_TASK_STATUSES))
    mine = list(db.scalars(open_q.where(Task.assignee_agent_id.in_(member_ids)).order_by(Task.due_date.nulls_last(), Task.number)))
    # unassigned tasks whose words point to this team (same rules as the hand-out, across all active employees)
    avail = available_agents(db)
    loose = [t for t in db.scalars(open_q.where(Task.assignee_agent_id.is_(None)).order_by(Task.due_date.nulls_last(), Task.number).limit(300))
             if (k := suggest_agent_key(t, set(avail))[0]) and avail[k].department_id == d.id]

    soon = today + timedelta(days=DUE_SOON_DAYS)
    if apply and d.auto_assign:
        for t in [t for t in loose if t.due_date and t.due_date <= soon][:MAX_ASSIGN]:
            a = pick_member(t, members, lead)
            t.assignee_agent_id = a.id
            audit.record(db, "task.agent_assigned", request=request, actor_type="agent", actor_label=lead.name, entity_type="task",
                         entity_id=t.id, details={"code": t.code, "before": None, "agent": a.key, "by_team_lead": lead.key,
                                                  "department": d.key})
            out["assigned"].append(_row(t, agents, today))
            mine.append(t)
        db.flush()
        loose = [t for t in loose if t.assignee_agent_id is None]

    latest = _latest(db, [t.id for t in mine])
    if apply and d.auto_start and settings.ai_provider != "none" and user is not None:
        c = get_controls(db)
        if not (c.emergency_stop or c.ai_paused):
            from app.api.v1.task_outputs import queue_output

            fresh = [t for t in mine if t.id not in latest and t.due_date and t.due_date < today][:MAX_START]
            for t in fresh:
                queue_output(db, t, agents[t.assignee_agent_id], user, None, request)
                latest[t.id] = "queued"
                out["started"].append(_row(t, agents, today))

    for t in mine:
        st = latest.get(t.id)
        row = _row(t, agents, today)
        if st == "ready":
            out["waiting_review"].append(row)
        elif st == "failed":
            out["failed"].append(row)
        elif st in ("queued", "running"):
            out["working"].append(row)
        if t.due_date and t.due_date < today:
            out["overdue"].append(row)
    out["unassigned"] = [_row(t, agents, today) for t in loose]
    for k in ("overdue", "waiting_review", "failed", "working", "unassigned"):
        out[f"{k}_count"] = len(out[k])
        out[k] = out[k][:LIST_CAP]
    out["attention"] = bool(out["overdue_count"] or out["waiting_review_count"] or out["failed_count"] or out["assigned"] or out["started"])
    return out


def _lines(r: dict[str, Any], lang: str) -> list[str]:
    ar = lang == "ar"
    name = (r["lead"]["name_ar"] if ar and r["lead"].get("name_ar") else r["lead"]["name"]) if r["lead"] else ""
    dept = r["department"]["name_ar"] if ar else r["department"]["name"]
    parts = []
    if r["assigned"]:
        parts.append(f"وزّع {len(r['assigned'])} مهام على الفريق" if ar else f"handed {len(r['assigned'])} task(s) to the team")
    if r["started"]:
        parts.append(f"بدأ الشغل في {len(r['started'])}" if ar else f"started work on {len(r['started'])}")
    if r["waiting_review_count"]:
        parts.append(f"{r['waiting_review_count']} مستنية مراجعتك" if ar else f"{r['waiting_review_count']} waiting for your review")
    if r["overdue_count"]:
        parts.append(f"{r['overdue_count']} متأخرة" if ar else f"{r['overdue_count']} overdue")
    if r["failed_count"]:
        parts.append(f"{r['failed_count']} فشلت ومحتاجة تتطلب تاني" if ar else f"{r['failed_count']} failed and need asking again")
    if r["unassigned_count"]:
        parts.append(f"{r['unassigned_count']} من غير موظف" if ar else f"{r['unassigned_count']} with nobody on them")
    if not parts:
        return []
    codes = [x["code"] for x in (r["waiting_review"] + r["overdue"])[:5]]
    tail = f" ({'، '.join(dict.fromkeys(codes)) if ar else ', '.join(dict.fromkeys(codes))})" if codes else ""
    return [f"• {dept} — {name}: {'، '.join(parts) if ar else ', '.join(parts)}{tail}"]


def run_all(db: Session, settings: Settings, *, user: User | None, now: datetime, apply: bool = True) -> dict[str, Any]:
    """Every active department that has AI employees. Returns per-department results and one short report."""
    today = now.astimezone(settings.company_tz).date()
    results = []
    for d in db.scalars(select(Department).where(Department.is_active.is_(True)).order_by(Department.sort_order, Department.key)):
        r = followup(db, settings, d, apply=apply, user=user, today=today)
        if r["lead"] is not None:
            results.append(r)
    en = [x for r in results for x in _lines(r, "en")]
    ar = [x for r in results for x in _lines(r, "ar")]
    return {"departments": results, "attention": any(r["attention"] for r in results),
            "assigned": sum(len(r["assigned"]) for r in results), "started": sum(len(r["started"]) for r in results),
            "report_en": "\n".join(en) or "All teams are on track.", "report_ar": "\n".join(ar) or "كل الفرق ماشية تمام."}
