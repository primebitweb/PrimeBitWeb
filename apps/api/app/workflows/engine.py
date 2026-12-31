"""Workflow execution with LangGraph (Phase 8).

Each run is a LangGraph graph built from the run's own copy of the steps, one node per step, in
order. LangGraph's PostgreSQL checkpointer (thread id = run id) keeps the run's progress, so:
- an approval checkpoint calls `interrupt()`: the run waits; after the decision it is resumed with
  `Command(resume=...)` and continues with the next step;
- a step that fails for a temporary reason is retried later with `invoke(None)`: LangGraph re-runs
  only the failed step, never the ones that already finished.
LangGraph re-runs a step from its start when resuming it, so every step first looks at its own row
(workflow_run_steps) and never creates the same task, approval or announcement twice.

Every step writes its status, output, attempts and errors to workflow_run_steps as it goes.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any, TypedDict

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from psycopg import Connection
from psycopg.rows import dict_row
from sqlalchemy import select
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session

from app.ai.runtime import AgentRunError, run_task
from app.core.approvals import ApprovalError, consume_approval, create_request
from app.core.config import Settings
from app.core.notify import _allowed, notify, users_with_permission
from app.models import Agent, ApprovalRequest, User, Workflow, WorkflowRun, WorkflowRunStep
from app.workflows import finance
from app.workflows.definitions import (
    RETRY_DELAYS_SECONDS,
    RETRYABLE,
    AgentTaskStep,
    AnnounceStep,
    ApprovalStep,
    FinanceCheckStep,
    TeamLeadsStep,
    LeadsReportStep,
    MonthlyInvoicesStep,
    NotifyStep,
    Step,
    condition_met,
    parse_steps,
    render,
)

logger = logging.getLogger("app.workflows")


class StepFailed(Exception):
    def __init__(self, code: str, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.code, self.message, self.retryable = code, message, retryable


class RunStopped(Exception):
    """The run ends without error (an approval was rejected, withdrawn or expired)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def _merge(a: dict, b: dict) -> dict:
    return {**(a or {}), **(b or {})}


class State(TypedDict):
    outputs: Annotated[dict[str, Any], _merge]


@dataclass
class RunContext:
    engine: Engine
    settings: Settings
    run_id: Any


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def checkpoint_dsn(database_url: str) -> str:
    """psycopg wants postgresql://, SQLAlchemy URLs say postgresql+psycopg://."""
    return make_url(database_url).set(drivername="postgresql").render_as_string(hide_password=False)


def setup_checkpointer(database_url: str) -> None:
    """Create LangGraph's checkpoint tables (idempotent). Called by db-init."""
    with Connection.connect(checkpoint_dsn(database_url), autocommit=True, prepare_threshold=0, row_factory=dict_row) as conn:
        PostgresSaver(conn).setup()


# ---------- steps ----------

def _user_can(db: Session, user: User | None, permission: str) -> bool:
    return user is not None and user.is_active and bool(_allowed(db, {user.id}, permission))


def _step_row(db: Session, run: WorkflowRun, step: Step, position: int) -> WorkflowRunStep:
    row = db.scalar(select(WorkflowRunStep).where(WorkflowRunStep.run_id == run.id, WorkflowRunStep.step_key == step.key))
    if row is None:
        row = WorkflowRunStep(run_id=run.id, step_key=step.key, step_type=step.type, position=position, status="running", attempts=0)
        db.add(row)
        db.flush()
    return row


