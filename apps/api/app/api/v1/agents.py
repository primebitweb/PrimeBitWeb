"""AI employees: list, detail, create, update, delete.

Read: agents.read · Change: agents.manage. The shared honesty/approval rules are always part
of an employee's instructions and cannot be edited here. An employee can only become
"active" once an AI model is configured (Phase 6), so nothing pretends to be working.
"""

import re
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.defaults import compare, describe, restore
from app.ai.policy import AGENT_PERMISSIONS, PERMISSION_KEYS, STATUSES, TOOL_KEYS, TOOLS, compose_instructions, shared_rules, split_instructions
from app.core import audit
from app.core.deps import AuthContext, get_db, require_permission
from app.models import Agent, Department
from app.models.base import KEY_PATTERN

router = APIRouter(prefix="/agents", tags=["agents"])

READ = require_permission("agents.read")
MANAGE = require_permission("agents.manage")
KEY_RE = re.compile(KEY_PATTERN)
INITIALS_RE = re.compile(r"^[A-Z0-9]{1,3}$")


def problem(status: int, code: str, message: str, field: str | None = None) -> HTTPException:
    detail: dict[str, Any] = {"code": code, "message": message}
    if field:
        detail["field"] = field
    return HTTPException(status_code=status, detail=detail)


# ---------- schemas ----------

class DepartmentRef(BaseModel):
    key: str
    name_en: str
    name_ar: str
    is_active: bool


class AgentItem(BaseModel):
    id: str
    key: str
    name: str
    name_ar: str | None
    job_title: str
    job_title_ar: str | None
    avatar_initials: str
    status: str
    department: DepartmentRef
    is_department_head: bool
    model_configured: bool
    updated_at: datetime


class AgentDetail(AgentItem):
    description: str | None
    responsibilities: list[str]
    role_instructions: str
    shared_rules: str
    tools: list[str]
    permissions: list[str]
    memory_config: dict[str, Any]
    model_provider: str | None
    model_name: str | None
    created_at: datetime


def _strip(v: Any) -> Any:
    return v.strip() if isinstance(v, str) else v


def _clean_list(values: list[str] | None, field: str, max_items: int, max_len: int) -> list[str] | None:
    if values is None:
        return None
    out: list[str] = []
    for raw in values:
        v = (raw or "").strip()
        if not v:
            continue
        if len(v) > max_len:
            raise problem(422, "too_long", f"Each item must be at most {max_len} characters", field)
        if v not in out:
            out.append(v)
    if len(out) > max_items:
        raise problem(422, "too_many", f"At most {max_items} items", field)
    return out


class AgentCreate(BaseModel):
    key: str | None = Field(None, max_length=50)
    name: str = Field(min_length=1, max_length=100)
    name_ar: str | None = Field(None, max_length=100)
    job_title: str = Field(min_length=1, max_length=120)
    job_title_ar: str | None = Field(None, max_length=120)
    department_key: str = Field(min_length=1, max_length=50)
    avatar_initials: str | None = Field(None, max_length=3)
    description: str | None = Field(None, max_length=2000)
    responsibilities: list[str] = Field(default_factory=list)
    role_instructions: str = Field("", max_length=20000)
    permissions: list[str] = Field(default_factory=list)

    _s = field_validator("key", "name", "name_ar", "job_title", "job_title_ar", "description", "avatar_initials", mode="before")(
        lambda cls, v: _strip(v)
    )


class AgentUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=100)
    name_ar: str | None = Field(None, max_length=100)
    job_title: str | None = Field(None, min_length=1, max_length=120)
    job_title_ar: str | None = Field(None, max_length=120)
    department_key: str | None = Field(None, min_length=1, max_length=50)
    avatar_initials: str | None = Field(None, max_length=3)
    description: str | None = Field(None, max_length=2000)
    responsibilities: list[str] | None = None
    role_instructions: str | None = Field(None, max_length=20000)
    permissions: list[str] | None = None
    tools: list[str] | None = None
    status: Literal["draft", "active", "paused", "disabled"] | None = None
    # Phase 7: empty = the company model (AI_MODEL); memory on/off and how many recent reports it re-reads.
    model_name: str | None = Field(None, max_length=100)
    memory_enabled: bool | None = None
    memory_recent_reports: int | None = Field(None, ge=0, le=5)

    _s = field_validator("name", "name_ar", "job_title", "job_title_ar", "description", "avatar_initials", "model_name", mode="before")(
        lambda cls, v: _strip(v)
    )


