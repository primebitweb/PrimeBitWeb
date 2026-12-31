"""Projects and milestones: list, summary, detail, create, update, delete; add / edit / tick / remove milestones.

Read: projects.read · Change: projects.manage. Progress = share of milestones done (never typed by hand).
"Today" and "overdue" use the company time zone (COMPANY_TIMEZONE).
"""

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.api.v1.clients import NOTES_PREVIEW, UserRef, problem, user_ref
from app.core import audit
from app.core.project_sync import milestone_progress, project_task_counts
from app.core.config import get_settings
from app.core.deps import AuthContext, get_db, require_permission
from app.models import ACTIVE_PROJECT_STATUSES, Client, Department, Project, ProjectMilestone, User

router = APIRouter(prefix="/projects", tags=["projects"])

READ = require_permission("projects.read")
MANAGE = require_permission("projects.manage")

Status = Literal["planning", "in_progress", "on_hold", "review", "completed", "cancelled"]
PType = Literal["website", "online_store", "redesign", "landing_page", "maintenance", "custom_development", "seo", "other"]
Priority = Literal["low", "normal", "high", "urgent"]
Currency = Literal["EGP", "USD", "EUR", "SAR", "AED", "KWD", "QAR", "GBP"]
MAX_MONEY = Decimal("9999999999.99")
MAX_MILESTONES = 50


def company_today() -> date:
    return datetime.now(get_settings().company_tz).date()


def _clean_text(v: Any) -> Any:
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


# ---------- schemas ----------

class Ref(BaseModel):
    id: str
    name: str


class DeptRef(BaseModel):
    key: str
    name_en: str
    name_ar: str


class MilestoneItem(BaseModel):
    id: str
    title: str
    due_date: date | None
    done: bool
    done_at: datetime | None
    position: int
    overdue: bool
    tasks_total: int = 0          # Phase 12.2: tasks linked to this milestone
    tasks_done: int = 0
    follows_tasks: bool = False   # done is set by its tasks (not ticked by hand)


class ProjectItem(BaseModel):
    id: str
    code: str
    name: str
    client: Ref | None
    type: str
    status: str
    priority: str
    start_date: date | None
    due_date: date | None
    overdue: bool
    budget: Decimal | None
    currency: str
    manager: UserRef | None
    milestones_total: int
    milestones_done: int
    progress: int | None  # percent of tasks done (Phase 12.2), or of milestones when the project has no tasks; None: neither
    progress_basis: str | None = None   # "tasks" | "milestones"
    tasks_total: int = 0                # top-level tasks
    tasks_done: int = 0
    updated_at: datetime


class ProjectDetail(ProjectItem):
    description: str | None
    department: DeptRef | None
    completed_at: datetime | None
    created_by: UserRef | None
    created_at: datetime
    milestones: list[MilestoneItem]


class ProjectPage(BaseModel):
    items: list[ProjectItem]
    total: int
    limit: int
    offset: int


class _ProjectFields(BaseModel):
    client_id: uuid.UUID | None = None
    description: str | None = Field(None, max_length=5000)
    start_date: date | None = None
    due_date: date | None = None
    budget: Decimal | None = Field(None, ge=0, le=MAX_MONEY, decimal_places=2)
    manager_user_id: uuid.UUID | None = None
    department_key: str | None = Field(None, max_length=50)

    _text = field_validator("description", "department_key", mode="before")(lambda cls, v: _clean_text(v))


def _clean_name(v: Any) -> Any:
    return " ".join(v.split()) if isinstance(v, str) else v


class ProjectCreate(_ProjectFields):
    name: str = Field(min_length=1, max_length=200)
    type: PType = "website"
    status: Status = "planning"
    priority: Priority = "normal"
    currency: Currency = "EGP"
    milestones: list[str] = Field(default_factory=list, description="Optional starting milestones (titles)")

    _name = field_validator("name", mode="before")(lambda cls, v: _clean_name(v))