def _agent_task(db: Session, ctx: RunContext, run: WorkflowRun, step: AgentTaskStep, outputs: dict, row: WorkflowRunStep, owner: User) -> dict:
    if not _user_can(db, owner, "agents.run"):
        raise StepFailed("owner_not_permitted", "The person this workflow runs for can no longer give tasks to AI employees")
    agent = db.scalar(select(Agent).where(Agent.key == step.agent))
    if agent is None:
        raise StepFailed("agent_not_found", f"AI employee {step.agent} not found")
    today = now_utc().astimezone(ctx.settings.company_tz).date()
    question = render(step.question, outputs, today=today, workflow=run.workflow_name)[:2000] if step.kind == "question" else None
    try:
        task = run_task(db, agent, kind=step.kind, question=question, user=owner, settings=ctx.settings, use_tools=step.use_tools)
    except AgentRunError as e:
        raise StepFailed(e.code, e.message, retryable=e.code in RETRYABLE) from None
    row.agent_task_id = task.id
    if task.status != "succeeded":
        db.commit()
        raise StepFailed(task.error_code or "task_failed", task.error_message or "The task failed", retryable=(task.error_code in RETRYABLE))
    r = task.report or {}
    return {"task_id": str(task.id), "task_code": task.code, "summary": r.get("summary"), "answer": r.get("answer"),
            "priorities": r.get("priorities") or [], "deadlines": r.get("deadlines") or [], "escalations": r.get("escalations") or [],
            "risks": r.get("risks") or [], "escalations_count": len(r.get("escalations") or []),
            "unknown_refs": len((task.checks or {}).get("unknown_refs", [])),
            # Project Manager (Phase 9): projects that are not on track, and blockers
            "projects_at_risk": [{"title": p.get("name") or p.get("ref") or "", "ref": p.get("ref")}
                                 for p in r.get("projects") or [] if p.get("health") != "on_track"],
            "projects_at_risk_count": sum(1 for p in r.get("projects") or [] if p.get("health") != "on_track"),
            "blockers": r.get("blockers") or [],
            # Sales Manager (Phase 9.2): follow-ups that are due, as "lead: what to do"
            "follow_ups": [{"title": f"{f.get('name')}: {f.get('next_step')}".rstrip(": ")} for f in r.get("follow_ups") or []],
            "follow_ups_count": len(r.get("follow_ups") or [])}


def _recipients(db: Session, to: str, owner: User | None) -> list[User]:
    if to == "owner":
        return [owner] if owner is not None and owner.is_active else []
    return users_with_permission(db, to.split(":", 1)[1])


def _notify(db: Session, ctx: RunContext, run: WorkflowRun, step: NotifyStep, outputs: dict, owner: User | None) -> dict:
    today = now_utc().astimezone(ctx.settings.company_tz).date()
    msg = {lang: render(step.message.pick(lang), outputs, today=today, workflow=run.workflow_name)[:1000] for lang in ("en", "ar")}
    users = _recipients(db, step.to, owner)
    name_ar = db.scalar(select(Workflow.name_ar).where(Workflow.id == run.workflow_id)) if run.workflow_id else None
    sent = notify(db, users, "workflow.notice", title=msg["en"][:200], params={"workflow": run.workflow_name, "workflow_ar": name_ar, "code": run.code,
                  "message_en": msg["en"], "message_ar": msg["ar"]}, link=f"/workflows/runs/{run.id}", entity=("workflow_run", run.id))
    return {"recipients": sent, "message_en": msg["en"], "message_ar": msg["ar"]}


def _approval(db: Session, ctx: RunContext, run: WorkflowRun, step: ApprovalStep, outputs: dict, row: WorkflowRunStep, owner: User | None) -> dict:
    if row.approval_id is None:  # first time here: ask (a resumed step finds its request and does not ask again)
        today = now_utc().astimezone(ctx.settings.company_tz).date()
        lang = owner.preferred_language if owner else "ar"
        content = render(step.content, outputs, today=today, workflow=run.workflow_name)[:4000]
        if not content:
            raise StepFailed("empty_content", "There is nothing to approve: the earlier step produced no text")
        title = render(step.request_title.pick(lang), outputs, today=today, workflow=run.workflow_name)[:200]
        try:
            req = create_request(db, action=step.action, title=title, payload={"target": "team", "content": content},
                                 requested_by_workflow_run=run, expires_in_hours=step.expires_in_hours)
        except ApprovalError as e:
            raise StepFailed(e.code, e.message) from None
        row.approval_id = req.id
        row.status = "waiting"
        row.output = {"approval_id": str(req.id), "approval_code": req.code}
        run.status = "waiting_approval"
        db.commit()
    decision = interrupt({"approval_id": str(row.approval_id)})   # waits here until the worker resumes the run
    req = db.get(ApprovalRequest, row.approval_id)
    if decision != "approved" or req is None or req.status != "approved":
        raise RunStopped(f"approval_{decision}", f"The approval request was {decision}; the workflow stopped here")
    return {"approval_id": str(req.id), "approval_code": req.code, "content": req.payload.get("content"), "decided_by": str(req.decided_by_user_id)}