# ---------- helpers ----------

def dept_ref(d: Department) -> DepartmentRef:
    return DepartmentRef(key=d.key, name_en=d.name_en, name_ar=d.name_ar, is_active=d.is_active)


def item(a: Agent) -> dict[str, Any]:
    return dict(
        id=str(a.id), key=a.key, name=a.name, name_ar=a.name_ar, job_title=a.job_title, job_title_ar=a.job_title_ar,
        avatar_initials=a.avatar_initials, status=a.status, department=dept_ref(a.department),
        is_department_head=a.department.head_agent_id == a.id,
        model_configured=bool(a.model_name), updated_at=a.updated_at,
    )


def detail(a: Agent) -> dict[str, Any]:
    return {
        **item(a),
        "description": a.description,
        "responsibilities": [str(x) for x in (a.responsibilities or [])],
        "role_instructions": split_instructions(a.system_instructions),
        "shared_rules": shared_rules(),
        "tools": list(a.tools or []),
        "permissions": list(a.permissions or []),
        "memory_config": dict(a.memory_config or {}),
        "model_provider": a.model_provider,
        "model_name": a.model_name,
        "created_at": a.created_at,
    }


def snapshot(a: Agent) -> dict[str, Any]:
    return {
        "key": a.key, "name": a.name, "name_ar": a.name_ar, "job_title": a.job_title, "job_title_ar": a.job_title_ar,
        "department": a.department.key if a.department else None, "avatar_initials": a.avatar_initials,
        "description": a.description, "responsibilities": list(a.responsibilities or []),
        "role_instructions": split_instructions(a.system_instructions), "permissions": list(a.permissions or []),
        "tools": list(a.tools or []), "status": a.status, "model_name": a.model_name, "memory_config": dict(a.memory_config or {}),
    }


def get_or_404(db: Session, key: str) -> Agent:
    a = db.scalar(select(Agent).where(Agent.key == key))
    if a is None:
        raise problem(404, "agent_not_found", "AI employee not found")
    return a


def department_or_422(db: Session, key: str) -> Department:
    d = db.scalar(select(Department).where(Department.key == key))
    if d is None:
        raise problem(422, "invalid_department", "Unknown department", "department_key")
    if not d.is_active:
        raise problem(422, "department_inactive", "The department is inactive", "department_key")
    return d


def check_permissions(perms: list[str] | None) -> list[str] | None:
    if perms is None:
        return None
    unknown = sorted(set(perms) - PERMISSION_KEYS)
    if unknown:
        raise problem(422, "unknown_permission", f"Unknown permission(s): {', '.join(unknown)}", "permissions")
    return [p["key"] for p in AGENT_PERMISSIONS if p["key"] in set(perms)]  # catalog order, no duplicates


