"""AI employees working on tasks (Phase 12.1).

  GET  /tasks/{id}/outputs                  the AI employee, the suggestion, and every output version
  PUT  /tasks/{id}/agent                    give the task to an AI employee (or take it back)          tasks.manage
  POST /tasks/{id}/outputs                  ask for a (new) output; it is made in the background        agents.run
  POST /tasks/{id}/outputs/{oid}/review     approve / changes (with a note: a new version is made) / reject   approvals.decide
  POST /tasks/handout-overdue               suggest (and optionally give and start) AI employees for overdue tasks

Outputs are drafts made inside the platform; nothing is sent, published or changed outside it.
"""

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.work import available_agents, kick, suggest_agent_key
from app.api.v1.clients import problem, user_ref
from app.api.v1.projects import company_today
from app.api.v1.tasks import detail as task_detail
from app.api.v1.tasks import get_or_404
from app.core import audit
from app.core.deps import AuthContext, get_db, require_permission
from app.core.project_sync import after_task_change, task_state
from app.core import stages as stg
from app.models import OPEN_TASK_STATUSES, Agent, AgentTask, Task, TaskOutput, TaskStage, User

router = APIRouter(prefix="/tasks", tags=["tasks: AI employees"])
READ = require_permission("tasks.read")
MANAGE = require_permission("tasks.manage")
RUN = require_permission("agents.run")
DECIDE = require_permission("approvals.decide")
MAX_HANDOUT = 20


def _engine(request: Request):
    from app.core.database import get_engine

    return get_engine(request.app.state.settings.database_url)


def agent_ref(a: Agent | None) -> dict | None:
    return {"id": str(a.id), "key": a.key, "name": a.name, "name_ar": a.name_ar} if a else None


def output_out(o: TaskOutput, at: AgentTask | None, agents: dict, users: dict, stage_rows: dict | None = None) -> dict[str, Any]:
    rep = (at.report or {}) if at else {}
    st = (stage_rows or {}).get(o.stage_id)
    checks = (at.checks or {}) if at else {}
    return {
        "id": str(o.id), "version": o.version, "status": o.status, "agent": agent_ref(agents.get(o.agent_id)),
        "stage": {"id": str(st.id), "position": st.position, "title": st.title, "title_ar": st.title_ar} if st else None,
        "instructions": o.instructions, "review_note": o.review_note,
        "reviewed_by": user_ref(users[o.reviewed_by_user_id]).model_dump() if o.reviewed_by_user_id in users else None,
        "reviewed_at": o.reviewed_at, "requested_by": user_ref(users[o.requested_by_user_id]).model_dump() if o.requested_by_user_id in users else None,
        "created_at": o.created_at, "started_at": o.started_at, "finished_at": o.finished_at,
        "error_code": o.error_code, "error_message": o.error_message,
        "report": rep or None,
        "checks": {"unknown_refs": checks.get("unknown_refs") or [], "risky_code": checks.get("risky_code") or [],
                   "tools_unavailable": checks.get("tools_unavailable") or []} if at else None,
        "run": {"code": at.code, "model": at.model_used, "tokens": at.total_tokens, "seconds": round(at.latency_ms / 1000, 1) if at.latency_ms else None}
        if at else None,
    }


def outputs_view(db: Session, t: Task) -> dict[str, Any]:
    rows = list(db.scalars(select(TaskOutput).where(TaskOutput.task_id == t.id).order_by(TaskOutput.version.desc())))
    ats = {a.id: a for a in db.scalars(select(AgentTask).where(AgentTask.id.in_([r.agent_task_id for r in rows if r.agent_task_id])))}
    aids = {r.agent_id for r in rows} | {t.assignee_agent_id}
    agents = {a.id: a for a in db.scalars(select(Agent).where(Agent.id.in_({x for x in aids if x})))}
    uids = {x for r in rows for x in (r.reviewed_by_user_id, r.requested_by_user_id) if x}
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(uids)))} if uids else {}
    avail = available_agents(db)
    key, word = suggest_agent_key(t, set(avail))
    stage_rows = {r.id: r for r in db.scalars(select(TaskStage).where(TaskStage.task_id == t.id))}
    return {
        "agent": agent_ref(agents.get(t.assignee_agent_id) or (db.get(Agent, t.assignee_agent_id) if t.assignee_agent_id else None)),
        "suggestion": {"agent": agent_ref(avail[key]), "because": word} if key else None,
        "available": [agent_ref(a) for a in sorted(avail.values(), key=lambda a: a.name)],
        "outputs": [output_out(r, ats.get(r.agent_task_id), agents, users, stage_rows) for r in rows],
        "stages": stg.view(db, t),   # Phase 12.4
    }


def _open_output(db: Session, t: Task) -> TaskOutput | None:
    return db.scalar(select(TaskOutput).where(TaskOutput.task_id == t.id, TaskOutput.status.in_(("queued", "running"))))


