"""Tasks and memory of AI employees (Phase 7; Project Manager tasks and plans: Phase 9).

Runtime info: agents.read · Give a task, read tasks and memory: agents.run · Add or remove memory
notes: agents.manage · Add a Project Manager's plan to the project: agents.run + projects.manage +
tasks.manage. A task given here runs while the request waits; workflows run them in the background.
"""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.policy import TOOLS
from app.ai.runtime import PROFILES, RUNTIMES, AgentRunError, run_task
from app.api.v1.agents import get_or_404, problem
from app.api.v1.clients import UserRef, user_ref
from app.core import audit
from app.core.config import Settings
from app.core.deps import AuthContext, get_db, require_permission
from app.api.v1.tasks import notify_assigned, snapshot
from app.models import AgentMemory, AgentTask, AIRun, ApprovalRequest, Lead, Project, ProjectMilestone, Task, User

router = APIRouter(prefix="/agents", tags=["agent tasks"])
READ = require_permission("agents.read")
RUN = require_permission("agents.run")
MANAGE = require_permission("agents.manage")
NOTE_MAX = 50


def app_settings(request: Request) -> Settings:
    return request.app.state.settings


# ---------- schemas ----------

class ToolState(BaseModel):
    key: str
    permission: str
    assigned: bool
    permitted: bool


class Metrics(BaseModel):
    tasks_30d: int
    succeeded_30d: int
    failed_30d: int
    avg_latency_ms: int | None
    tokens_30d: int
    last_task_at: datetime | None


class Runtime(BaseModel):
    available: bool
    provider_configured: bool
    model: str | None
    model_source: Literal["agent", "company", "none"]
    kinds: list[str]
    project_kinds: list[str]          # kinds that can be about one project
    needs_project: list[str]          # kinds that must be
    lead_kinds: list[str]             # kinds that can be about one lead
    needs_lead: list[str]
    needs_text: list[str]             # kinds (besides question) that need written input, e.g. the requirement of a plan
    tools: list[ToolState]
    memory_enabled: bool
    metrics: Metrics


class TaskBody(BaseModel):
    kind: Literal["daily_brief", "weekly_report", "question", "project_review", "project_plan", "pipeline_review", "lead_strategy", "lead_research", "site_audit", "implementation_plan"]
    question: str | None = Field(None, max_length=2000)
    project_id: uuid.UUID | None = None
    lead_id: uuid.UUID | None = None

    @field_validator("question", mode="before")
    @classmethod
    def _q(cls, v: Any) -> Any:
        return v.strip() if isinstance(v, str) else v


class TaskItem(BaseModel):
    id: str
    code: str
    kind: str
    input_text: str | None
    status: str
    error_code: str | None
    error_message: str | None
    requested_by: UserRef | None
    started_at: datetime
    finished_at: datetime | None
    model_used: str | None
    total_tokens: int | None
    latency_ms: int | None
    summary: str | None
    approvals: int
    unknown_refs: int
    project: dict[str, str] | None = None     # {id, code, name} of the project a task is about
    lead: dict[str, str] | None = None        # {id, name} of the lead a task is about


class ApplyPlanBody(BaseModel):
    milestones: list[int] = Field(min_length=1, max_length=8, description="Which milestones of the plan to add (0-based)")


class ApprovalRef(BaseModel):
    id: str
    code: str
    title: str
    action: str
    status: str


class TaskDetail(TaskItem):
    report: dict[str, Any] | None
    checks: dict[str, Any]
    tools: list[dict[str, Any]]
    approval_requests: list[ApprovalRef]
    ai_run_id: str | None
    attempts: int | None


class TaskPage(BaseModel):
    items: list[TaskItem]
    total: int
    limit: int
    offset: int


class MemoryItem(BaseModel):
    id: str
    kind: str
    content: str
    task_id: str | None
    created_by: UserRef | None
    created_at: datetime
    expires_at: datetime | None


class MemoryView(BaseModel):
    enabled: bool
    recent_reports: int
    notes: list[MemoryItem]
    reports: list[MemoryItem]


class NoteBody(BaseModel):
    content: str = Field(min_length=1, max_length=1000)

    @field_validator("content", mode="before")
    @classmethod
    def _c(cls, v: Any) -> Any:
        return v.strip() if isinstance(v, str) else v


# ---------- helpers ----------

def _users(db: Session, ids: set) -> dict:
    ids = {i for i in ids if i}
    return {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}