def check_initials(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.upper()
    if not INITIALS_RE.match(v):
        raise problem(422, "invalid_initials", "Initials: 1 to 3 letters A-Z or digits", "avatar_initials")
    return v


def default_initials(job_title: str, name: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", job_title) or re.findall(r"[A-Za-z0-9]+", name)
    letters = "".join(w[0] for w in words if w.lower() not in {"ai", "and", "of", "the", "&"})[:2].upper()
    return letters or "AI"


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return re.sub(r"^[^a-z]+", "", s)[:46].strip("-")


def commit_or_conflict(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise problem(409, "conflict", "Another AI employee was saved with the same key") from None


# ---------- endpoints ----------

@router.get("/catalog", summary="Permissions, tools and statuses an AI employee can have")
def catalog(_: AuthContext = Depends(READ)) -> dict:
    return {"permissions": AGENT_PERMISSIONS, "tools": TOOLS, "statuses": list(STATUSES), "activation_requires_model": True}


@router.get("", response_model=list[AgentItem], summary="List AI employees")
def list_agents(
    q: str | None = Query(None, max_length=100),
    department: str | None = Query(None, max_length=50),
    status: str | None = Query(None, max_length=20),
    _: AuthContext = Depends(READ),
    db: Session = Depends(get_db),
) -> list[dict]:
    stmt = select(Agent).join(Department, Agent.department_id == Department.id).order_by(Department.sort_order, Agent.name)
    if department:
        stmt = stmt.where(Department.key == department)
    if status:
        stmt = stmt.where(Agent.status == status)
    if q and q.strip():
        t = q.strip()
        like = f"%{t.lower()}%"
        stmt = stmt.where(
            func.lower(Agent.name).like(like) | func.lower(Agent.job_title).like(like) | Agent.key.like(like)
            | Agent.name_ar.like(f"%{t}%") | Agent.job_title_ar.like(f"%{t}%")
        )
    return [item(a) for a in db.scalars(stmt)]


@router.get("/{key}", response_model=AgentDetail, summary="AI employee profile")
def get_agent(key: str, _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict:
    return detail(get_or_404(db, key))


@router.get("/{key}/defaults", summary="How this AI employee's tools, permissions and memory compare with its defaults")
def get_defaults(key: str, _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict:
    d = compare(get_or_404(db, key))
    return {"has_defaults": d is not None, **(d or {})}


@router.post("/{key}/restore-defaults", response_model=AgentDetail,
             summary="Restore the default tools, permissions and memory (status, model and instructions are kept)")
def restore_defaults(key: str, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    a = get_or_404(db, key)
    before = a.memory_config
    d = restore(a)
    if d is None:
        raise problem(409, "no_defaults", "This AI employee has no defaults (it was created here)")
    if not d["matches"]:
        audit.record(db, "agent.defaults_restored", request=request, user=auth.user, entity_type="agent", entity_id=a.id,
                     details={"key": a.key, "changes": describe(d, before)})
        db.commit()
        db.refresh(a)
    return detail(a)


@router.post("", response_model=AgentDetail, status_code=201, summary="Create an AI employee (status draft)")
def create_agent(body: AgentCreate, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    dept = department_or_422(db, body.department_key)
    responsibilities = _clean_list(body.responsibilities, "responsibilities", 20, 200) or []
    perms = check_permissions(body.permissions) or []
    initials = check_initials(body.avatar_initials) or default_initials(body.job_title, body.name)
    key = body.key or slugify(body.job_title) or slugify(body.name)
    if not key or not KEY_RE.match(key):
        raise problem(422, "invalid_key", "Key must start with a letter and use only a-z, 0-9, '-', '_' or '.'", "key")
    taken = lambda k: db.scalar(select(Agent.id).where(Agent.key == k)) is not None  # noqa: E731
    if taken(key):
        if body.key:
            raise problem(409, "key_taken", f"The key '{key}' is already used", "key")
        n = 2
        while taken(f"{key}-{n}"):
            n += 1
        key = f"{key}-{n}"
    a = Agent(
        key=key, name=body.name, name_ar=body.name_ar or None, job_title=body.job_title, job_title_ar=body.job_title_ar or None,
        department_id=dept.id, avatar_initials=initials, description=body.description or None,
        responsibilities=responsibilities, system_instructions=compose_instructions(body.role_instructions),
        tools=[], permissions=perms, memory_config={"enabled": False}, status="draft",
    )
    db.add(a)
    db.flush()
    db.refresh(a)
    audit.record(db, "agent.created", request=request, user=auth.user, entity_type="agent", entity_id=a.id, details=snapshot(a))
    commit_or_conflict(db)
    db.refresh(a)
    return detail(a)


@router.patch("/{key}", response_model=AgentDetail, summary="Update an AI employee")
def update_agent(key: str, body: AgentUpdate, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    a = get_or_404(db, key)
    sent = body.model_fields_set
    for f in ("name", "job_title", "department_key", "status", "role_instructions", "responsibilities", "permissions", "tools"):
        if f in sent and getattr(body, f) is None:
            raise problem(422, "required", f"{f} cannot be empty", f)
    before = snapshot(a)
    extra: dict[str, Any] = {}

    settings = request.app.state.settings
    if "status" in sent and body.status == "active" and a.status != "active" and settings.ai_provider == "none":
        raise problem(
            409, "model_not_configured",
            "An AI employee can only be activated after an AI provider is set up (AI page / AI_PROVIDER in .env).", "status",
        )
    if "tools" in sent:
        unknown = sorted(set(body.tools or []) - TOOL_KEYS)
        if unknown:
            raise problem(422, "unknown_tool", f"Unknown tool(s): {', '.join(unknown)}", "tools")
    if "department_key" in sent and body.department_key != a.department.key:
        new_dept = department_or_422(db, body.department_key)
        old_dept = a.department
        if old_dept.head_agent_id == a.id:
            old_dept.head_agent_id = None
            extra["head_of_old_department_cleared"] = old_dept.key
        a.department_id = new_dept.id
        db.flush()
        db.refresh(a)

    for f in ("name", "job_title"):
        if f in sent:
            setattr(a, f, getattr(body, f))
    for f in ("name_ar", "job_title_ar", "description"):
        if f in sent:
            setattr(a, f, getattr(body, f) or None)
    if "avatar_initials" in sent:
        a.avatar_initials = check_initials(body.avatar_initials) or default_initials(a.job_title, a.name)
    if "responsibilities" in sent:
        a.responsibilities = _clean_list(body.responsibilities, "responsibilities", 20, 200)
    if "role_instructions" in sent:
        a.system_instructions = compose_instructions(body.role_instructions or "")
    if "permissions" in sent:
        a.permissions = check_permissions(body.permissions)
    if "tools" in sent:
        a.tools = list(body.tools or [])
    if "status" in sent:
        a.status = body.status
    if "model_name" in sent:
        a.model_name = body.model_name or None
        a.model_provider = settings.ai_provider if a.model_name else None
    if "memory_enabled" in sent or "memory_recent_reports" in sent:
        cfg = dict(a.memory_config or {})
        if body.memory_enabled is not None:
            cfg["enabled"] = body.memory_enabled
        if body.memory_recent_reports is not None:
            cfg["recent_reports"] = body.memory_recent_reports
        a.memory_config = cfg
    db.flush()
    db.refresh(a)
    after = snapshot(a)
    changes = {k: [before[k], after[k]] for k in after if before[k] != after[k]}
    if changes:
        action = "agent.updated"
        if list(changes) == ["status"]:
            action = "agent.status_changed"
        elif list(changes) == ["department"]:
            action = "agent.moved"
        audit.record(db, action, request=request, user=auth.user, entity_type="agent", entity_id=a.id, details={"key": a.key, "changes": changes, **extra})
    commit_or_conflict(db)
    db.refresh(a)
    return detail(a)


@router.delete("/{key}", status_code=204, summary="Delete a draft or disabled AI employee")
def delete_agent(key: str, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> Response:
    a = get_or_404(db, key)
    if a.status not in ("draft", "disabled"):
        raise problem(409, "agent_in_use", "Disable this AI employee before deleting it.")
    from app.core.approvals import mark_requester_agent_removed

    mark_requester_agent_removed(db, a.id)
    audit.record(db, "agent.deleted", request=request, user=auth.user, entity_type="agent", entity_id=a.id, details=snapshot(a))
    db.flush()
    db.delete(a)
    db.commit()
    return Response(status_code=204)
