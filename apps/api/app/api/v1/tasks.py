"""Tasks and subtasks: list (incl. "my tasks"), summary, detail, create, update, delete.

Read: tasks.read · Change: tasks.manage. One level of subtasks; a subtask always follows its
parent's project. "Today" / "overdue" use the company time zone.
"""

import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.api.v1.clients import NOTES_PREVIEW, UserRef, problem, user_ref
from app.api.v1.projects import company_today
from app.core import audit
from app.core.notify import notify
from app.core.deps import AuthContext, get_db, require_permission
from app.core.project_sync import after_task_change, task_state
from app.models import OPEN_TASK_STATUSES, Agent, Project, ProjectMilestone, Task, TaskOutput, User

router = APIRouter(prefix="/tasks", tags=["tasks"])

READ = require_permission("tasks.read")
MANAGE = require_permission("tasks.manage")

Status = Literal["todo", "in_progress", "review", "done"]
Priority = Literal["low", "normal", "high", "urgent"]
MAX_SUBTASKS = 50


# ---------- schemas ----------

class Ref(BaseModel):
    id: str
    name: str


class TaskRef(BaseModel):
    id: str
    code: str
    title: str


class AgentRef(BaseModel):
    id: str
    name: str
    name_ar: str | None


class TaskItem(BaseModel):
    id: str
    code: str
    title: str
    project: Ref | None
    parent: TaskRef | None
    assignee: UserRef | None
    status: str
    priority: str
    due_date: date | None
    overdue: bool
    subtasks_total: int
    subtasks_done: int
    updated_at: datetime
    # Phase 12.1: the AI employee working on it and where its latest output stands
    ai_agent: AgentRef | None = None
    ai_output: str | None = None     # queued | running | ready | failed | approved | changes_requested | rejected
    milestone: Ref | None = None     # Phase 12.2
    stage: dict | None = None        # Phase 12.4: the stage the task is at {number, of, title, title_ar, department}


class SubtaskItem(BaseModel):
    id: str
    code: str
    title: str
    status: str
    assignee: UserRef | None
    due_date: date | None
    overdue: bool


class TaskDetail(TaskItem):
    description: str | None
    completed_at: datetime | None
    created_by: UserRef | None
    created_at: datetime
    subtasks: list[SubtaskItem]


class TaskPage(BaseModel):
    items: list[TaskItem]
    total: int
    limit: int
    offset: int


def _clean_title(v: Any) -> Any:
    return " ".join(v.split()) if isinstance(v, str) else v


def _clean_text(v: Any) -> Any:
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(None, max_length=5000)
    project_id: uuid.UUID | None = None
    parent_task_id: uuid.UUID | None = None
    assignee_user_id: uuid.UUID | None = None
    status: Status = "todo"
    priority: Priority = "normal"
    due_date: date | None = None
    milestone_id: uuid.UUID | None = None   # Phase 12.2: one of the project's milestones

    _t = field_validator("title", mode="before")(lambda cls, v: _clean_title(v))
    _d = field_validator("description", mode="before")(lambda cls, v: _clean_text(v))


class TaskUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    description: str | None = Field(None, max_length=5000)
    project_id: uuid.UUID | None = None
    assignee_user_id: uuid.UUID | None = None
    status: Status | None = None
    priority: Priority | None = None
    due_date: date | None = None
    milestone_id: uuid.UUID | None = None

    _t = field_validator("title", mode="before")(lambda cls, v: _clean_title(v))
    _d = field_validator("description", mode="before")(lambda cls, v: _clean_text(v))


# ---------- helpers ----------

def is_overdue(t: Task, today: date) -> bool:
    return bool(t.due_date and t.due_date < today and t.status != "done")