def task_item(t: AgentTask, users: dict, projects: dict | None = None, leads: dict | None = None) -> dict[str, Any]:
    checks = t.checks or {}
    p = (projects or {}).get(t.project_id) if t.project_id else None
    ld = (leads or {}).get(t.lead_id) if t.lead_id else None
    return dict(
        id=str(t.id), code=t.code, kind=t.kind, input_text=t.input_text, status=t.status, error_code=t.error_code,
        error_message=t.error_message, requested_by=user_ref(users.get(t.requested_by_user_id)) if t.requested_by_user_id else None,
        started_at=t.started_at, finished_at=t.finished_at, model_used=t.model_used, total_tokens=t.total_tokens,
        latency_ms=t.latency_ms, summary=(t.report or {}).get("summary"), approvals=len(t.approval_ids or []),
        unknown_refs=len(checks.get("unknown_refs", [])),
        project={"id": str(p.id), "code": p.code, "name": p.name} if p else None,
        lead={"id": str(ld.id), "name": ld.name} if ld else None,
    )


def _leads(db: Session, ids: set) -> dict:
    ids = {i for i in ids if i}
    return {x.id: x for x in db.scalars(select(Lead).where(Lead.id.in_(ids)))} if ids else {}


def _projects(db: Session, ids: set) -> dict:
    ids = {i for i in ids if i}
    return {p.id: p for p in db.scalars(select(Project).where(Project.id.in_(ids)))} if ids else {}


def task_detail(db: Session, t: AgentTask) -> dict[str, Any]:
    users = _users(db, {t.requested_by_user_id})
    ids = [uuid.UUID(x) for x in (t.approval_ids or [])]
    approvals = list(db.scalars(select(ApprovalRequest).where(ApprovalRequest.id.in_(ids)))) if ids else []
    run = db.get(AIRun, t.ai_run_id) if t.ai_run_id else None
    return {**task_item(t, users, _projects(db, {t.project_id}), _leads(db, {t.lead_id})), "report": t.report, "checks": t.checks or {}, "tools": t.tools or [],
            "approval_requests": [dict(id=str(a.id), code=a.code, title=a.title, action=a.action, status=a.status) for a in approvals],
            "ai_run_id": str(t.ai_run_id) if t.ai_run_id else None, "attempts": run.attempts if run else None}


def memory_item(m: AgentMemory, users: dict) -> dict[str, Any]:
    return dict(id=str(m.id), kind=m.kind, content=m.content, task_id=str(m.task_id) if m.task_id else None,
                created_by=user_ref(users.get(m.created_by_user_id)) if m.created_by_user_id else None,
                created_at=m.created_at, expires_at=m.expires_at)


def own_task(db: Session, agent_id: uuid.UUID, task_id: str) -> AgentTask:
    try:
        tid = uuid.UUID(task_id)
    except ValueError:
        raise problem(404, "not_found", "Task not found") from None
    t = db.scalar(select(AgentTask).where(AgentTask.id == tid, AgentTask.agent_id == agent_id))
    if t is None:
        raise problem(404, "not_found", "Task not found")
    return t


# ---------- endpoints ----------

@router.get("/{key}/runtime", response_model=Runtime, summary="Can this AI employee work, with which model and tools; 30-day metrics")
def runtime(key: str, _: AuthContext = Depends(READ), db: Session = Depends(get_db), s: Settings = Depends(app_settings)) -> dict:
    a = get_or_404(db, key)
    since = datetime.now(timezone.utc) - timedelta(days=30)
    rows = db.execute(select(AgentTask.status, func.count(), func.avg(AgentTask.latency_ms), func.coalesce(func.sum(AgentTask.total_tokens), 0))
                      .where(AgentTask.agent_id == a.id, AgentTask.started_at >= since).group_by(AgentTask.status)).all()
    by = {r[0]: r for r in rows}
    ok = by.get("succeeded")
    last = db.scalar(select(func.max(AgentTask.started_at)).where(AgentTask.agent_id == a.id))
    configured = s.ai_provider != "none"
    model = a.model_name or (s.ai_model_effective if configured else None)
    perms, assigned = set(a.permissions or []), set(a.tools or [])
    return {
        "available": a.key in RUNTIMES,
        "provider_configured": configured,
        "model": model,
        "model_source": "agent" if a.model_name else ("company" if model else "none"),
        "kinds": PROFILES[a.key].kinds if a.key in RUNTIMES else [],
        "project_kinds": list(PROFILES[a.key].project_kinds) if a.key in RUNTIMES else [],
        "needs_project": list(PROFILES[a.key].needs_project) if a.key in RUNTIMES else [],
        "lead_kinds": list(PROFILES[a.key].lead_kinds) if a.key in RUNTIMES else [],
        "needs_lead": list(PROFILES[a.key].needs_lead) if a.key in RUNTIMES else [],
        "needs_text": list(PROFILES[a.key].needs_text) if a.key in RUNTIMES else [],
        "tools": [{"key": t["key"], "permission": t["permission"], "assigned": t["key"] in assigned, "permitted": t["permission"] in perms} for t in TOOLS],
        "memory_enabled": bool((a.memory_config or {}).get("enabled")),
        "metrics": {
            "tasks_30d": sum(r[1] for r in rows), "succeeded_30d": ok[1] if ok else 0, "failed_30d": by["failed"][1] if "failed" in by else 0,
            "avg_latency_ms": int(ok[2]) if ok and ok[2] is not None else None, "tokens_30d": int(sum(r[3] for r in rows)), "last_task_at": last,
        },
    }