class ProjectUpdate(_ProjectFields):
    name: str | None = Field(None, min_length=1, max_length=200)
    type: PType | None = None
    status: Status | None = None
    priority: Priority | None = None
    currency: Currency | None = None

    _name = field_validator("name", mode="before")(lambda cls, v: _clean_name(v))


class MilestoneCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    due_date: date | None = None

    _title = field_validator("title", mode="before")(lambda cls, v: _clean_name(v))


class MilestoneUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    due_date: date | None = None
    done: bool | None = None
    move: Literal["up", "down"] | None = None

    _title = field_validator("title", mode="before")(lambda cls, v: _clean_name(v))

    @model_validator(mode="after")
    def _something(self) -> "MilestoneUpdate":
        if not self.model_fields_set:
            raise ValueError("Nothing to change")
        return self


# ---------- helpers ----------

def is_overdue(p: Project, today: date) -> bool:
    return bool(p.due_date and p.due_date < today and p.status in ACTIVE_PROJECT_STATUSES)


def milestone_counts(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[int, int]]:
    if not ids:
        return {}
    rows = db.execute(
        select(ProjectMilestone.project_id, func.count(), func.count().filter(ProjectMilestone.done))
        .where(ProjectMilestone.project_id.in_(ids))
        .group_by(ProjectMilestone.project_id)
    ).all()
    return {pid: (total, done) for pid, total, done in rows}


def item(p: Project, counts: tuple[int, int], users: dict, clients: dict, today: date, tasks: tuple[int, int] = (0, 0)) -> dict[str, Any]:
    total, done = counts
    t_total, t_done = tasks
    progress, basis = ((round(t_done * 100 / t_total), "tasks") if t_total else
                       (round(done * 100 / total), "milestones") if total else (None, None))
    client = clients.get(p.client_id) if p.client_id else None
    return dict(
        id=str(p.id), code=p.code, name=p.name, client=Ref(id=str(client.id), name=client.name) if client else None,
        type=p.type, status=p.status, priority=p.priority, start_date=p.start_date, due_date=p.due_date,
        overdue=is_overdue(p, today), budget=p.budget, currency=p.currency,
        manager=user_ref(users.get(p.manager_user_id)) if p.manager_user_id else None,
        milestones_total=total, milestones_done=done, progress=progress, progress_basis=basis,
        tasks_total=t_total, tasks_done=t_done, updated_at=p.updated_at,
    )


def lookups(db: Session, projects: list[Project]) -> tuple[dict, dict]:
    uids = {x for p in projects for x in (p.manager_user_id, p.created_by_user_id) if x}
    cids = {p.client_id for p in projects if p.client_id}
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(uids)))} if uids else {}
    clients = {c.id: c for c in db.scalars(select(Client).where(Client.id.in_(cids)))} if cids else {}
    return users, clients


def milestone_item(m: ProjectMilestone, today: date, tasks: tuple[int, int] = (0, 0)) -> dict[str, Any]:
    return dict(id=str(m.id), title=m.title, due_date=m.due_date, done=m.done, done_at=m.done_at, position=m.position,
                overdue=bool(m.due_date and not m.done and m.due_date < today),
                tasks_total=tasks[0], tasks_done=tasks[1], follows_tasks=tasks[0] > 0)


def detail(db: Session, p: Project) -> dict[str, Any]:
    today = company_today()
    users, clients = lookups(db, [p])
    ms = list(db.scalars(select(ProjectMilestone).where(ProjectMilestone.project_id == p.id).order_by(ProjectMilestone.position, ProjectMilestone.created_at)))
    counts = (len(ms), sum(1 for m in ms if m.done))
    dept = db.get(Department, p.department_id) if p.department_id else None
    per_ms = milestone_progress(db, [m.id for m in ms])
    return {
        **item(p, counts, users, clients, today, project_task_counts(db, [p.id]).get(p.id, (0, 0))),
        "description": p.description,
        "department": DeptRef(key=dept.key, name_en=dept.name_en, name_ar=dept.name_ar) if dept else None,
        "completed_at": p.completed_at,
        "created_by": user_ref(users.get(p.created_by_user_id)) if p.created_by_user_id else None,
        "created_at": p.created_at,
        "milestones": [milestone_item(m, today, per_ms.get(m.id, (0, 0))) for m in ms],
    }


