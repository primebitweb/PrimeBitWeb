"""The workflow worker (Phase 8): a small thread inside the API process — no extra service.

Every few seconds `tick()`:
1. creates the run of each enabled scheduled workflow whose time has come (once per slot, never
   for slots before the workflow was turned on, no catching up on missed days);
2. queues runs whose approval was decided (to continue or to stop) and runs whose retry time came;
3. puts back runs left "running" by a process that stopped (their checkpoint makes them continue);
4. takes queued runs one by one (row lock with SKIP LOCKED: two workers never take the same run)
   and executes them. Nothing new starts while the emergency stop is on.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.approvals import expire_due, get_controls
from app.core.config import Settings
from app.models import ApprovalRequest, User, Workflow, WorkflowRun, WorkflowRunStep
from app.core.email import deliver_due
from app.workflows.engine import RunContext, execute

logger = logging.getLogger("app.workflows")
STALE_AFTER = timedelta(minutes=20)
MAX_RUNS_PER_TICK = 5


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def start_run(db: Session, wf: Workflow, *, user: User | None, trigger: str = "manual", scheduled_for: datetime | None = None) -> WorkflowRun:
    run = WorkflowRun(workflow_id=wf.id, workflow_key=wf.key, workflow_name=wf.name, steps=wf.steps, trigger=trigger,
                      scheduled_for=scheduled_for, status="queued", requested_by_user_id=user.id if user else wf.owner_user_id)
    db.add(run)
    db.flush()
    return run


def latest_slot(wf: Workflow, settings: Settings, now: datetime) -> datetime | None:
    """The most recent moment this workflow should have started (company time), or None."""
    if wf.trigger == "manual" or not wf.trigger_time:
        return None
    hh, mm = (int(x) for x in wf.trigger_time.split(":"))
    local = now.astimezone(settings.company_tz)
    slot = local.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if wf.trigger == "daily":
        if slot > local:
            slot -= timedelta(days=1)
    elif wf.trigger == "monthly":
        slot = slot.replace(day=wf.trigger_monthday or 1)
        if slot > local:  # this month's slot is still ahead: last month's
            prev = slot.replace(day=1) - timedelta(days=1)
            slot = slot.replace(year=prev.year, month=prev.month)
    else:
        slot -= timedelta(days=(local.weekday() - (wf.trigger_weekday or 0)) % 7)
        if slot > local:
            slot -= timedelta(days=7)
    return slot.astimezone(timezone.utc)


def next_slot(wf: Workflow, settings: Settings, now: datetime) -> datetime | None:
    last = latest_slot(wf, settings, now)
    if last is None:
        return None
    if wf.trigger == "monthly":
        nxt = last.astimezone(settings.company_tz)
        y, m = (nxt.year + 1, 1) if nxt.month == 12 else (nxt.year, nxt.month + 1)
        return nxt.replace(year=y, month=m).astimezone(timezone.utc)
    return last + (timedelta(days=1) if wf.trigger == "daily" else timedelta(days=7))


def schedule_due(db: Session, settings: Settings, now: datetime) -> int:
    made = 0
    for wf in db.scalars(select(Workflow).where(Workflow.enabled.is_(True), Workflow.trigger != "manual")):
        slot = latest_slot(wf, settings, now)
        if slot is None or wf.enabled_at is None or slot < wf.enabled_at:
            continue
        exists = db.scalar(select(WorkflowRun.id).where(WorkflowRun.workflow_id == wf.id, WorkflowRun.scheduled_for == slot))
        if exists:
            continue
        try:
            with db.begin_nested():
                start_run(db, wf, user=None, trigger="schedule", scheduled_for=slot)
            made += 1
        except IntegrityError:  # another worker made it first
            pass
    db.commit()
    return made


def wake_up(db: Session, now: datetime) -> list[tuple]:
    """Queue retries that are due; return (run id, decision) for runs whose approval was decided."""
    expire_due(db)
    db.execute(update(WorkflowRun).where(WorkflowRun.status == "waiting_retry", WorkflowRun.next_attempt_at <= now)
               .values(status="queued", next_attempt_at=None))
    db.execute(update(WorkflowRun).where(WorkflowRun.status == "running", WorkflowRun.claimed_at < now - STALE_AFTER)
               .values(status="queued", claimed_at=None))
    decided = []
    rows = db.execute(
        select(WorkflowRun.id, ApprovalRequest.status)
        .join(WorkflowRunStep, WorkflowRunStep.run_id == WorkflowRun.id)
        .join(ApprovalRequest, ApprovalRequest.id == WorkflowRunStep.approval_id)
        .where(WorkflowRun.status == "waiting_approval", WorkflowRunStep.status == "waiting", ApprovalRequest.status != "pending")
    ).all()
    for run_id, status in rows:
        decided.append((run_id, "approved" if status == "approved" else status))
    db.commit()
    return decided


def claim(db: Session, *, run_id=None, statuses=("queued",)) -> WorkflowRun | None:
    q = select(WorkflowRun).where(WorkflowRun.status.in_(statuses))
    if run_id is not None:
        q = q.where(WorkflowRun.id == run_id)
    run = db.scalar(q.order_by(WorkflowRun.created_at).limit(1).with_for_update(skip_locked=True))
    if run is None:
        return None
    run.status, run.claimed_at = "running", now_utc()
    db.commit()
    return run


def tick(engine: Engine, settings: Settings) -> dict[str, int]:
    """One pass of the worker. Safe to call from tests, a thread, or several processes at once."""
    stats = {"scheduled": 0, "resumed": 0, "executed": 0}
    now = now_utc()
    with Session(engine) as db:
        stats["scheduled"] = schedule_due(db, settings, now)
        decided = wake_up(db, now)
        if get_controls(db).emergency_stop:
            db.commit()
            return stats  # nothing starts or continues during the emergency stop (no email is sent either)
        db.commit()
    with Session(engine) as db:  # Phase 11.2: queued emails
        sent = deliver_due(db, settings, now)
        stats["emails_sent"] = sent["sent"]
    # Phase 12.1: outputs AI employees still owe (normally started at once; this catches any left after a restart)
    from app.ai.work import kick
    from app.core.messaging import kick as kick_messages

    kick(engine, settings)
    kick_messages(engine, settings)   # Phase 13.2: messages waiting to be written
    from app.core.inbox import maybe_check

    maybe_check(engine, settings)     # Phase 15.2: replies in the inbox (every INBOX_POLL_MINUTES, when INBOX_READ=true)
    from app.core.messaging import maybe_schedule

    maybe_schedule(engine, settings)  # Phase 15.3: follow-ups that are due (after the inbox, so a fresh reply stops them)
    for run_id, decision in decided:
        with Session(engine) as db:
            run = claim(db, run_id=run_id, statuses=("waiting_approval",))
        if run is not None:
            execute(RunContext(engine, settings, run_id), resume=decision)
            stats["resumed"] += 1
    for _ in range(MAX_RUNS_PER_TICK):
        with Session(engine) as db:
            run = claim(db)
            run_id = run.id if run else None
        if run_id is None:
            break
        execute(RunContext(engine, settings, run_id))
        stats["executed"] += 1
    return stats


class Worker:
    """Runs tick() every `interval` seconds in a daemon thread until stopped."""

    def __init__(self, engine: Engine, settings: Settings, interval: float):
        self.engine, self.settings, self.interval = engine, settings, interval
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="workflow-worker", daemon=True)
        self.last_tick_at: datetime | None = None
        self.last_error: str | None = None

    def start(self) -> None:
        self._thread.start()
        logger.info("Workflow worker started (every %ss)", self.interval)

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        self._thread.join(timeout=10)

    def poke(self) -> None:
        """Wake up now (after "Run now" or an approval) instead of waiting for the next tick."""
        self._wake.set()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                tick(self.engine, self.settings)
                self.last_error = None
            except Exception as e:  # noqa: BLE001 - keep the worker alive; the error is shown on the workflows page
                logger.exception("workflow worker tick failed")
                self.last_error = type(e).__name__
            self.last_tick_at = now_utc()
            self._wake.wait(self.interval)
            self._wake.clear()