def _announce(db: Session, run: WorkflowRun, step: AnnounceStep, outputs: dict) -> dict:
    src = db.scalar(select(WorkflowRunStep).where(WorkflowRunStep.run_id == run.id, WorkflowRunStep.step_key == step.approval_step))
    if src is None or src.approval_id is None:
        raise StepFailed("approval_missing", "The approval checkpoint of this step was not found")
    req = db.get(ApprovalRequest, src.approval_id)
    if req.status == "executed":  # already shared on an earlier attempt: do not share twice
        return {"approval_code": req.code, "already_shared": True}
    payload = dict(req.payload)
    try:
        consume_approval(db, req.id, action="team.announce", payload=payload, executor=f"workflow {run.code}")
    except ApprovalError as e:
        raise StepFailed(e.code, e.message, retryable=e.code == "emergency_stop_active") from None
    everyone = db.scalars(select(User).where(User.is_active.is_(True)))
    sent = notify(db, everyone, "team.announcement", title=req.title[:200], body=payload["content"][:2000],
                  params={"title": req.title, "content": payload["content"], "workflow": run.workflow_name, "code": req.code},
                  link=None, entity=("workflow_run", run.id))  # the whole message is in the notification; most of the team cannot open runs
    return {"approval_code": req.code, "recipients": sent, "content": payload["content"]}


def run_step(ctx: RunContext, step: Step, position: int, state: State) -> dict:
    outputs = state.get("outputs") or {}
    with Session(ctx.engine) as db:
        run = db.get(WorkflowRun, ctx.run_id)
        owner = db.get(User, run.requested_by_user_id) if run.requested_by_user_id else None
        row = _step_row(db, run, step, position)
        if row.status == "succeeded":  # finished before (should not happen with checkpoints, but never twice)
            return {"outputs": {step.key: row.output}}
        if not condition_met(step.when, outputs):
            row.status, row.finished_at, row.output = "skipped", now_utc(), {"skipped": True}
            db.commit()
            return {"outputs": {step.key: {"skipped": True}}}
        resuming = row.status == "waiting"
        if not resuming:
            row.attempts += 1
            row.status, row.error_code, row.error_message = "running", None, None
            row.started_at = row.started_at or now_utc()
        run.current_step = step.key
        db.commit()
        try:
            if isinstance(step, AgentTaskStep):
                out = _agent_task(db, ctx, run, step, outputs, row, owner)
            elif isinstance(step, NotifyStep):
                out = _notify(db, ctx, run, step, outputs, owner)
            elif isinstance(step, ApprovalStep):
                out = _approval(db, ctx, run, step, outputs, row, owner)
            elif isinstance(step, FinanceCheckStep):
                out = finance.check(db, ctx.settings, step, owner)
            elif isinstance(step, MonthlyInvoicesStep):
                out = finance.monthly_invoices(db, ctx.settings, owner)
            elif isinstance(step, TeamLeadsStep):
                out = _team_leads(db, ctx, owner)
            elif isinstance(step, LeadsReportStep):
                out = _leads_report(db, ctx, owner, step)
            else:
                out = _announce(db, run, step, outputs)
        except StepFailed as e:
            db.rollback()
            row = db.get(WorkflowRunStep, row.id)
            row.status, row.error_code, row.error_message = "failed", e.code, e.message[:500]
            row.errors = [*(row.errors or []), {"attempt": row.attempts, "code": e.code, "message": e.message[:300], "at": now_utc().isoformat()}]
            db.commit()
            raise
        except RunStopped as e:
            db.rollback()
            row = db.get(WorkflowRunStep, row.id)
            row.status, row.error_code, row.error_message, row.finished_at = "failed", e.code, e.message[:500], now_utc()
            db.commit()
            raise
        row = db.get(WorkflowRunStep, row.id)
        row.status, row.output, row.finished_at = "succeeded", out, now_utc()
        db.commit()
        return {"outputs": {step.key: out}}


def _team_leads(db: Session, ctx: RunContext, owner: User | None) -> dict[str, Any]:
    from app.core import team_leads
    from app.workflows.finance import _require

    _require(db, owner, "tasks.manage")
    r = team_leads.run_all(db, ctx.settings, user=owner, now=now_utc())
    db.commit()
    if r["started"]:
        from app.ai.work import kick

        kick(ctx.engine, ctx.settings)
    return {"attention": r["attention"], "assigned": r["assigned"], "started": r["started"],
            "report_en": r["report_en"], "report_ar": r["report_ar"]}


def _leads_report(db: Session, ctx: RunContext, owner: User | None, step: "LeadsReportStep") -> dict[str, Any]:
    from datetime import timedelta as _td

    from app.core.lead_report import build, summary_lines
    from app.workflows.finance import _require

    _require(db, owner, "leads.read")
    end = now_utc().astimezone(ctx.settings.company_tz).date()
    r = build(db, ctx.settings, end - _td(days=step.days - 1), end)
    busy = bool(r["totals"]["found"] or r["messages"]["sent"] or r["messages"]["waiting_approval"] or r["now"]["follow_ups_overdue"])
    return {"attention": busy, "found": r["totals"]["found"], "replied": r["totals"]["replied"], "sent": r["messages"]["sent"],
            "report_en": "\n".join(summary_lines(r, "en")), "report_ar": "\n".join(summary_lines(r, "ar"))}


