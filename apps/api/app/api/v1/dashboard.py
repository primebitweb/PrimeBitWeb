"""Executive dashboard summary built only from real database data.

Each block is included only if the signed-in user has the matching read permission;
otherwise it is null (the UI hides it). Modules that do not exist yet (finance, …) are not reported here at all.
"""

from datetime import datetime, timedelta
from typing import Any

from fastapi.encoders import jsonable_encoder
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.notify import run_reminders
from app.core.deps import AuthContext, get_auth, get_db, utcnow
from app.models import Agent, AgentTask, AuditLog, Client, Department, Notification, User, UserSession

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


class DepartmentItem(BaseModel):
    key: str
    name_en: str
    name_ar: str
    is_active: bool
    agent_count: int


class AgentItem(BaseModel):
    key: str
    name: str
    name_ar: str | None
    job_title: str
    job_title_ar: str | None
    department_key: str
    avatar_initials: str
    status: str
    model_configured: bool


class AgentsBlock(BaseModel):
    total: int
    by_status: dict[str, int]
    items: list[AgentItem]


class ClientsBlock(BaseModel):
    total: int
    by_status: dict[str, int]
    new_last_30_days: int


class LeadsBlock(BaseModel):
    open: int
    open_value: dict[str, str]
    follow_ups_overdue: int
    follow_ups_today: int
    due: list[dict]


class ProjectsBlock(BaseModel):
    active: int
    by_status: dict[str, int]
    overdue: int
    due_this_week: int
    due_soon: list[dict]


class MyTasksBlock(BaseModel):
    open: int
    overdue: int
    due_today: int
    next: list[dict]


class ApprovalsBlock(BaseModel):
    pending: int
    high_risk: int
    expiring_24h: int
    next: list[dict]


class UsersBlock(BaseModel):
    total: int
    active: int


class SecurityBlock(BaseModel):
    period_days: int
    sign_ins: int
    failed_sign_ins: int
    access_denied: int
    locked_accounts_now: int
    active_sessions: int


class ActivityItem(BaseModel):
    id: str
    occurred_at: datetime
    actor_label: str | None
    actor_type: str
    action: str
    details: dict[str, Any]


class BriefBlock(BaseModel):
    """The Executive Assistant's latest finished brief or report (Phase 7)."""

    agent_key: str
    agent_name: str
    agent_name_ar: str | None
    status: str
    latest: dict[str, Any] | None


class DashboardSummary(BaseModel):
    generated_at: datetime
    unread_notifications: int
    departments: list[DepartmentItem] | None
    agents: AgentsBlock | None
    clients: ClientsBlock | None
    leads: LeadsBlock | None
    projects: ProjectsBlock | None
    my_tasks: MyTasksBlock | None
    approvals: ApprovalsBlock | None
    users: UsersBlock | None
    security: SecurityBlock | None
    recent_activity: list[ActivityItem] | None
    brief: BriefBlock | None = None