def lookups(db: Session, tasks: list[Task]) -> dict[str, dict]:
    uids = {x for t in tasks for x in (t.assignee_user_id, t.created_by_user_id) if x}
    pids = {t.project_id for t in tasks if t.project_id}
    parents = {t.parent_task_id for t in tasks if t.parent_task_id}
    aids = {t.assignee_agent_id for t in tasks if t.assignee_agent_id}
    mids = {t.milestone_id for t in tasks if t.milestone_id}
    newest = (select(TaskOutput.task_id, func.max(TaskOutput.version).label("v")).where(TaskOutput.task_id.in_([t.id for t in tasks]))
              .group_by(TaskOutput.task_id).subquery()) if tasks else None
    latest = (select(TaskOutput.task_id, TaskOutput.status)
              .join(newest, (TaskOutput.task_id == newest.c.task_id) & (TaskOutput.version == newest.c.v))) if tasks else None
    from app.core.stages import briefs

    return {
        "stages": briefs(db, [t.id for t in tasks]),
        "agents": {a.id: a for a in db.scalars(select(Agent).where(Agent.id.in_(aids)))} if aids else {},
        "milestones": {m.id: m for m in db.scalars(select(ProjectMilestone).where(ProjectMilestone.id.in_(mids)))} if mids else {},
        "outputs": dict(db.execute(latest).all()) if latest is not None else {},
        "users": {u.id: u for u in db.scalars(select(User).where(User.id.in_(uids)))} if uids else {},
        "projects": {p.id: p for p in db.scalars(select(Project).where(Project.id.in_(pids)))} if pids else {},
        "parents": {p.id: p for p in db.scalars(select(Task).where(Task.id.in_(parents)))} if parents else {},
        "counts": dict(
            (pid, (total, done))
            for pid, total, done in db.execute(
                select(Task.parent_task_id, func.count(), func.count().filter(Task.status == "done"))
                .where(Task.parent_task_id.in_([t.id for t in tasks]))
                .group_by(Task.parent_task_id)
            ).all()
        ) if tasks else {},
    }


def item(t: Task, lk: dict, today: date) -> dict[str, Any]:
    project = lk["projects"].get(t.project_id) if t.project_id else None
    parent = lk["parents"].get(t.parent_task_id) if t.parent_task_id else None
    total, done = lk["counts"].get(t.id, (0, 0))
    return dict(
        id=str(t.id), code=t.code, title=t.title,
        project=Ref(id=str(project.id), name=project.name) if project else None,
        parent=TaskRef(id=str(parent.id), code=parent.code, title=parent.title) if parent else None,
        assignee=user_ref(lk["users"].get(t.assignee_user_id)) if t.assignee_user_id else None,
        status=t.status, priority=t.priority, due_date=t.due_date, overdue=is_overdue(t, today),
        subtasks_total=total, subtasks_done=done, updated_at=t.updated_at,
        ai_agent=AgentRef(id=str(a.id), name=a.name, name_ar=a.name_ar) if (a := lk["agents"].get(t.assignee_agent_id)) else None,
        ai_output=lk["outputs"].get(t.id),
        milestone=Ref(id=str(m.id), name=m.title) if (m := lk["milestones"].get(t.milestone_id)) else None,
        stage=lk["stages"].get(t.id),
    )


def detail(db: Session, t: Task) -> dict[str, Any]:
    today = company_today()
    subs = list(db.scalars(select(Task).where(Task.parent_task_id == t.id).order_by(Task.position, Task.number)))
    lk = lookups(db, [t, *subs])
    return {
        **item(t, lk, today),
        "description": t.description,
        "completed_at": t.completed_at,
        "created_by": user_ref(lk["users"].get(t.created_by_user_id)) if t.created_by_user_id else None,
        "created_at": t.created_at,
        "subtasks": [
            dict(id=str(s.id), code=s.code, title=s.title, status=s.status, due_date=s.due_date, overdue=is_overdue(s, today),
                 assignee=user_ref(lk["users"].get(s.assignee_user_id)) if s.assignee_user_id else None)
            for s in subs
        ],
    }


def snapshot(t: Task) -> dict[str, Any]:
    desc = t.description
    if desc and len(desc) > NOTES_PREVIEW:
        desc = desc[:NOTES_PREVIEW] + "…"
    return {
        "code": t.code, "title": t.title, "description": desc,
        "project_id": str(t.project_id) if t.project_id else None,
        "parent_task_id": str(t.parent_task_id) if t.parent_task_id else None,
        "assignee_user_id": str(t.assignee_user_id) if t.assignee_user_id else None,
        "status": t.status, "priority": t.priority, "due_date": t.due_date.isoformat() if t.due_date else None,
        "assignee_agent_id": str(t.assignee_agent_id) if t.assignee_agent_id else None,
        "milestone_id": str(t.milestone_id) if t.milestone_id else None,
    }


