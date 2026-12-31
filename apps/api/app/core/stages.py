"""Handoffs between departments (Phase 12.4).

A task can follow stages copied from a template in ai/stages/templates.json (e.g. Sales → Operations → Engineering →
Review → Delivery). One stage is active at a time. Its department's team leader gives it to the right AI employee of the
team (the template may name one), and that employee's output is made for the stage. When the CEO approves the stage's
output, the stage is done and the task moves to the next stage's department, carrying every approved output so far.
The CEO can skip a stage or remove the stages. Rules only: moving a task never uses the AI; starting the next stage's
output does, and only when the CEO asks for it.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import ROOT_DIR
from app.core.team_leads import pick_member, team
from app.models import Agent, Department, Task, TaskStage, User

TEMPLATES_FILE: Path = ROOT_DIR / "ai" / "stages" / "templates.json"


class StageError(Exception):
    def __init__(self, status: int, code: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra


class StageDef(BaseModel):
    key: str = Field(min_length=1, max_length=50)
    department: str
    agent: str | None = None
    title: str = Field(min_length=1, max_length=120)
    title_ar: str | None = Field(None, max_length=120)
    deliver: str = ""


class TemplateDef(BaseModel):
    key: str = Field(min_length=1, max_length=50)
    name: str
    name_ar: str | None = None
    description: str = ""
    description_ar: str | None = None
    stages: list[StageDef] = Field(min_length=1, max_length=10)


@lru_cache(maxsize=1)
def templates() -> dict[str, TemplateDef]:
    rows = json.loads(TEMPLATES_FILE.read_text(encoding="utf-8"))
    out = {}
    for r in rows:
        t = TemplateDef.model_validate(r)
        if len({s.key for s in t.stages}) != len(t.stages):
            raise ValueError(f"Stage keys repeat in template {t.key}")
        out[t.key] = t
    return out


def _now() -> datetime:
    return datetime.now(timezone.utc)


def stages_of(db: Session, t: Task) -> list[TaskStage]:
    return list(db.scalars(select(TaskStage).where(TaskStage.task_id == t.id).order_by(TaskStage.position)))


def active_stage(db: Session, t: Task) -> TaskStage | None:
    return db.scalar(select(TaskStage).where(TaskStage.task_id == t.id, TaskStage.status == "active"))


def _staff(db: Session, t: Task, st: TaskStage) -> tuple[Agent | None, Agent | None]:
    """(the AI employee for the stage, the team leader who gave it). None when the department has nobody active."""
    d = db.get(Department, st.department_id) if st.department_id else None
    if d is None:
        return None, None
    lead, members = team(db, d)
    if not members:
        return None, None
    chosen = next((a for a in members if a.key == st.agent_key), None) or pick_member(t, members, lead or members[0])
    return chosen, lead


def activate(db: Session, t: Task, st: TaskStage, *, request=None) -> Agent | None:
    """Make `st` the task's current stage; its department's team leader gives it to a team member."""
    agent, lead = _staff(db, t, st)
    st.status, st.started_at, st.finished_at, st.agent_id = "active", _now(), None, agent.id if agent else None
    before = t.assignee_agent_id
    t.assignee_agent_id = agent.id if agent else None
    d = db.get(Department, st.department_id) if st.department_id else None
    audit.record(db, "task.stage_started", request=request, actor_type="agent" if lead else "system",
                 actor_label=lead.name if lead else "stages", entity_type="task", entity_id=t.id,
                 details={"code": t.code, "stage": st.key, "title": st.title, "position": st.position + 1,
                          "department": d.key if d else None, "agent": agent.key if agent else None,
                          "before": str(before) if before else None, "by_team_lead": lead.key if lead else None})
    db.flush()
    return agent


def set_stages(db: Session, t: Task, template_key: str, *, user: User, request=None) -> TaskStage:
    """Give the task the template's stages and start the first one. Returns the first stage."""
    from app.api.v1.task_outputs import _open_output

    tpl = templates().get(template_key)
    if tpl is None:
        raise StageError(422, "unknown_stage_template", "Choose one of the stage templates", field="template")
    if t.status == "done":
        raise StageError(409, "task_done", "This task is done; reopen it first")
    if t.parent_task_id is not None:
        raise StageError(422, "subtask_stages", "Stages are for main tasks, not subtasks")
    if stages_of(db, t):
        raise StageError(409, "stages_already_set", "This task already has stages; remove them first")
    if _open_output(db, t) is not None:
        raise StageError(409, "output_in_progress", "Wait for the current output first")
    depts = {d.key: d for d in db.scalars(select(Department).where(Department.key.in_({s.department for s in tpl.stages})))}
    for s in tpl.stages:
        d = depts.get(s.department)
        if d is None or not team(db, d)[1]:
            raise StageError(422, "stage_department_empty", "A department in this template has no active AI employee",
                             department=s.department)
    rows = [TaskStage(task_id=t.id, position=i, key=s.key, department_id=depts[s.department].id, title=s.title,
                      title_ar=s.title_ar, deliver=s.deliver or None, agent_key=s.agent, status="waiting")
            for i, s in enumerate(tpl.stages)]
    db.add_all(rows)
    t.stage_template = tpl.key
    if t.status == "todo":
        t.status = "in_progress"
    db.flush()
    audit.record(db, "task.stages_set", request=request, user=user, entity_type="task", entity_id=t.id,
                 details={"code": t.code, "template": tpl.key, "stages": [f"{s.department}:{s.key}" for s in tpl.stages]})
    activate(db, t, rows[0], request=request)
    return rows[0]


