"""Workflows (Phase 8). View: workflows.read · Turn on/off, schedule, run, retry, cancel: workflows.manage.

Turning a workflow on or running it needs agents.run too when it gives tasks to AI employees: a
scheduled run acts for the person who turned it on. A workflow never runs twice at the same time
(no double work, no double tokens). Runs execute in the background worker.
"""

import uuid
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.clients import UserRef, problem, user_ref
from app.core import audit
from app.core.approvals import ApprovalError, cancel as cancel_approval, get_controls
from app.core.config import Settings
from app.core.deps import AuthContext, get_db, require_permission
from app.models import ACTIVE_RUN_STATUSES, RUN_STATUSES, AgentTask, ApprovalRequest, User, Workflow, WorkflowRun, WorkflowRunStep
from app.workflows.definitions import AgentTaskStep, parse_steps
from app.workflows.worker import next_slot, start_run

router = APIRouter(prefix="/workflows", tags=["workflows"])
READ = require_permission("workflows.read")
MANAGE = require_permission("workflows.manage")


def app_settings(request: Request) -> Settings:
    return request.app.state.settings


def poke(request: Request) -> None:
    w = getattr(request.app.state, "workflow_worker", None)
    if w is not None:
        w.poke()


# ---------- schemas ----------

class RunRef(BaseModel):
    id: str
    code: str
    status: str
    trigger: str
    created_at: datetime
    finished_at: datetime | None
    error_code: str | None


class WorkflowItem(BaseModel):
    key: str
    name: str
    name_ar: str | None
    description: str | None
    description_ar: str | None
    trigger: str
    trigger_time: str | None
    trigger_weekday: int | None
    trigger_monthday: int | None
    enabled: bool
    built_in: bool
    owner: UserRef | None
    steps_count: int
    next_run_at: datetime | None
    last_run: RunRef | None
    active_run: RunRef | None


class WorkflowDetail(WorkflowItem):
    steps: list[dict[str, Any]]
    runs: list[RunRef]