@router.get("/{key}/tasks", response_model=TaskPage, summary="Tasks given to this AI employee, newest first")
def list_tasks(key: str, limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
               _: AuthContext = Depends(RUN), db: Session = Depends(get_db)) -> dict:
    a = get_or_404(db, key)
    q = select(AgentTask).where(AgentTask.agent_id == a.id)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = list(db.scalars(q.order_by(AgentTask.started_at.desc(), AgentTask.number.desc()).limit(limit).offset(offset)))
    users = _users(db, {t.requested_by_user_id for t in rows})
    projects = _projects(db, {t.project_id for t in rows})
    leads = _leads(db, {t.lead_id for t in rows})
    return {"items": [task_item(t, users, projects, leads) for t in rows], "total": total, "limit": limit, "offset": offset}


@router.post("/{key}/tasks", response_model=TaskDetail, status_code=201,
             summary="Give a task and wait for the result (a failed task is returned with status failed)")
def give_task(key: str, body: TaskBody, request: Request, auth: AuthContext = Depends(RUN), db: Session = Depends(get_db),
              s: Settings = Depends(app_settings)) -> dict:
    a = get_or_404(db, key)
    text_kinds = ("question", *(PROFILES[a.key].needs_text if a.key in RUNTIMES else ()))
    if body.kind in text_kinds and not (body.question or "").strip():
        raise problem(422, "question_required", "Write the question" if body.kind == "question" else "Write what is needed", "question")
    project = None
    if body.project_id is not None:
        project = db.get(Project, body.project_id)
        if project is None:
            raise problem(422, "invalid_project", "Project not found", "project_id")
    lead = None
    if body.lead_id is not None:
        lead = db.get(Lead, body.lead_id)
        if lead is None:
            raise problem(422, "invalid_lead", "Lead not found", "lead_id")
    try:
        t = run_task(db, a, kind=body.kind, question=body.question if body.kind in text_kinds else None, user=auth.user, settings=s,
                     request=request, project=project, lead=lead)
    except AgentRunError as e:
        raise problem(e.status, e.code, e.message) from None
    return task_detail(db, t)


@router.post("/{key}/tasks/{task_id}/apply-plan", response_model=TaskDetail,
             summary="Add the chosen milestones of a Project Manager's plan, with their tasks, to the project (once)")
def apply_plan(key: str, task_id: str, body: ApplyPlanBody, request: Request, auth: AuthContext = Depends(RUN),
               db: Session = Depends(get_db), s: Settings = Depends(app_settings)) -> dict:
    a = get_or_404(db, key)
    for perm in ("projects.manage", "tasks.manage"):
        if not auth.can(perm):
            raise problem(403, "permission_denied", f"Adding a plan to a project needs {perm}")
    t = db.scalar(select(AgentTask).where(AgentTask.id == own_task(db, a.id, task_id).id).with_for_update())
    plan = (t.report or {}).get("plan") or []
    if t.kind != "project_plan" or t.status != "succeeded" or not plan:
        raise problem(409, "no_plan", "This task has no plan to add")
    if (t.checks or {}).get("applied"):
        raise problem(409, "plan_already_applied", "This plan was already added to the project")
    project = db.get(Project, t.project_id) if t.project_id else None
    if project is None:
        raise problem(409, "plan_project_missing", "The project of this plan no longer exists")
    chosen = sorted(set(body.milestones))
    if any(i < 0 or i >= len(plan) for i in chosen):
        raise problem(422, "invalid_milestone", "Choose milestones from the plan", "milestones")

    def day(v: str | None):
        try:
            return datetime.fromisoformat(v).date() if v else None
        except ValueError:
            return None

    # owners are matched to active people by exact name; anyone else is left unassigned
    people = {u.full_name.strip().casefold(): u for u in db.scalars(select(User).where(User.is_active.is_(True)))}
    last = db.scalar(select(func.max(ProjectMilestone.position)).where(ProjectMilestone.project_id == project.id))
    position = (last + 1) if last is not None else 0
    added_milestones, added_tasks = [], []
    for i in chosen:
        m = plan[i]
        milestone = ProjectMilestone(project_id=project.id, title=str(m.get("title"))[:200], due_date=day(m.get("due")), position=position)
        db.add(milestone)
        db.flush()
        position += 1
        added_milestones.append(str(m.get("title"))[:200])
        for pt in m.get("tasks") or []:
            owner = people.get(str(pt.get("owner") or "").strip().casefold())
            desc = "\n\n".join(x for x in (pt.get("acceptance"), f"Milestone: {m.get('title')} · from {t.code} ({a.name})") if x)
            task = Task(title=str(pt.get("title"))[:200], description=desc[:5000], project_id=project.id,
                        assignee_user_id=owner.id if owner else None, status="todo", priority=pt.get("priority") or "normal",
                        due_date=day(pt.get("due")), created_by_user_id=auth.user.id, milestone_id=milestone.id)
            db.add(task)
            db.flush()
            db.refresh(task)
            audit.record(db, "task.created", request=request, user=auth.user, entity_type="task", entity_id=task.id, details=snapshot(task))
            notify_assigned(db, task, auth.user)
            added_tasks.append(task.code)
    applied = {"at": datetime.now(timezone.utc).isoformat(), "by": auth.user.full_name, "milestones": added_milestones, "tasks": added_tasks}
    t.checks = {**(t.checks or {}), "applied": applied}
    audit.record(db, "agent.plan_applied", request=request, user=auth.user, entity_type="project", entity_id=project.id,
                 details={"task": t.code, "agent": a.key, "project": project.code, **{k: v for k, v in applied.items() if k != "by"}})
    db.commit()
    return task_detail(db, t)