def snapshot(p: Project) -> dict[str, Any]:
    desc = p.description
    if desc and len(desc) > NOTES_PREVIEW:
        desc = desc[:NOTES_PREVIEW] + "…"
    return {
        "code": p.code, "name": p.name, "client_id": str(p.client_id) if p.client_id else None, "type": p.type,
        "status": p.status, "priority": p.priority, "description": desc,
        "start_date": p.start_date.isoformat() if p.start_date else None,
        "due_date": p.due_date.isoformat() if p.due_date else None,
        "budget": str(p.budget) if p.budget is not None else None, "currency": p.currency,
        "manager_user_id": str(p.manager_user_id) if p.manager_user_id else None,
        "department_id": str(p.department_id) if p.department_id else None,
    }


def get_or_404(db: Session, project_id: str) -> Project:
    try:
        pid = uuid.UUID(project_id)
    except ValueError:
        raise problem(404, "project_not_found", "Project not found") from None
    p = db.get(Project, pid)
    if p is None:
        raise problem(404, "project_not_found", "Project not found")
    return p


def check_client(db: Session, client_id: uuid.UUID | None) -> None:
    if client_id is not None and db.get(Client, client_id) is None:
        raise problem(422, "invalid_client", "Client not found", "client_id")


def check_manager(db: Session, user_id: uuid.UUID | None) -> None:
    if user_id is None:
        return
    u = db.get(User, user_id)
    if u is None or not u.is_active:
        raise problem(422, "invalid_manager", "The project manager must be an active user", "manager_user_id")


def department_id_for(db: Session, key: str | None, current: uuid.UUID | None = None) -> uuid.UUID | None:
    if key is None:
        return None
    d = db.scalar(select(Department).where(Department.key == key))
    if d is None:
        raise problem(422, "invalid_department", "Unknown department", "department_key")
    if not d.is_active and d.id != current:
        raise problem(422, "department_inactive", "The department is inactive", "department_key")
    return d.id


def check_dates(start: date | None, due: date | None) -> None:
    if start and due and due < start:
        raise problem(422, "due_before_start", "The due date is before the start date", "due_date")


def sync_completed(p: Project, now: datetime) -> None:
    if p.status == "completed" and p.completed_at is None:
        p.completed_at = now
    elif p.status != "completed":
        p.completed_at = None


def summary_data(db: Session) -> dict[str, Any]:
    today = company_today()
    by_status = dict(db.execute(select(Project.status, func.count()).group_by(Project.status)).all())
    active = Project.status.in_(ACTIVE_PROJECT_STATUSES)
    overdue = db.scalar(select(func.count()).select_from(Project).where(active, Project.due_date < today)) or 0
    week = db.scalar(select(func.count()).select_from(Project).where(active, Project.due_date >= today, Project.due_date <= today + timedelta(days=7))) or 0
    soon = list(db.scalars(
        select(Project).where(active, Project.due_date.is_not(None), Project.due_date <= today + timedelta(days=7)).order_by(Project.due_date, Project.number).limit(5)
    ))
    users, clients = lookups(db, soon)
    counts = milestone_counts(db, [p.id for p in soon])
    tcounts = project_task_counts(db, [p.id for p in soon])
    return {
        "by_status": by_status,
        "active": sum(by_status.get(s, 0) for s in ACTIVE_PROJECT_STATUSES),
        "overdue": overdue,
        "due_this_week": week,
        "due_soon": [item(p, counts.get(p.id, (0, 0)), users, clients, today, tcounts.get(p.id, (0, 0))) for p in soon],
        "today": today.isoformat(),
    }