def queue_output(db: Session, t: Task, agent: Agent, user: User, instructions: str | None, request: Request | None) -> TaskOutput:
    version = (db.scalar(select(func.max(TaskOutput.version)).where(TaskOutput.task_id == t.id)) or 0) + 1
    st = stg.active_stage(db, t)
    out = TaskOutput(task_id=t.id, version=version, agent_id=agent.id, status="queued", instructions=instructions,
                     requested_by_user_id=user.id, stage_id=st.id if st else None)
    db.add(out)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise problem(409, "output_in_progress", "An output for this task is already waiting or being made") from None
    audit.record(db, "task.output_requested", request=request, user=user, entity_type="task", entity_id=t.id,
                 details={"code": t.code, "version": version, "agent": agent.key, "instructions": (instructions or "")[:500] or None,
                          **({"stage": st.key} if st else {})})
    return out


# ---------- endpoints ----------

@router.get("/{task_id}/outputs", summary="The AI employee on a task and its outputs")
def list_outputs(task_id: str, _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict:
    return outputs_view(db, get_or_404(db, task_id))


class AgentIn(BaseModel):
    agent_id: uuid.UUID | None


@router.put("/{task_id}/agent", summary="Give the task to an AI employee (null takes it back)")
def set_agent(task_id: str, body: AgentIn, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    t = get_or_404(db, task_id)
    agent = None
    if body.agent_id is not None:
        agent = db.get(Agent, body.agent_id)
        if agent is None or agent.key not in available_agents(db):
            raise problem(422, "agent_not_available", "Choose an active AI employee", "agent_id")
    if _open_output(db, t) is not None and agent is not None and agent.id != t.assignee_agent_id:
        raise problem(409, "output_in_progress", "Wait for the current output before changing the AI employee")
    before = str(t.assignee_agent_id) if t.assignee_agent_id else None
    t.assignee_agent_id = agent.id if agent else None
    if (st := stg.active_stage(db, t)) is not None:   # the current stage follows the CEO's choice
        st.agent_id = t.assignee_agent_id
    audit.record(db, "task.agent_assigned", request=request, user=auth.user, entity_type="task", entity_id=t.id,
                 details={"code": t.code, "before": before, "agent": agent.key if agent else None})
    db.commit()
    return task_detail(db, t)


class OutputIn(BaseModel):
    instructions: str | None = Field(None, max_length=3000)

    _s = field_validator("instructions", mode="before")(lambda cls, v: (v.strip() or None) if isinstance(v, str) else v)


@router.post("/{task_id}/outputs", status_code=202, summary="Ask the AI employee for an output (made in the background)")
def request_output(task_id: str, body: OutputIn, request: Request, auth: AuthContext = Depends(RUN), db: Session = Depends(get_db)) -> dict:
    t = get_or_404(db, task_id)
    if t.status == "done":
        raise problem(409, "task_done", "This task is done; reopen it first")
    if t.assignee_agent_id is None:
        raise problem(422, "no_agent", "Give the task to an AI employee first")
    agent = db.get(Agent, t.assignee_agent_id)
    if agent is None or agent.key not in available_agents(db):
        raise problem(409, "agent_not_available", "This AI employee is not active")
    s = request.app.state.settings
    if s.ai_provider == "none":
        raise problem(409, "ai_not_configured", "No AI provider is configured (AI_PROVIDER in .env)")
    queue_output(db, t, agent, auth.user, body.instructions, request)
    db.commit()
    kick(_engine(request), s)
    return outputs_view(db, t)


class ReviewIn(BaseModel):
    decision: Literal["approve", "changes", "reject"]
    note: str | None = Field(None, max_length=3000)
    close_task: bool = False     # approve and mark the task done
    start_next: bool = True      # Phase 12.4: approving a stage's output starts the next stage's output (uses AI)

    _s = field_validator("note", mode="before")(lambda cls, v: (v.strip() or None) if isinstance(v, str) else v)


@router.post("/{task_id}/outputs/{output_id}/review", summary="Approve, send back with a note, or reject an output")
def review_output(task_id: str, output_id: uuid.UUID, body: ReviewIn, request: Request, auth: AuthContext = Depends(DECIDE),
                  db: Session = Depends(get_db)) -> dict:
    from datetime import datetime, timezone

    t = get_or_404(db, task_id)
    out = db.get(TaskOutput, output_id)
    if out is None or out.task_id != t.id:
        raise problem(404, "output_not_found", "Output not found")
    if out.status != "ready":
        raise problem(409, "output_not_ready", "Only an output that is ready can be reviewed")
    if body.decision == "changes" and not body.note:
        raise problem(422, "note_required", "Write what should change", "note")
    now = datetime.now(timezone.utc)
    out.status = {"approve": "approved", "changes": "changes_requested", "reject": "rejected"}[body.decision]
    out.review_note, out.reviewed_by_user_id, out.reviewed_at = body.note, auth.user.id, now
    closed = False
    state = task_state(t)
    # Phase 12.4: approving the current stage's output hands the task to the next stage's department
    stage = stg.active_stage(db, t)
    handed = None
    if body.decision == "approve" and stage is not None and out.stage_id == stage.id:
        _, handed = stg.finish_active(db, t, "done", user=auth.user, request=request)
    staged_open = handed is not None
    if body.decision == "approve" and body.close_task and t.status != "done" and not staged_open:
        t.status, t.completed_at, closed = "done", now, True
    audit.record(db, "task.output_reviewed", request=request, user=auth.user, entity_type="task", entity_id=t.id,
                 details={"code": t.code, "version": out.version, "decision": out.status, "note": (body.note or "")[:500] or None,
                          "task_closed": closed, **({"stage": stage.key} if stage is not None and out.stage_id == stage.id else {}),
                          **({"handed_to": handed.key} if handed is not None else {})})
    db.flush()
    if closed:  # the project follows (milestone done, "ready to close")
        after_task_change(db, t, before=state, request=request, actor=auth.user)
    again = False
    if (handed is not None and body.start_next and auth.can("agents.run") and t.assignee_agent_id is not None
            and request.app.state.settings.ai_provider != "none"):
        nxt_agent = db.get(Agent, t.assignee_agent_id)
        if nxt_agent is not None and nxt_agent.key in available_agents(db):
            queue_output(db, t, nxt_agent, auth.user, None, request)
            again = True
    if body.decision == "changes":  # the same AI employee makes the next version with the note
        agent = db.get(Agent, out.agent_id) if out.agent_id else None
        if agent is not None and agent.key in available_agents(db) and t.status != "done":
            queue_output(db, t, agent, auth.user, body.note, request)
            again = True
    db.commit()
    if again:
        kick(_engine(request), request.app.state.settings)
    return outputs_view(db, t)


class HandoutIn(BaseModel):
    apply: bool = False           # give the suggested AI employees to the tasks
    run: bool = False             # and ask each for an output now (uses AI)
    task_ids: list[uuid.UUID] | None = Field(None, max_length=MAX_HANDOUT)   # only these (from the preview)
    project_id: uuid.UUID | None = None   # Phase 12.2: a project's open tasks (overdue or not) instead of all overdue ones


@router.post("/handout-overdue", summary="Suggest AI employees for overdue open tasks (or one project's open tasks); optionally give and start")
def handout_overdue(body: HandoutIn, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    if body.run and not auth.can("agents.run"):
        raise problem(403, "forbidden", "You may not start AI employees")
    today = company_today()
    q = (select(Task).where(Task.status.in_(OPEN_TASK_STATUSES), Task.due_date < today, Task.assignee_agent_id.is_(None))
         .order_by(Task.due_date, Task.number).limit(MAX_HANDOUT))
    if body.project_id:
        q = (select(Task).where(Task.project_id == body.project_id, Task.status.in_(OPEN_TASK_STATUSES), Task.assignee_agent_id.is_(None))
             .order_by(Task.due_date.nulls_last(), Task.position, Task.number).limit(MAX_HANDOUT))
    if body.task_ids:
        q = select(Task).where(Task.id.in_(body.task_ids), Task.status.in_(OPEN_TASK_STATUSES)).order_by(Task.due_date, Task.number)
    tasks = list(db.scalars(q))
    avail = available_agents(db)
    rows = []
    for t in tasks:
        key, word = suggest_agent_key(t, set(avail))
        rows.append({"task": {"id": str(t.id), "code": t.code, "title": t.title, "due_date": t.due_date},
                     "agent": agent_ref(avail.get(key)) if key else None, "because": word, "assigned": False, "started": False})
    if body.apply:
        started = 0
        for t, r in zip(tasks, rows):
            if r["agent"] is None:
                continue
            agent = avail[r["agent"]["key"]]
            if t.assignee_agent_id is not None:  # already someone's: that employee keeps it
                agent = db.get(Agent, t.assignee_agent_id) or agent
            if t.assignee_agent_id is None:
                t.assignee_agent_id = agent.id
                r["assigned"] = True
                audit.record(db, "task.agent_assigned", request=request, user=auth.user, entity_type="task", entity_id=t.id,
                             details={"code": t.code, "before": None, "agent": agent.key, "handout": True})
            if body.run and request.app.state.settings.ai_provider != "none" and agent.key in avail and _open_output(db, t) is None:
                queue_output(db, t, agent, auth.user, None, request)
                r["started"] = True
                started += 1
        db.commit()
        if started:
            kick(_engine(request), request.app.state.settings)
    return {"tasks": rows}
