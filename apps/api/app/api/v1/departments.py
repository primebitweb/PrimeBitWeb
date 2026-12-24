"""Departments: list, detail, create, update, delete.

Read: departments.read · Change: departments.manage. Every change is written to the audit log
with the old and new values. The key is a stable machine name and cannot be changed.
"""

import re
import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import audit
from app.core.deps import AuthContext, get_db, require_permission
from app.models import Agent, Department, User
from app.models.base import KEY_PATTERN

router = APIRouter(prefix="/departments", tags=["departments"])

READ = require_permission("departments.read")
MANAGE = require_permission("departments.manage")
KEY_RE = re.compile(KEY_PATTERN)


def problem(status: int, code: str, message: str, field: str | None = None) -> HTTPException:
    detail: dict[str, Any] = {"code": code, "message": message}
    if field:
        detail["field"] = field
    return HTTPException(status_code=status, detail=detail)


# ---------- schemas ----------

class PersonRef(BaseModel):
    id: str
    full_name: str
    email: str


class AgentRef(BaseModel):
    id: str
    key: str
    name: str
    name_ar: str | None
    job_title: str
    job_title_ar: str | None
    avatar_initials: str
    status: str


class DepartmentOut(BaseModel):
    id: str
    key: str
    name_en: str
    name_ar: str
    description: str | None
    sort_order: int
    is_active: bool
    manager: PersonRef | None
    head_agent: AgentRef | None
    agent_count: int
    created_at: datetime
    updated_at: datetime


class DepartmentDetail(DepartmentOut):
    agents: list[AgentRef]


def _clean(v: str | None) -> str | None:
    return v.strip() if isinstance(v, str) else v


class DepartmentCreate(BaseModel):
    key: str | None = Field(None, max_length=50, description="Optional; generated from the English name if empty")
    name_en: str = Field(min_length=1, max_length=100)
    name_ar: str = Field(min_length=1, max_length=100)
    description: str | None = Field(None, max_length=2000)
    sort_order: int | None = Field(None, ge=0, le=10000)
    manager_user_id: uuid.UUID | None = None

    _strip = field_validator("key", "name_en", "name_ar", "description", mode="before")(lambda cls, v: _clean(v))


class DepartmentUpdate(BaseModel):
    name_en: str | None = Field(None, min_length=1, max_length=100)
    name_ar: str | None = Field(None, min_length=1, max_length=100)
    description: str | None = Field(None, max_length=2000)
    sort_order: int | None = Field(None, ge=0, le=10000)
    is_active: bool | None = None
    manager_user_id: uuid.UUID | None = None
    head_agent_id: uuid.UUID | None = None

    _strip = field_validator("name_en", "name_ar", "description", mode="before")(lambda cls, v: _clean(v))


# ---------- helpers ----------

def agent_ref(a: Agent) -> AgentRef:
    return AgentRef(
        id=str(a.id), key=a.key, name=a.name, name_ar=a.name_ar, job_title=a.job_title,
        job_title_ar=a.job_title_ar, avatar_initials=a.avatar_initials, status=a.status,
    )


def to_out(d: Department, agent_count: int) -> dict[str, Any]:
    return dict(
        id=str(d.id), key=d.key, name_en=d.name_en, name_ar=d.name_ar, description=d.description,
        sort_order=d.sort_order, is_active=d.is_active,
        manager=PersonRef(id=str(d.manager.id), full_name=d.manager.full_name, email=d.manager.email) if d.manager else None,
        head_agent=agent_ref(d.head_agent) if d.head_agent else None,
        agent_count=agent_count, created_at=d.created_at, updated_at=d.updated_at,
    )


def snapshot(d: Department) -> dict[str, Any]:
    return {
        "key": d.key, "name_en": d.name_en, "name_ar": d.name_ar, "description": d.description,
        "sort_order": d.sort_order, "is_active": d.is_active,
        "manager_user_id": str(d.manager_user_id) if d.manager_user_id else None,
        "head_agent_id": str(d.head_agent_id) if d.head_agent_id else None,
    }


def get_or_404(db: Session, key: str) -> Department:
    d = db.scalar(select(Department).where(Department.key == key))
    if d is None:
        raise problem(404, "department_not_found", "Department not found")
    return d


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    s = re.sub(r"^[^a-z]+", "", s)[:50].strip("-")
    return s


def check_names(db: Session, name_en: str, name_ar: str, exclude: uuid.UUID | None = None) -> None:
    q_en = select(Department.id).where(func.lower(Department.name_en) == name_en.lower())
    q_ar = select(Department.id).where(Department.name_ar == name_ar)
    if exclude:
        q_en, q_ar = q_en.where(Department.id != exclude), q_ar.where(Department.id != exclude)
    if db.scalar(q_en):
        raise problem(409, "name_taken", "Another department already has this English name", "name_en")
    if db.scalar(q_ar):
        raise problem(409, "name_taken", "Another department already has this Arabic name", "name_ar")


def check_manager(db: Session, user_id: uuid.UUID | None) -> None:
    if user_id is None:
        return
    u = db.get(User, user_id)
    if u is None or not u.is_active:
        raise problem(422, "invalid_manager", "The manager must be an active user", "manager_user_id")