# ---------- projects ----------

@router.get("", response_model=ProjectPage, summary="List projects")
def list_projects(
    q: str | None = Query(None, max_length=100),
    status: str | None = Query(None, max_length=100, description="One status, several separated by commas, or 'active'"),
    client_id: str | None = Query(None, description="A client id, or 'none' for internal projects"),
    manager: str | None = Query(None, description="A user id, or 'none'"),
    type: PType | None = None,
    due: Literal["overdue", "week"] | None = None,
    sort: Literal["due", "recent", "name", "priority"] = "due",
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _: AuthContext = Depends(READ),
    db: Session = Depends(get_db),
) -> dict:
    today = company_today()
    conds = []
    if status:
        wanted = list(ACTIVE_PROJECT_STATUSES) if status == "active" else [s.strip() for s in status.split(",") if s.strip()]
        bad = [s for s in wanted if s not in ("planning", "in_progress", "on_hold", "review", "completed", "cancelled")]
        if bad:
            raise problem(422, "invalid_status", f"Unknown status: {', '.join(bad)}", "status")
        conds.append(Project.status.in_(wanted))
    for value, column, name in ((client_id, Project.client_id, "client_id"), (manager, Project.manager_user_id, "manager")):
        if value == "none":
            conds.append(column.is_(None))
        elif value:
            try:
                conds.append(column == uuid.UUID(value))
            except ValueError:
                raise problem(422, f"invalid_{name}", f"Unknown {name}", name) from None
    if type:
        conds.append(Project.type == type)
    if due:
        active = Project.status.in_(ACTIVE_PROJECT_STATUSES)
        conds.append(active & (Project.due_date < today) if due == "overdue" else active & (Project.due_date >= today) & (Project.due_date <= today + timedelta(days=7)))
    if q and q.strip():
        t = q.strip()
        like = f"%{t.lower()}%"
        code_number = t.upper().removeprefix("PRJ-").lstrip("0")
        conds.append(or_(
            func.lower(Project.name).like(like),
            Project.client_id.in_(select(Client.id).where(func.lower(Client.name).like(like))),
            *([Project.number == int(code_number)] if code_number.isdigit() else []),
        ))
    total = db.scalar(select(func.count()).select_from(Project).where(*conds)) or 0
    priority_rank = case({"urgent": 0, "high": 1, "normal": 2, "low": 3}, value=Project.priority)
    closed_last = case((Project.status.in_(ACTIVE_PROJECT_STATUSES), 0), else_=1)
    order = {
        "due": (closed_last, Project.due_date.asc().nulls_last(), Project.number),
        "recent": (Project.created_at.desc(), Project.number),
        "name": (func.lower(Project.name), Project.number),
        "priority": (closed_last, priority_rank, Project.due_date.asc().nulls_last(), Project.number),
    }[sort]
    rows = list(db.scalars(select(Project).where(*conds).order_by(*order).limit(limit).offset(offset)))
    users, clients = lookups(db, rows)
    counts = milestone_counts(db, [p.id for p in rows])
    tcounts = project_task_counts(db, [p.id for p in rows])
    return {"items": [item(p, counts.get(p.id, (0, 0)), users, clients, today, tcounts.get(p.id, (0, 0))) for p in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/summary", summary="Projects per status, overdue and due this week")
def summary(_: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict:
    return summary_data(db)


@router.get("/{project_id}", response_model=ProjectDetail, summary="Project details with milestones")
def get_project(project_id: str, _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict:
    return detail(db, get_or_404(db, project_id))


@router.post("", response_model=ProjectDetail, status_code=201, summary="Add a project")
def create_project(body: ProjectCreate, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    if not body.name:
        raise problem(422, "required", "name cannot be empty", "name")
    check_client(db, body.client_id)
    check_manager(db, body.manager_user_id)
    check_dates(body.start_date, body.due_date)
    titles = [" ".join(t.split()) for t in body.milestones if t and t.strip()]
    if len(titles) > MAX_MILESTONES or any(len(t) > 200 for t in titles):
        raise problem(422, "invalid_milestones", f"Up to {MAX_MILESTONES} milestones, each up to 200 characters", "milestones")
    p = Project(
        name=body.name, client_id=body.client_id, type=body.type, status=body.status, priority=body.priority,
        description=body.description, start_date=body.start_date, due_date=body.due_date, budget=body.budget,
        currency=body.currency, manager_user_id=body.manager_user_id, department_id=department_id_for(db, body.department_key),
        created_by_user_id=auth.user.id,
    )
    sync_completed(p, datetime.now(timezone.utc))
    db.add(p)
    db.flush()
    for i, t in enumerate(titles):
        db.add(ProjectMilestone(project_id=p.id, title=t, position=i))
    db.flush()
    db.refresh(p)
    audit.record(db, "project.created", request=request, user=auth.user, entity_type="project", entity_id=p.id,
                 details={**snapshot(p), "milestones": titles})
    db.commit()
    db.refresh(p)
    return detail(db, p)


@router.patch("/{project_id}", response_model=ProjectDetail, summary="Update a project")
def update_project(project_id: str, body: ProjectUpdate, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    p = get_or_404(db, project_id)
    sent = body.model_fields_set
    for f in ("name", "type", "status", "priority", "currency"):
        if f in sent and getattr(body, f) is None:
            raise problem(422, "required", f"{f} cannot be empty", f)
    before = snapshot(p)
    if "client_id" in sent and body.client_id != p.client_id:
        check_client(db, body.client_id)
    if "manager_user_id" in sent and body.manager_user_id != p.manager_user_id:
        check_manager(db, body.manager_user_id)
    start = body.start_date if "start_date" in sent else p.start_date
    due = body.due_date if "due_date" in sent else p.due_date
    check_dates(start, due)
    for f in ("name", "client_id", "type", "status", "priority", "description", "start_date", "due_date", "budget", "currency", "manager_user_id"):
        if f in sent:
            setattr(p, f, getattr(body, f))
    if "department_key" in sent:
        p.department_id = department_id_for(db, body.department_key, current=p.department_id)
    sync_completed(p, datetime.now(timezone.utc))
    db.flush()
    db.refresh(p)
    after = snapshot(p)
    changes = {k: [before[k], after[k]] for k in after if before[k] != after[k]}
    if changes:
        action = "project.status_changed" if list(changes) == ["status"] else "project.updated"
        audit.record(db, action, request=request, user=auth.user, entity_type="project", entity_id=p.id,
                     details={"code": p.code, "name": p.name, "changes": changes})
    db.commit()
    db.refresh(p)
    return detail(db, p)


@router.delete("/{project_id}", status_code=204, summary="Delete a project that is still planning or was cancelled")
def delete_project(project_id: str, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> Response:
    p = get_or_404(db, project_id)
    if p.status not in ("planning", "cancelled"):
        raise problem(409, "project_in_use", "Only planned or cancelled projects can be deleted. Cancel it first.")
    audit.record(db, "project.deleted", request=request, user=auth.user, entity_type="project", entity_id=p.id, details=snapshot(p))
    db.flush()
    db.delete(p)
    db.commit()
    return Response(status_code=204)


# ---------- milestones ----------

def milestone_or_404(db: Session, p: Project, milestone_id: str) -> ProjectMilestone:
    try:
        m = db.get(ProjectMilestone, uuid.UUID(milestone_id))
    except ValueError:
        m = None
    if m is None or m.project_id != p.id:
        raise problem(404, "milestone_not_found", "Milestone not found")
    return m


@router.post("/{project_id}/milestones", response_model=ProjectDetail, status_code=201, summary="Add a milestone (at the end)")
def add_milestone(project_id: str, body: MilestoneCreate, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    p = get_or_404(db, project_id)
    if not body.title:
        raise problem(422, "required", "title cannot be empty", "title")
    count = db.scalar(select(func.count()).select_from(ProjectMilestone).where(ProjectMilestone.project_id == p.id)) or 0
    if count >= MAX_MILESTONES:
        raise problem(422, "too_many_milestones", f"A project can have up to {MAX_MILESTONES} milestones")
    last = db.scalar(select(func.max(ProjectMilestone.position)).where(ProjectMilestone.project_id == p.id))
    m = ProjectMilestone(project_id=p.id, title=body.title, due_date=body.due_date, position=(last + 1) if last is not None else 0)
    db.add(m)
    db.flush()
    audit.record(db, "project.milestone_added", request=request, user=auth.user, entity_type="project", entity_id=p.id,
                 details={"code": p.code, "title": m.title, "due_date": m.due_date.isoformat() if m.due_date else None})
    db.commit()
    db.refresh(p)
    return detail(db, p)


@router.patch("/{project_id}/milestones/{milestone_id}", response_model=ProjectDetail, summary="Rename, re-date, tick or move a milestone")
def update_milestone(project_id: str, milestone_id: str, body: MilestoneUpdate, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    p = get_or_404(db, project_id)
    m = milestone_or_404(db, p, milestone_id)
    sent = body.model_fields_set
    if "title" in sent and not body.title:
        raise problem(422, "required", "title cannot be empty", "title")
    if "done" in sent and body.done is None:
        raise problem(422, "required", "done cannot be empty", "done")
    before = {"title": m.title, "due_date": m.due_date.isoformat() if m.due_date else None, "done": m.done}
    if "title" in sent:
        m.title = body.title
    if "due_date" in sent:
        m.due_date = body.due_date
    if "done" in sent and body.done != m.done:
        if milestone_progress(db, [m.id]).get(m.id, (0, 0))[0]:
            raise problem(409, "milestone_follows_tasks", "This milestone is done when all its tasks are done", "done")
        m.done = body.done
        m.done_at = datetime.now(timezone.utc) if body.done else None
    moved = None
    if body.move:
        ordered = list(db.scalars(select(ProjectMilestone).where(ProjectMilestone.project_id == p.id).order_by(ProjectMilestone.position, ProjectMilestone.created_at)))
        i = ordered.index(m)
        j = i - 1 if body.move == "up" else i + 1
        if 0 <= j < len(ordered):
            ordered[i], ordered[j] = ordered[j], ordered[i]
            for pos, x in enumerate(ordered):
                x.position = pos
            moved = body.move
    db.flush()
    after = {"title": m.title, "due_date": m.due_date.isoformat() if m.due_date else None, "done": m.done}
    changes = {k: [before[k], after[k]] for k in after if before[k] != after[k]}
    if changes or moved:
        if list(changes) == ["done"]:
            action = "project.milestone_done" if m.done else "project.milestone_reopened"
        elif not changes:
            action = "project.milestone_moved"
        else:
            action = "project.milestone_updated"
        audit.record(db, action, request=request, user=auth.user, entity_type="project", entity_id=p.id,
                     details={"code": p.code, "title": m.title, "changes": changes, **({"moved": moved} if moved else {})})
    db.commit()
    db.refresh(p)
    return detail(db, p)


@router.delete("/{project_id}/milestones/{milestone_id}", response_model=ProjectDetail, summary="Remove a milestone")
def delete_milestone(project_id: str, milestone_id: str, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    p = get_or_404(db, project_id)
    m = milestone_or_404(db, p, milestone_id)
    audit.record(db, "project.milestone_deleted", request=request, user=auth.user, entity_type="project", entity_id=p.id,
                 details={"code": p.code, "title": m.title, "done": m.done})
    db.delete(m)
    db.flush()
    for pos, x in enumerate(db.scalars(select(ProjectMilestone).where(ProjectMilestone.project_id == p.id).order_by(ProjectMilestone.position, ProjectMilestone.created_at))):
        x.position = pos
    db.commit()
    db.refresh(p)
    return detail(db, p)