def get_or_404(db: Session, task_id: str) -> Task:
    try:
        tid = uuid.UUID(task_id)
    except ValueError:
        raise problem(404, "task_not_found", "Task not found") from None
    t = db.get(Task, tid)
    if t is None:
        raise problem(404, "task_not_found", "Task not found")
    return t


def check_project(db: Session, project_id: uuid.UUID | None) -> None:
    if project_id is None:
        return
    p = db.get(Project, project_id)
    if p is None:
        raise problem(422, "invalid_project", "Project not found", "project_id")
    if p.status == "cancelled":
        raise problem(422, "project_cancelled", "The project is cancelled", "project_id")


def check_milestone(db: Session, milestone_id: uuid.UUID | None, project_id: uuid.UUID | None) -> None:
    if milestone_id is None:
        return
    m = db.get(ProjectMilestone, milestone_id)
    if m is None or m.project_id != project_id:
        raise problem(422, "invalid_task_milestone", "Choose a milestone of the task's project", "milestone_id")


def check_assignee(db: Session, user_id: uuid.UUID | None) -> None:
    if user_id is None:
        return
    u = db.get(User, user_id)
    if u is None or not u.is_active:
        raise problem(422, "invalid_assignee", "The assignee must be an active user", "assignee_user_id")


def sync_completed(t: Task, now: datetime) -> None:
    if t.status == "done" and t.completed_at is None:
        t.completed_at = now
    elif t.status != "done":
        t.completed_at = None


def notify_assigned(db: Session, t: Task, actor: User) -> None:
    """Tell the new assignee (not when you assign yourself)."""
    if t.assignee_user_id is None or t.status == "done":
        return
    notify(db, [t.assignee_user_id], "task.assigned", title=f"Assigned to you: {t.code} {t.title}",
           params={"code": t.code, "title": t.title, "by": actor.full_name, "due_date": t.due_date.isoformat() if t.due_date else None,
                   "priority": t.priority},
           link=f"/tasks/{t.id}", entity=("task", t.id), need="tasks.read", actor=actor)


def summary_data(db: Session, user_id: uuid.UUID | None = None) -> dict[str, Any]:
    """Counts for everyone, or only tasks assigned to `user_id`."""
    today = company_today()
    mine = [Task.assignee_user_id == user_id] if user_id else []
    by_status = dict(db.execute(select(Task.status, func.count()).where(*mine).group_by(Task.status)).all())
    open_ = Task.status.in_(OPEN_TASK_STATUSES)
    overdue = db.scalar(select(func.count()).select_from(Task).where(*mine, open_, Task.due_date < today)) or 0
    due_today = db.scalar(select(func.count()).select_from(Task).where(*mine, open_, Task.due_date == today)) or 0
    nxt = list(db.scalars(
        select(Task).where(*mine, open_).order_by(Task.due_date.asc().nulls_last(), case({"urgent": 0, "high": 1, "normal": 2, "low": 3}, value=Task.priority), Task.number).limit(5)
    ))
    lk = lookups(db, nxt)
    return {
        "by_status": by_status,
        "open": sum(by_status.get(s, 0) for s in OPEN_TASK_STATUSES),
        "overdue": overdue,
        "due_today": due_today,
        "next": [item(t, lk, today) for t in nxt],
    }


# ---------- endpoints ----------

