"""Workflow engine (Phase 8): definitions, runs and the steps of each run.

A workflow is a list of steps (validated by app.workflows.definitions) and a trigger. A run copies
the steps when it starts, so changing a workflow never changes a run in progress. LangGraph keeps
each run's progress in its own checkpoint tables (thread id = run id); these tables keep what
people need to see: status, every step, its output, its attempts, links to tasks and approvals.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Sequence, String, Text, UniqueConstraint, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPrimaryKey

TRIGGERS = ("manual", "daily", "weekly", "monthly")
RUN_STATUSES = ("queued", "running", "waiting_approval", "waiting_retry", "succeeded", "failed", "rejected", "cancelled")
ACTIVE_RUN_STATUSES = ("queued", "running", "waiting_approval", "waiting_retry")
STEP_STATUSES = ("running", "waiting", "succeeded", "failed", "skipped")


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


workflow_run_number_seq = Sequence("workflow_run_number_seq", start=1)


class Workflow(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "workflows"
    __table_args__ = (
        CheckConstraint(_in("trigger", TRIGGERS), name="trigger_valid"),
        CheckConstraint("trigger = 'manual' OR trigger_time ~ '^([01][0-9]|2[0-3]):[0-5][0-9]$'", name="scheduled_has_time"),
        CheckConstraint("trigger <> 'weekly' OR (trigger_weekday BETWEEN 0 AND 6)", name="weekly_has_day"),
        CheckConstraint("trigger <> 'monthly' OR (trigger_monthday BETWEEN 1 AND 28)", name="monthly_has_day"),
        CheckConstraint("jsonb_typeof(steps) = 'array' AND jsonb_array_length(steps) > 0", name="has_steps"),
        CheckConstraint("NOT enabled OR owner_user_id IS NOT NULL", name="enabled_has_owner"),
    )

    key: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    name_ar: Mapped[str | None] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    description_ar: Mapped[str | None] = mapped_column(Text)
    steps: Mapped[list[Any]] = mapped_column(JSONB, nullable=False)
    trigger: Mapped[str] = mapped_column(String(10), nullable=False, server_default="manual")
    trigger_time: Mapped[str | None] = mapped_column(String(5))          # "HH:MM", company time zone
    trigger_weekday: Mapped[int | None] = mapped_column(Integer)          # 0 = Monday … 6 = Sunday
    trigger_monthday: Mapped[int | None] = mapped_column(Integer)         # 1 … 28 (Phase 11.1: every month has it)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Scheduled runs act on behalf of this person (whose permissions and language they use).
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    built_in: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class WorkflowRun(UUIDPrimaryKey, Base):
    __tablename__ = "workflow_runs"
    __table_args__ = (
        CheckConstraint(_in("status", RUN_STATUSES), name="status_valid"),
        CheckConstraint(_in("trigger", ("manual", "schedule")), name="trigger_valid"),
        CheckConstraint("trigger <> 'schedule' OR scheduled_for IS NOT NULL", name="scheduled_has_slot"),
        CheckConstraint("status NOT IN ('succeeded', 'failed', 'rejected', 'cancelled') OR finished_at IS NOT NULL", name="finished_has_date"),
        CheckConstraint("status NOT IN ('failed', 'rejected') OR error_code IS NOT NULL", name="failure_has_code"),
        CheckConstraint("status <> 'waiting_retry' OR next_attempt_at IS NOT NULL", name="retry_has_time"),
        # one run per schedule slot, even with two workers
        Index("uq_workflow_runs_slot", "workflow_id", "scheduled_for", unique=True, postgresql_where=text("scheduled_for IS NOT NULL")),
        Index("ix_workflow_runs_status", "status", "next_attempt_at"),
        Index("ix_workflow_runs_workflow_created", "workflow_id", "created_at"),
    )

    number: Mapped[int] = mapped_column(Integer, workflow_run_number_seq, server_default=workflow_run_number_seq.next_value(), nullable=False, unique=True)
    workflow_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("workflows.id", ondelete="SET NULL"))
    workflow_key: Mapped[str] = mapped_column(String(50), nullable=False)
    workflow_name: Mapped[str] = mapped_column(String(120), nullable=False)
    steps: Mapped[list[Any]] = mapped_column(JSONB, nullable=False)   # the definition as it was when the run started
    trigger: Mapped[str] = mapped_column(String(10), nullable=False)
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="queued")
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    current_step: Mapped[str | None] = mapped_column(String(50))
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(50))
    error_message: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def code(self) -> str:
        return f"WFR-{self.number:04d}"


class WorkflowRunStep(UUIDPrimaryKey, Base):
    __tablename__ = "workflow_run_steps"
    __table_args__ = (
        UniqueConstraint("run_id", "step_key", name="uq_workflow_run_steps_run_step"),
        CheckConstraint(_in("status", STEP_STATUSES), name="status_valid"),
        CheckConstraint("attempts >= 0", name="attempts_non_negative"),
        CheckConstraint("status <> 'failed' OR error_code IS NOT NULL", name="failure_has_code"),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("workflow_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    step_key: Mapped[str] = mapped_column(String(50), nullable=False)
    step_type: Mapped[str] = mapped_column(String(20), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="running")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    output: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    errors: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))  # one entry per failed attempt
    error_code: Mapped[str | None] = mapped_column(String(50))
    error_message: Mapped[str | None] = mapped_column(String(500))
    agent_task_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("agent_tasks.id", ondelete="SET NULL"))
    approval_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("approval_requests.id", ondelete="SET NULL"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