def finish_active(db: Session, t: Task, how: str, *, user: User, request=None) -> tuple[TaskStage | None, TaskStage | None]:
    """Close the active stage ("done" or "skipped") and start the next one. Returns (closed stage, next stage or None)."""
    st = active_stage(db, t)
    if st is None:
        raise StageError(409, "no_active_stage", "This task has no current stage")
    st.status, st.finished_at = how, _now()
    nxt = db.scalar(select(TaskStage).where(TaskStage.task_id == t.id, TaskStage.status == "waiting", TaskStage.position > st.position)
                    .order_by(TaskStage.position).limit(1))
    audit.record(db, "task.stage_done" if how == "done" else "task.stage_skipped", request=request, user=user,
                 entity_type="task", entity_id=t.id,
                 details={"code": t.code, "stage": st.key, "title": st.title, "position": st.position + 1,
                          "next": nxt.key if nxt else None})
    db.flush()
    if nxt is not None:
        activate(db, t, nxt, request=request)
    return st, nxt


def remove_stages(db: Session, t: Task, *, user: User, request=None) -> None:
    from app.api.v1.task_outputs import _open_output

    rows = stages_of(db, t)
    if not rows:
        raise StageError(404, "no_stages", "This task has no stages")
    if _open_output(db, t) is not None:
        raise StageError(409, "output_in_progress", "Wait for the current output first")
    for r in rows:
        db.delete(r)
    tpl, t.stage_template = t.stage_template, None
    audit.record(db, "task.stages_removed", request=request, user=user, entity_type="task", entity_id=t.id,
                 details={"code": t.code, "template": tpl, "done": sum(1 for r in rows if r.status == "done")})
    db.flush()


# ---------- views ----------

def _dept_ref(d: Department | None) -> dict | None:
    return {"key": d.key, "name": d.name_en, "name_ar": d.name_ar} if d else None


def view(db: Session, t: Task) -> dict[str, Any] | None:
    rows = stages_of(db, t)
    if not rows:
        return None
    depts = {d.id: d for d in db.scalars(select(Department).where(Department.id.in_({r.department_id for r in rows if r.department_id})))}
    agents = {a.id: a for a in db.scalars(select(Agent).where(Agent.id.in_({r.agent_id for r in rows if r.agent_id})))}
    tpl = templates().get(t.stage_template or "")
    current = next((r for r in rows if r.status == "active"), None)
    return {
        "template": {"key": t.stage_template, "name": tpl.name if tpl else t.stage_template, "name_ar": tpl.name_ar if tpl else None},
        "current": current.position if current else None,
        "finished": current is None and all(r.status in ("done", "skipped") for r in rows),
        "stages": [{"id": str(r.id), "key": r.key, "position": r.position, "title": r.title, "title_ar": r.title_ar,
                    "deliver": r.deliver, "status": r.status, "department": _dept_ref(depts.get(r.department_id)),
                    "agent": ({"id": str(a.id), "key": a.key, "name": a.name, "name_ar": a.name_ar} if (a := agents.get(r.agent_id)) else None),
                    "started_at": r.started_at, "finished_at": r.finished_at} for r in rows],
    }


def briefs(db: Session, task_ids: list) -> dict:
    """task id → {"number", "of", "title", "title_ar", "department"} for the stage each task is at (lists)."""
    if not task_ids:
        return {}
    rows = list(db.scalars(select(TaskStage).where(TaskStage.task_id.in_(task_ids))))
    if not rows:
        return {}
    depts = {d.id: d for d in db.scalars(select(Department).where(Department.id.in_({r.department_id for r in rows if r.department_id})))}
    total: dict = {}
    for r in rows:
        total[r.task_id] = total.get(r.task_id, 0) + 1
    out = {}
    for r in rows:
        if r.status == "active":
            out[r.task_id] = {"number": r.position + 1, "of": total[r.task_id], "title": r.title, "title_ar": r.title_ar,
                              "department": _dept_ref(depts.get(r.department_id))}
    for tid, n in total.items():
        out.setdefault(tid, {"number": None, "of": n, "title": None, "title_ar": None, "department": None})
    return out


def template_list(db: Session) -> list[dict[str, Any]]:
    keys = {s.department for t in templates().values() for s in t.stages}
    depts = {d.key: d for d in db.scalars(select(Department).where(Department.key.in_(keys)))}
    ready = {k: bool(d and team(db, d)[1]) for k, d in ((k, depts.get(k)) for k in keys)}
    return [{"key": t.key, "name": t.name, "name_ar": t.name_ar, "description": t.description, "description_ar": t.description_ar,
             "ready": all(ready[s.department] for s in t.stages),
             "stages": [{"key": s.key, "title": s.title, "title_ar": s.title_ar, "department": _dept_ref(depts.get(s.department)),
                         "ready": ready[s.department]} for s in t.stages]}
            for t in templates().values()]