@router.get("/summary", response_model=DashboardSummary, summary="Dashboard data for the signed-in user")
def summary(auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> DashboardSummary:
    now = utcnow()
    if auth.can("notifications.read"):
        run_reminders(db, auth.user)
        db.commit()
    unread = db.scalar(
        select(func.count()).select_from(Notification).where(Notification.user_id == auth.user.id, Notification.read_at.is_(None))
    ) or 0

    departments = None
    if auth.can("departments.read"):
        counts = dict(db.execute(select(Agent.department_id, func.count()).group_by(Agent.department_id)).all())
        departments = [
            DepartmentItem(key=d.key, name_en=d.name_en, name_ar=d.name_ar, is_active=d.is_active, agent_count=counts.get(d.id, 0))
            for d in db.scalars(select(Department).order_by(Department.sort_order, Department.name_en))
        ]

    agents = None
    if auth.can("agents.read"):
        rows = db.execute(select(Agent, Department.key).join(Department, Agent.department_id == Department.id).order_by(Department.sort_order, Agent.name)).all()
        by_status: dict[str, int] = {}
        items = []
        for a, dept_key in rows:
            by_status[a.status] = by_status.get(a.status, 0) + 1
            items.append(
                AgentItem(
                    key=a.key, name=a.name, name_ar=a.name_ar, job_title=a.job_title, job_title_ar=a.job_title_ar,
                    department_key=dept_key, avatar_initials=a.avatar_initials, status=a.status,
                    model_configured=bool(a.model_provider and a.model_name),
                )
            )
        agents = AgentsBlock(total=len(items), by_status=by_status, items=items)

    clients = None
    if auth.can("clients.read"):
        by = dict(db.execute(select(Client.status, func.count()).group_by(Client.status)).all())
        clients = ClientsBlock(
            total=sum(by.values()),
            by_status=by,
            new_last_30_days=db.scalar(select(func.count()).select_from(Client).where(Client.created_at >= now - timedelta(days=30))) or 0,
        )

    leads = None
    if auth.can("leads.read"):
        from app.api.v1.leads import pipeline_summary

        p = pipeline_summary(db)
        leads = LeadsBlock(open=p["open"], open_value=p["open_value"], follow_ups_overdue=p["follow_ups_overdue"],
                           follow_ups_today=p["follow_ups_today"], due=p["due"])

    projects = None
    if auth.can("projects.read"):
        from app.api.v1.projects import summary_data

        ps = summary_data(db)
        projects = ProjectsBlock(active=ps["active"], by_status=ps["by_status"], overdue=ps["overdue"],
                                 due_this_week=ps["due_this_week"], due_soon=[jsonable_encoder(x) for x in ps["due_soon"]])

    my_tasks = None
    if auth.can("tasks.read"):
        from app.api.v1.tasks import summary_data as task_summary

        ts = task_summary(db, auth.user.id)
        my_tasks = MyTasksBlock(open=ts["open"], overdue=ts["overdue"], due_today=ts["due_today"], next=[jsonable_encoder(x) for x in ts["next"]])

    approvals = None
    if auth.can("approvals.read"):
        from app.api.v1.approvals import summary_data as approvals_summary
        from app.core.approvals import expire_due

        if expire_due(db):
            db.commit()
        ap = approvals_summary(db)
        approvals = ApprovalsBlock(pending=ap["pending"], high_risk=ap["high_risk"], expiring_24h=ap["expiring_24h"],
                                   next=[jsonable_encoder(x) for x in ap["next"]])

    users = None
    if auth.can("users.read"):
        total, active = db.execute(select(func.count(), func.count().filter(User.is_active))).one()
        users = UsersBlock(total=total, active=active)

    security = None
    activity = None
    if auth.can("audit.read"):
        since = now - timedelta(days=7)

        def count(action: str) -> int:
            return db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == action, AuditLog.occurred_at >= since)) or 0

        security = SecurityBlock(
            period_days=7,
            sign_ins=count("auth.login"),
            failed_sign_ins=count("auth.login_failed"),
            access_denied=count("auth.permission_denied"),
            locked_accounts_now=db.scalar(select(func.count()).select_from(User).where(User.locked_until > now)) or 0,
            active_sessions=db.scalar(
                select(func.count()).select_from(UserSession).where(UserSession.revoked_at.is_(None), UserSession.expires_at > now)
            ) or 0,
        )
        activity = [
            ActivityItem(id=str(e.id), occurred_at=e.occurred_at, actor_label=e.actor_label, actor_type=e.actor_type, action=e.action, details=e.details)
            for e in db.scalars(select(AuditLog).order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc()).limit(8))
        ]

    brief = None
    if auth.can("agents.run"):
        ea = db.scalar(select(Agent).where(Agent.key == "executive-assistant"))
        if ea is not None:
            t = db.scalar(select(AgentTask).where(AgentTask.agent_id == ea.id, AgentTask.status == "succeeded",
                                                  AgentTask.kind.in_(("daily_brief", "weekly_report")))
                          .order_by(AgentTask.finished_at.desc()).limit(1))
            latest = None
            if t is not None:
                r = t.report or {}
                latest = {"id": str(t.id), "code": t.code, "kind": t.kind, "finished_at": t.finished_at, "summary": r.get("summary"),
                          "priorities": (r.get("priorities") or [])[:3], "escalations": len(r.get("escalations") or []),
                          "unknown_refs": len((t.checks or {}).get("unknown_refs", []))}
            brief = BriefBlock(agent_key=ea.key, agent_name=ea.name, agent_name_ar=ea.name_ar, status=ea.status, latest=jsonable_encoder(latest))

    return DashboardSummary(
        generated_at=now,
        unread_notifications=unread,
        departments=departments,
        agents=agents,
        clients=clients,
        leads=leads,
        projects=projects,
        my_tasks=my_tasks,
        approvals=approvals,
        users=users,
        security=security,
        recent_activity=activity,
        brief=brief,
    )