@router.get("/{key}/tasks/{task_id}", response_model=TaskDetail, summary="One task: report, checks, tool data, approvals")
def get_task(key: str, task_id: str, _: AuthContext = Depends(RUN), db: Session = Depends(get_db)) -> dict:
    a = get_or_404(db, key)
    return task_detail(db, own_task(db, a.id, task_id))


@router.get("/{key}/memory", response_model=MemoryView, summary="What this AI employee remembers")
def get_memory(key: str, _: AuthContext = Depends(RUN), db: Session = Depends(get_db)) -> dict:
    a = get_or_404(db, key)
    rows = list(db.scalars(select(AgentMemory).where(AgentMemory.agent_id == a.id).order_by(AgentMemory.created_at.desc())))
    users = _users(db, {m.created_by_user_id for m in rows})
    cfg = a.memory_config or {}
    now = datetime.now(timezone.utc)
    return {"enabled": bool(cfg.get("enabled")), "recent_reports": int(cfg.get("recent_reports", 3) or 0),
            "notes": [memory_item(m, users) for m in rows if m.kind == "note"],
            "reports": [memory_item(m, users) for m in rows if m.kind == "report" and (m.expires_at is None or m.expires_at > now)]}


@router.post("/{key}/memory", response_model=MemoryItem, status_code=201, summary="Add a note the AI employee will read before every task")
def add_note(key: str, body: NoteBody, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    a = get_or_404(db, key)
    if not body.content:
        raise problem(422, "required", "Write the note", "content")
    count = db.scalar(select(func.count()).select_from(AgentMemory).where(AgentMemory.agent_id == a.id, AgentMemory.kind == "note")) or 0
    if count >= NOTE_MAX:
        raise problem(409, "memory_full", f"At most {NOTE_MAX} notes; delete one first", "content")
    m = AgentMemory(agent_id=a.id, kind="note", content=body.content, created_by_user_id=auth.user.id)
    db.add(m)
    db.flush()
    audit.record(db, "agent.memory_added", request=request, user=auth.user, entity_type="agent", entity_id=a.id,
                 details={"key": a.key, "content": body.content[:200]})
    db.commit()
    db.refresh(m)
    return memory_item(m, {auth.user.id: auth.user})


@router.delete("/{key}/memory/{memory_id}", status_code=204, summary="Forget a note or a report summary")
def delete_memory(key: str, memory_id: str, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> Response:
    a = get_or_404(db, key)
    try:
        mid = uuid.UUID(memory_id)
    except ValueError:
        raise problem(404, "not_found", "Memory not found") from None
    m = db.scalar(select(AgentMemory).where(AgentMemory.id == mid, AgentMemory.agent_id == a.id))
    if m is None:
        raise problem(404, "not_found", "Memory not found")
    audit.record(db, "agent.memory_deleted", request=request, user=auth.user, entity_type="agent", entity_id=a.id,
                 details={"key": a.key, "kind": m.kind, "content": m.content[:200]})
    db.delete(m)
    db.commit()
    return Response(status_code=204)