@router.get("", response_model=TaskPage, summary="List tasks (top-level by default)")
def list_tasks(
    q: str | None = Query(None, max_length=100),
    status: str | None = Query(None, max_length=60, description="One status, several separated by commas, or 'open'"),
    project_id: str | None = Query(None, description="A project id, or 'none' for tasks outside projects"),
    assignee: str | None = Query(None, description="A user id, 'me', or 'none'"),
    priority: Priority | None = None,
    due: Literal["overdue", "today", "week"] | None = None,
    include_subtasks: bool = False,
    sort: Literal["due", "priority", "recent", "title"] = "due",
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    auth: AuthContext = Depends(READ),
    db: Session = Depends(get_db),
) -> dict:
    today = company_today()
    conds = [] if include_subtasks else [Task.parent_task_id.is_(None)]
    if status:
        wanted = list(OPEN_TASK_STATUSES) if status == "open" else [s.strip() for s in status.split(",") if s.strip()]
        bad = [s for s in wanted if s not in ("todo", "in_progress", "review", "done")]
        if bad:
            raise problem(422, "invalid_status", f"Unknown status: {', '.join(bad)}", "status")
        conds.append(Task.status.in_(wanted))
    if project_id == "none":
        conds.append(Task.project_id.is_(None))
    elif project_id:
        try:
            conds.append(Task.project_id == uuid.UUID(project_id))
        except ValueError:
            raise problem(422, "invalid_project", "Unknown project", "project_id") from None
    if assignee == "me":
        conds.append(Task.assignee_user_id == auth.user.id)
    elif assignee == "none":
        conds.append(Task.assignee_user_id.is_(None))
    elif assignee:
        try:
            conds.append(Task.assignee_user_id == uuid.UUID(assignee))
        except ValueError:
            raise problem(422, "invalid_assignee", "Unknown assignee", "assignee") from None
    if priority:
        conds.append(Task.priority == priority)
    if due:
        open_ = Task.status.in_(OPEN_TASK_STATUSES)
        conds.append({
            "overdue": open_ & (Task.due_date < today),
            "today": open_ & (Task.due_date == today),
            "week": open_ & (Task.due_date >= today) & (Task.due_date <= today + timedelta(days=7)),
        }[due])
    if q and q.strip():
        t = q.strip()
        num = t.upper().removeprefix("TSK-").lstrip("0")
        conds.append(or_(func.lower(Task.title).like(f"%{t.lower()}%"), *([Task.number == int(num)] if num.isdigit() else [])))
    total = db.scalar(select(func.count()).select_from(Task).where(*conds)) or 0
    done_last = case((Task.status == "done", 1), else_=0)
    prio = case({"urgent": 0, "high": 1, "normal": 2, "low": 3}, value=Task.priority)
    order = {
        "due": (done_last, Task.due_date.asc().nulls_last(), prio, Task.number),
        "priority": (done_last, prio, Task.due_date.asc().nulls_last(), Task.number),
        "recent": (Task.created_at.desc(), Task.number),
        "title": (func.lower(Task.title), Task.number),
    }[sort]
    rows = list(db.scalars(select(Task).where(*conds).order_by(*order).limit(limit).offset(offset)))
    lk = lookups(db, rows)
    return {"items": [item(t, lk, today) for t in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/summary", summary="Task counts (all, or mine=true for tasks assigned to me)")
def summary(mine: bool = False, auth: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict:
    return summary_data(db, auth.user.id if mine else None)


@router.get("/{task_id}", response_model=TaskDetail, summary="Task details with subtasks")
def get_task(task_id: str, _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict:
    return detail(db, get_or_404(db, task_id))


@router.post("", response_model=TaskDetail, status_code=201, summary="Add a task or a subtask")
def create_task(body: TaskCreate, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    if not body.title:
        raise problem(422, "required", "title cannot be empty", "title")
    project_id = body.project_id
    position = 0
    if body.parent_task_id:
        parent = db.get(Task, body.parent_task_id)
        if parent is None:
            raise problem(422, "invalid_parent", "Parent task not found", "parent_task_id")
        if parent.parent_task_id is not None:
            raise problem(422, "subtask_depth", "A subtask cannot have its own subtasks", "parent_task_id")
        siblings = db.scalar(select(func.count()).select_from(Task).where(Task.parent_task_id == parent.id)) or 0
        if siblings >= MAX_SUBTASKS:
            raise problem(422, "too_many_subtasks", f"A task can have up to {MAX_SUBTASKS} subtasks")
        project_id = parent.project_id  # a subtask always follows its parent's project
        last = db.scalar(select(func.max(Task.position)).where(Task.parent_task_id == parent.id))
        position = (last + 1) if last is not None else 0
    else:
        check_project(db, project_id)
    check_assignee(db, body.assignee_user_id)
    check_milestone(db, body.milestone_id, project_id)
    t = Task(
        title=body.title, description=body.description, project_id=project_id, parent_task_id=body.parent_task_id,
        assignee_user_id=body.assignee_user_id, status=body.status, priority=body.priority, due_date=body.due_date,
        position=position, created_by_user_id=auth.user.id, milestone_id=body.milestone_id,
    )
    sync_completed(t, datetime.now(timezone.utc))
    db.add(t)
    db.flush()
    db.refresh(t)
    audit.record(db, "task.created", request=request, user=auth.user, entity_type="task", entity_id=t.id, details=snapshot(t))
    notify_assigned(db, t, auth.user)
    after_task_change(db, t, before=None, request=request, actor=auth.user)
    db.commit()
    db.refresh(t)
    return detail(db, t)


@router.patch("/{task_id}", response_model=TaskDetail, summary="Update a task")
def update_task(task_id: str, body: TaskUpdate, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    t = get_or_404(db, task_id)
    sent = body.model_fields_set
    for f in ("title", "status", "priority"):
        if f in sent and getattr(body, f) is None:
            raise problem(422, "required", f"{f} cannot be empty", f)
    before = snapshot(t)
    state = task_state(t)
    extra: dict[str, Any] = {}
    if "project_id" in sent and body.project_id != t.project_id:
        if t.parent_task_id:
            raise problem(422, "subtask_follows_parent", "A subtask stays in its parent's project", "project_id")
        check_project(db, body.project_id)
        moved = list(db.scalars(select(Task).where(Task.parent_task_id == t.id)))
        for s in moved:
            s.project_id = body.project_id
        if moved:
            extra["subtasks_moved"] = len(moved)
    if "assignee_user_id" in sent and body.assignee_user_id != t.assignee_user_id:
        check_assignee(db, body.assignee_user_id)
    for f in ("title", "description", "project_id", "assignee_user_id", "status", "priority", "due_date"):
        if f in sent:
            setattr(t, f, getattr(body, f))
    if "milestone_id" in sent:
        check_milestone(db, body.milestone_id, t.project_id)
        t.milestone_id = body.milestone_id
    elif t.milestone_id is not None and t.project_id != state["project_id"]:
        t.milestone_id = None  # moved to another project: the old project's milestone no longer applies
    sync_completed(t, datetime.now(timezone.utc))
    db.flush()
    db.refresh(t)
    after = snapshot(t)
    changes = {k: [before[k], after[k]] for k in after if before[k] != after[k]}
    if changes:
        keys = list(changes)
        action = {("status",): "task.status_changed", ("assignee_user_id",): "task.assigned"}.get(tuple(keys), "task.updated")
        audit.record(db, action, request=request, user=auth.user, entity_type="task", entity_id=t.id,
                     details={"code": t.code, "title": t.title, "changes": changes, **extra})
        if "assignee_user_id" in changes:
            notify_assigned(db, t, auth.user)
        if "status" in changes and t.status == "done":
            notify(db, [t.created_by_user_id], "task.completed", title=f"Done: {t.code} {t.title}",
                   params={"code": t.code, "title": t.title, "by": auth.user.full_name},
                   link=f"/tasks/{t.id}", entity=("task", t.id), need="tasks.read", actor=auth.user)
    after_task_change(db, t, before=state, request=request, actor=auth.user)
    db.commit()
    db.refresh(t)
    return detail(db, t)


@router.delete("/{task_id}", status_code=204, summary="Delete a task and its subtasks")
def delete_task(task_id: str, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> Response:
    t = get_or_404(db, task_id)
    subs = db.scalar(select(func.count()).select_from(Task).where(Task.parent_task_id == t.id)) or 0
    audit.record(db, "task.deleted", request=request, user=auth.user, entity_type="task", entity_id=t.id,
                 details={**snapshot(t), "subtasks_deleted": subs})
    db.flush()
    state = task_state(t)
    db.delete(t)
    db.flush()
    after_task_change(db, None, before=state, request=request, actor=auth.user)
    db.commit()
    return Response(status_code=204)