class WorkflowUpdate(BaseModel):
    enabled: bool | None = None
    trigger: Literal["manual", "daily", "weekly", "monthly"] | None = None
    trigger_time: str | None = Field(None, pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
    trigger_weekday: int | None = Field(None, ge=0, le=6)
    trigger_monthday: int | None = Field(None, ge=1, le=28)


class StepView(BaseModel):
    key: str
    type: str
    position: int
    title: dict[str, str]
    status: str               # pending / running / waiting / succeeded / failed / skipped
    attempts: int
    retries: int
    output: dict[str, Any]
    errors: list[dict[str, Any]]
    error_code: str | None
    error_message: str | None
    started_at: datetime | None
    finished_at: datetime | None
    agent_task: dict[str, str] | None
    approval: dict[str, str] | None
    use_tools: bool | None = None


class RunDetail(RunRef):
    workflow_key: str
    workflow_name: str
    workflow_name_ar: str | None
    scheduled_for: datetime | None
    requested_by: UserRef | None
    current_step: str | None
    next_attempt_at: datetime | None
    error_message: str | None
    started_at: datetime | None
    steps: list[StepView]


class RunPage(BaseModel):
    items: list[RunDetail]
    total: int
    limit: int
    offset: int


class EngineState(BaseModel):
    worker_running: bool
    last_tick_at: datetime | None
    last_error: str | None
    poll_seconds: int
    emergency_stop: bool


# ---------- helpers ----------

def run_ref(r: WorkflowRun | None) -> dict | None:
    if r is None:
        return None
    return dict(id=str(r.id), code=r.code, status=r.status, trigger=r.trigger, created_at=r.created_at, finished_at=r.finished_at, error_code=r.error_code)


def wf_item(db: Session, wf: Workflow, s: Settings) -> dict[str, Any]:
    last = db.scalar(select(WorkflowRun).where(WorkflowRun.workflow_id == wf.id).order_by(WorkflowRun.created_at.desc()).limit(1))
    active = db.scalar(select(WorkflowRun).where(WorkflowRun.workflow_id == wf.id, WorkflowRun.status.in_(ACTIVE_RUN_STATUSES))
                       .order_by(WorkflowRun.created_at.desc()).limit(1))
    owner = db.get(User, wf.owner_user_id) if wf.owner_user_id else None
    nxt = next_slot(wf, s, datetime.now(timezone.utc)) if wf.enabled else None
    return dict(key=wf.key, name=wf.name, name_ar=wf.name_ar, description=wf.description, description_ar=wf.description_ar,
                trigger=wf.trigger, trigger_time=wf.trigger_time, trigger_weekday=wf.trigger_weekday, trigger_monthday=wf.trigger_monthday, enabled=wf.enabled,
                built_in=wf.built_in, owner=user_ref(owner), steps_count=len(wf.steps or []), next_run_at=nxt,
                last_run=run_ref(last), active_run=run_ref(active))


def get_wf(db: Session, key: str) -> Workflow:
    wf = db.scalar(select(Workflow).where(Workflow.key == key))
    if wf is None:
        raise problem(404, "not_found", "Workflow not found")
    return wf


def get_run(db: Session, run_id: str) -> WorkflowRun:
    try:
        rid = uuid.UUID(run_id)
    except ValueError:
        raise problem(404, "not_found", "Run not found") from None
    run = db.get(WorkflowRun, rid)
    if run is None:
        raise problem(404, "not_found", "Run not found")
    return run


def needs_agents(wf_steps: list[dict]) -> bool:
    return any(isinstance(s, AgentTaskStep) for s in parse_steps(wf_steps))


# Phase 11.1: steps the platform does with money data, and the permission the owner needs for them
STEP_PERMISSIONS = {"finance_check": "invoices.read", "monthly_invoices": "invoices.manage", "team_leads": "tasks.manage", "leads_report": "leads.read"}


def needs_permissions(wf_steps: list[dict]) -> set[str]:
    return {STEP_PERMISSIONS[s.type] for s in parse_steps(wf_steps) if s.type in STEP_PERMISSIONS}


def run_detail(db: Session, run: WorkflowRun) -> dict[str, Any]:
    defs = parse_steps(run.steps)
    rows = {r.step_key: r for r in db.scalars(select(WorkflowRunStep).where(WorkflowRunStep.run_id == run.id))}
    tasks = {t.id: t for t in db.scalars(select(AgentTask).where(AgentTask.id.in_({r.agent_task_id for r in rows.values() if r.agent_task_id})))}
    approvals = {a.id: a for a in db.scalars(select(ApprovalRequest).where(ApprovalRequest.id.in_({r.approval_id for r in rows.values() if r.approval_id})))}
    wf = db.get(Workflow, run.workflow_id) if run.workflow_id else None
    steps = []
    for i, d in enumerate(defs):
        r = rows.get(d.key)
        t = tasks.get(r.agent_task_id) if r and r.agent_task_id else None
        a = approvals.get(r.approval_id) if r and r.approval_id else None
        steps.append(dict(
            key=d.key, type=d.type, position=i, title={"en": d.title.en, "ar": d.title.ar}, status=r.status if r else "pending",
            attempts=r.attempts if r else 0, retries=d.retries, output=r.output if r else {}, errors=r.errors if r else [],
            error_code=r.error_code if r else None, error_message=r.error_message if r else None,
            started_at=r.started_at if r else None, finished_at=r.finished_at if r else None,
            agent_task={"id": str(t.id), "code": t.code, "agent_key": d.agent if isinstance(d, AgentTaskStep) else "", "status": t.status} if t else None,
            approval={"id": str(a.id), "code": a.code, "status": a.status} if a else None,
            use_tools=d.use_tools if isinstance(d, AgentTaskStep) else None,
        ))
    requester = db.get(User, run.requested_by_user_id) if run.requested_by_user_id else None
    return {**run_ref(run), "workflow_key": run.workflow_key, "workflow_name": run.workflow_name, "workflow_name_ar": wf.name_ar if wf else None,
            "scheduled_for": run.scheduled_for, "requested_by": user_ref(requester), "current_step": run.current_step,
            "next_attempt_at": run.next_attempt_at, "error_message": run.error_message, "started_at": run.started_at, "steps": steps}


# ---------- endpoints (fixed paths first) ----------

@router.get("", response_model=list[WorkflowItem], summary="Workflows with their schedule, next and last run")
def list_workflows(_: AuthContext = Depends(READ), db: Session = Depends(get_db), s: Settings = Depends(app_settings)) -> list[dict]:
    return [wf_item(db, wf, s) for wf in db.scalars(select(Workflow).order_by(Workflow.built_in.desc(), Workflow.name))]


@router.get("/engine", response_model=EngineState, summary="Is the background worker running")
def engine_state(request: Request, _: AuthContext = Depends(READ), db: Session = Depends(get_db), s: Settings = Depends(app_settings)) -> dict:
    w = getattr(request.app.state, "workflow_worker", None)
    return {"worker_running": w is not None, "last_tick_at": w.last_tick_at if w else None, "last_error": w.last_error if w else None,
            "poll_seconds": s.workflow_poll_seconds, "emergency_stop": get_controls(db).emergency_stop}


@router.get("/runs", response_model=RunPage, summary="Runs, newest first")
def list_runs(workflow: str | None = Query(None, max_length=50), status: str | None = Query(None),
              limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
              _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict:
    q = select(WorkflowRun)
    if workflow:
        q = q.where(WorkflowRun.workflow_key == workflow)
    if status:
        wanted = [x.strip() for x in status.split(",") if x.strip()]
        if any(x not in RUN_STATUSES for x in wanted):
            raise problem(422, "invalid_status", "Unknown status", "status")
        q = q.where(WorkflowRun.status.in_(wanted))
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(q.order_by(WorkflowRun.created_at.desc(), WorkflowRun.number.desc()).limit(limit).offset(offset))
    return {"items": [run_detail(db, r) for r in rows], "total": total, "limit": limit, "offset": offset}


@router.get("/runs/{run_id}", response_model=RunDetail, summary="A run with every step, its output, attempts and links")
def get_run_detail(run_id: str, _: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict:
    return run_detail(db, get_run(db, run_id))


@router.post("/runs/{run_id}/cancel", response_model=RunDetail, summary="Stop a run that is waiting (queued, retry or approval)")
def cancel_run(run_id: str, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    run = get_run(db, run_id)
    if run.status == "running":
        raise problem(409, "run_running", "The run is working right now; cancel it when it waits")
    if run.status not in ACTIVE_RUN_STATUSES:
        raise problem(409, "run_finished", "This run already finished")
    for row in db.scalars(select(WorkflowRunStep).where(WorkflowRunStep.run_id == run.id, WorkflowRunStep.status == "waiting")):
        a = db.get(ApprovalRequest, row.approval_id) if row.approval_id else None
        if a is not None and a.status == "pending":
            try:
                cancel_approval(db, a, user=auth.user, note="Workflow run cancelled", request=request)
            except ApprovalError:
                pass
        row.status, row.error_code, row.error_message = "failed", "cancelled", "The run was cancelled"
    run.status, run.finished_at, run.next_attempt_at, run.claimed_at = "cancelled", datetime.now(timezone.utc), None, None
    audit.record(db, "workflow.run_cancelled", request=request, user=auth.user, entity_type="workflow_run", entity_id=run.id,
                 details={"code": run.code, "workflow": run.workflow_key})
    db.commit()
    return run_detail(db, run)


@router.post("/runs/{run_id}/retry", response_model=RunDetail, summary="Try a failed run again from the step that failed")
def retry_run(run_id: str, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    run = get_run(db, run_id)
    if run.status != "failed":
        raise problem(409, "run_not_failed", "Only a failed run can be tried again")
    if needs_agents(run.steps) and not auth.can("agents.run"):
        raise problem(403, "permission_denied", "Giving tasks to AI employees needs agents.run")
    busy = db.scalar(select(WorkflowRun.id).where(WorkflowRun.workflow_key == run.workflow_key, WorkflowRun.id != run.id,
                                                  WorkflowRun.status.in_(ACTIVE_RUN_STATUSES)))
    if busy:
        raise problem(409, "workflow_already_running", "Another run of this workflow is in progress")
    run.status, run.finished_at, run.error_code, run.error_message = "queued", None, None, None
    audit.record(db, "workflow.run_retried", request=request, user=auth.user, entity_type="workflow_run", entity_id=run.id,
                 details={"code": run.code, "workflow": run.workflow_key, "from_step": run.current_step})
    db.commit()
    poke(request)
    return run_detail(db, run)


@router.get("/{key}", response_model=WorkflowDetail, summary="A workflow: its steps and recent runs")
def get_workflow(key: str, _: AuthContext = Depends(READ), db: Session = Depends(get_db), s: Settings = Depends(app_settings)) -> dict:
    wf = get_wf(db, key)
    runs = db.scalars(select(WorkflowRun).where(WorkflowRun.workflow_id == wf.id).order_by(WorkflowRun.created_at.desc()).limit(10))
    steps = [st.model_dump() for st in parse_steps(wf.steps)]
    return {**wf_item(db, wf, s), "steps": steps, "runs": [run_ref(r) for r in runs]}


@router.patch("/{key}", response_model=WorkflowDetail, summary="Turn on or off; change the schedule")
def update_workflow(key: str, body: WorkflowUpdate, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db),
                    s: Settings = Depends(app_settings)) -> dict:
    wf = get_wf(db, key)
    sent = body.model_fields_set
    before = {"enabled": wf.enabled, "trigger": wf.trigger, "trigger_time": wf.trigger_time, "trigger_weekday": wf.trigger_weekday,
              "trigger_monthday": wf.trigger_monthday}
    trigger = body.trigger if "trigger" in sent and body.trigger else wf.trigger
    time_ = body.trigger_time if "trigger_time" in sent and body.trigger_time else wf.trigger_time
    weekday = body.trigger_weekday if "trigger_weekday" in sent else wf.trigger_weekday
    monthday = body.trigger_monthday if "trigger_monthday" in sent else wf.trigger_monthday
    if trigger in ("daily", "weekly", "monthly") and not time_:
        raise problem(422, "time_required", "Choose the time", "trigger_time")
    if trigger == "weekly" and weekday is None:
        raise problem(422, "weekday_required", "Choose the day", "trigger_weekday")
    if trigger == "monthly" and monthday is None:
        raise problem(422, "monthday_required", "Choose the day of the month (1–28)", "trigger_monthday")
    if body.enabled and needs_agents(wf.steps) and not auth.can("agents.run"):
        raise problem(403, "permission_denied", "This workflow gives tasks to AI employees: turning it on needs agents.run")
    missing = sorted(p for p in needs_permissions(wf.steps) if not auth.can(p)) if body.enabled else []
    if missing:
        raise problem(403, "permission_denied", f"This workflow works with invoices: turning it on needs {', '.join(missing)}")
    wf.trigger, wf.trigger_time, wf.trigger_weekday = trigger, time_, (weekday if trigger == "weekly" else wf.trigger_weekday)
    wf.trigger_monthday = monthday if trigger == "monthly" else wf.trigger_monthday
    if "enabled" in sent and body.enabled is not None and body.enabled != wf.enabled:
        wf.enabled = body.enabled
        if body.enabled:  # scheduled runs act for the person who turns it on, from now on (no catching up)
            wf.owner_user_id, wf.enabled_at = auth.user.id, datetime.now(timezone.utc)
    after = {"enabled": wf.enabled, "trigger": wf.trigger, "trigger_time": wf.trigger_time, "trigger_weekday": wf.trigger_weekday,
             "trigger_monthday": wf.trigger_monthday}
    changes = {k: [before[k], after[k]] for k in after if before[k] != after[k]}
    if changes:
        action = "workflow.updated"
        if "enabled" in changes:  # turning it on or off is what matters, even with a schedule change
            action = "workflow.enabled" if wf.enabled else "workflow.disabled"
        audit.record(db, action, request=request, user=auth.user, entity_type="workflow", entity_id=wf.id, details={"key": wf.key, "changes": changes})
    db.commit()
    return get_workflow(key, auth, db, s)


@router.post("/{key}/run", response_model=RunDetail, status_code=201, summary="Run now (in the background)")
def run_now(key: str, request: Request, auth: AuthContext = Depends(MANAGE), db: Session = Depends(get_db)) -> dict:
    wf = get_wf(db, key)
    if needs_agents(wf.steps) and not auth.can("agents.run"):
        raise problem(403, "permission_denied", "This workflow gives tasks to AI employees: running it needs agents.run")
    busy = db.scalar(select(WorkflowRun).where(WorkflowRun.workflow_id == wf.id, WorkflowRun.status.in_(ACTIVE_RUN_STATUSES)).limit(1))
    if busy is not None:
        raise problem(409, "workflow_already_running", f"{busy.code} of this workflow is still in progress")
    run = start_run(db, wf, user=auth.user)
    audit.record(db, "workflow.run_started", request=request, user=auth.user, entity_type="workflow_run", entity_id=run.id,
                 details={"code": run.code, "workflow": wf.key, "trigger": "manual"})
    db.commit()
    poke(request)
    return run_detail(db, run)