def commit_or_conflict(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:  # race with another request: same key or name
        db.rollback()
        raise problem(409, "conflict", "A department with the same key or name already exists") from None


def counts(db: Session) -> dict[uuid.UUID, int]:
    return dict(db.execute(select(Agent.department_id, func.count()).group_by(Agent.department_id)).all())


# ---------- endpoints ----------

@router.get("", response_model=list[DepartmentOut], summary="List departments")
def list_departments(
    include_inactive: bool = Query(True),
    q: str | None = Query(None, max_length=100, description="Search in names and key"),
    _: AuthContext = Depends(READ),
    db: Session = Depends(get_db),
) -> list[dict]:
    stmt = select(Department).order_by(Department.sort_order, Department.name_en)
    if not include_inactive:
        stmt = stmt.where(Department.is_active.is_(True))
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            func.lower(Department.name_en).like(like) | Department.name_ar.like(f"%{q.strip()}%") | Department.key.like(like)
        )
    c = counts(db)
    return [to_out(d, c.get(d.id, 0)) for d in db.scalars(stmt)]


@router.get("/{key}", response_model=DepartmentDetail, summary="Department with its AI employees")
def get_department(key: str, _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict:
    d = get_or_404(db, key)
    agents = list(db.scalars(select(Agent).where(Agent.department_id == d.id).order_by(Agent.name)))
    return {**to_out(d, len(agents)), "agents": [agent_ref(a) for a in agents]}


@router.post("", response_model=DepartmentDetail, status_code=201, summary="Create a department")
def create_department(
    body: DepartmentCreate, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)
) -> dict:
    check_names(db, body.name_en, body.name_ar)
    key = body.key or slugify(body.name_en)
    if not key or not KEY_RE.match(key):
        raise problem(422, "invalid_key", "Key must start with a letter and use only a-z, 0-9, '-', '_' or '.'", "key")
    taken = lambda k: db.scalar(select(Department.id).where(Department.key == k)) is not None  # noqa: E731
    if taken(key):
        if body.key:
            raise problem(409, "key_taken", f"The key '{key}' is already used", "key")
        base, n = key[:46], 2  # generated key: add a number
        while taken(f"{base}-{n}"):
            n += 1
        key = f"{base}-{n}"
    check_manager(db, body.manager_user_id)
    sort_order = body.sort_order
    if sort_order is None:
        sort_order = (db.scalar(select(func.max(Department.sort_order))) or 0) + 1
    d = Department(
        key=key, name_en=body.name_en, name_ar=body.name_ar, description=body.description or None,
        sort_order=sort_order, manager_user_id=body.manager_user_id,
    )
    db.add(d)
    db.flush()
    audit.record(db, "department.created", request=request, user=auth.user, entity_type="department", entity_id=d.id, details=snapshot(d))
    commit_or_conflict(db)
    db.refresh(d)
    return {**to_out(d, 0), "agents": []}


@router.patch("/{key}", response_model=DepartmentDetail, summary="Update a department")
def update_department(
    key: str, body: DepartmentUpdate, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)
) -> dict:
    d = get_or_404(db, key)
    sent = body.model_fields_set
    for field in ("name_en", "name_ar", "sort_order", "is_active"):
        if field in sent and getattr(body, field) is None:
            raise problem(422, "required", f"{field} cannot be empty", field)
    before = snapshot(d)
    if {"name_en", "name_ar"} & sent:
        check_names(db, body.name_en or d.name_en, body.name_ar or d.name_ar, exclude=d.id)
    if "manager_user_id" in sent:
        check_manager(db, body.manager_user_id)
    if "head_agent_id" in sent and body.head_agent_id is not None:
        a = db.get(Agent, body.head_agent_id)
        if a is None or a.department_id != d.id:
            raise problem(422, "invalid_head_agent", "The lead AI employee must belong to this department", "head_agent_id")
    for field in ("name_en", "name_ar", "description", "sort_order", "is_active", "manager_user_id", "head_agent_id"):
        if field in sent:
            value = getattr(body, field)
            setattr(d, field, (value or None) if field == "description" else value)
    db.flush()
    after = snapshot(d)
    changes = {k: [before[k], after[k]] for k in after if before[k] != after[k]}
    if changes:
        action = "department.updated"
        if list(changes) == ["is_active"]:
            action = "department.activated" if d.is_active else "department.deactivated"
        audit.record(db, action, request=request, user=auth.user, entity_type="department", entity_id=d.id, details={"key": d.key, "changes": changes})
    commit_or_conflict(db)
    db.refresh(d)
    return get_department(d.key, auth, db)


@router.delete("/{key}", status_code=204, summary="Delete an empty department")
def delete_department(key: str, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> Response:
    d = get_or_404(db, key)
    n = db.scalar(select(func.count()).select_from(Agent).where(Agent.department_id == d.id)) or 0
    if n:
        raise problem(
            409, "department_not_empty",
            f"This department has {n} AI employee(s). Move them to another department or deactivate it instead.",
        )
    audit.record(db, "department.deleted", request=request, user=auth.user, entity_type="department", entity_id=d.id, details=snapshot(d))
    db.delete(d)
    db.commit()
    return Response(status_code=204)