def build_graph(ctx: RunContext, steps: list[Step]) -> StateGraph:
    g = StateGraph(State)
    prev = START
    for i, step in enumerate(steps):
        g.add_node(step.key, lambda state, _s=step, _i=i: run_step(ctx, _s, _i, state))
        g.add_edge(prev, step.key)
        prev = step.key
    g.add_edge(prev, END)
    return g


# ---------- running a run ----------

def _finish(db: Session, run: WorkflowRun, status: str, code: str | None = None, message: str | None = None) -> None:
    run.status = status
    run.finished_at = now_utc()
    run.error_code, run.error_message = code, (message or None) and message[:500]
    run.next_attempt_at = None
    run.claimed_at = None
    if status == "succeeded":
        run.current_step = None


def execute(ctx: RunContext, resume: str | None = None) -> str:
    """Run (or continue) one claimed run until it finishes, waits for an approval or must retry.
    `resume` is the approval decision when continuing after a checkpoint. Returns the new status."""
    with Session(ctx.engine) as db:
        run = db.get(WorkflowRun, ctx.run_id)
        steps = parse_steps(run.steps)
        started = run.started_at is None
        if started:
            run.started_at = now_utc()
        db.commit()
    graph = build_graph(ctx, steps)
    cfg = {"configurable": {"thread_id": str(ctx.run_id)}}
    with Connection.connect(checkpoint_dsn(ctx.settings.database_url), autocommit=True, prepare_threshold=0, row_factory=dict_row) as conn:
        app = graph.compile(checkpointer=PostgresSaver(conn))
        has_checkpoint = app.get_state(cfg).values != {}
        try:
            if resume is not None:
                result = app.invoke(Command(resume=resume), cfg)
            elif has_checkpoint:
                result = app.invoke(None, cfg)       # retry: only the failed step runs again
            else:
                result = app.invoke({"outputs": {}}, cfg)
            waiting = bool(result.get("__interrupt__")) if isinstance(result, dict) else False
            pending = app.get_state(cfg).next
        except StepFailed as e:
            return _after_failure(ctx, e)
        except RunStopped as e:
            with Session(ctx.engine) as db:
                run = db.get(WorkflowRun, ctx.run_id)
                _finish(db, run, "rejected", e.code, e.message)
                db.commit()
            return "rejected"
        except Exception as e:  # noqa: BLE001 - an unexpected error must not leave the run "running"
            logger.exception("workflow run %s failed unexpectedly", ctx.run_id)
            with Session(ctx.engine) as db:
                run = db.get(WorkflowRun, ctx.run_id)
                _finish(db, run, "failed", "internal_error", f"Unexpected error: {type(e).__name__}")
                db.commit()
                _tell_owner_failed(db, run)
            return "failed"
    with Session(ctx.engine) as db:
        run = db.get(WorkflowRun, ctx.run_id)
        if waiting or pending:
            run.status, run.claimed_at = "waiting_approval", None
        else:
            _finish(db, run, "succeeded")
        db.commit()
        return run.status


def _after_failure(ctx: RunContext, e: StepFailed) -> str:
    with Session(ctx.engine) as db:
        run = db.get(WorkflowRun, ctx.run_id)
        steps = {s.key: s for s in parse_steps(run.steps)}
        row = db.scalar(select(WorkflowRunStep).where(WorkflowRunStep.run_id == run.id, WorkflowRunStep.step_key == run.current_step))
        allowed = steps[run.current_step].retries if run.current_step in steps else 0
        tries = row.attempts if row else 1
        if e.retryable and tries <= allowed:
            delay = RETRY_DELAYS_SECONDS[min(tries - 1, len(RETRY_DELAYS_SECONDS) - 1)]
            run.status, run.next_attempt_at, run.claimed_at = "waiting_retry", now_utc() + timedelta(seconds=delay), None
            run.error_code, run.error_message = e.code, e.message[:500]
            db.commit()
            return "waiting_retry"
        _finish(db, run, "failed", e.code, e.message)
        db.commit()
        _tell_owner_failed(db, run)
        return "failed"


def _tell_owner_failed(db: Session, run: WorkflowRun) -> None:
    notify(db, [run.requested_by_user_id], "workflow.failed", title=f"Workflow failed: {run.workflow_name}",
           params={"workflow": run.workflow_name, "code": run.code, "error": run.error_code}, link=f"/workflows/runs/{run.id}",
           entity=("workflow_run", run.id))
    db.commit()
