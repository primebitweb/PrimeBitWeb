"""AI execution log (Phase 6): one row per request to the AI provider, or per request refused before it."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Sequence, String, Text, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UUIDPrimaryKey

AI_RUN_STATUSES = ("running", "success", "error", "blocked")


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


class AIRun(UUIDPrimaryKey, Base):
    """What was asked, of which provider and model, and what happened.

    Never stores the API key. The text sent and received is kept only as short previews
    (input 500 / output 1000 characters) for checking the work; readers need `ai.read`.
    """

    __tablename__ = "ai_runs"
    __table_args__ = (
        CheckConstraint(_in("status", AI_RUN_STATUSES), name="status_valid"),
        CheckConstraint("length(trim(purpose)) > 0", name="purpose_not_blank"),
        CheckConstraint("status = 'running' OR finished_at IS NOT NULL", name="finished_has_date"),
        CheckConstraint("status IN ('running', 'success') OR error_code IS NOT NULL", name="failure_has_code"),
        CheckConstraint("latency_ms IS NULL OR latency_ms >= 0", name="latency_non_negative"),
        CheckConstraint(
            "coalesce(prompt_tokens, 0) >= 0 AND coalesce(completion_tokens, 0) >= 0 AND coalesce(total_tokens, 0) >= 0",
            name="tokens_non_negative",
        ),
        Index("ix_ai_runs_started_at", "started_at"),
        Index("ix_ai_runs_status_started", "status", "started_at"),
    )

    purpose: Mapped[str] = mapped_column(String(50), nullable=False)  # e.g. "connection_test"
    provider: Mapped[str] = mapped_column(String(30), nullable=False)
    model: Mapped[str | None] = mapped_column(String(150))       # asked for
    model_used: Mapped[str | None] = mapped_column(String(150))  # as reported by the provider
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="running")
    error_code: Mapped[str | None] = mapped_column(String(50))
    error_message: Mapped[str | None] = mapped_column(String(500))
    http_status: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    total_tokens: Mapped[int | None] = mapped_column(Integer)
    usage_reported: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    structured: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    input_preview: Mapped[str | None] = mapped_column(Text)
    output_preview: Mapped[str | None] = mapped_column(Text)
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    agent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("agents.id", ondelete="SET NULL"), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---------- AI employee tasks and memory (Phase 7) ----------


AGENT_TASK_KINDS = ("daily_brief", "weekly_report", "question", "project_review", "project_plan", "pipeline_review", "lead_strategy", "lead_research", "site_audit", "implementation_plan", "work_task", "message")
PROJECT_TASK_KINDS = ("project_review", "project_plan")  # Phase 9: Project Manager
AGENT_TASK_STATUSES = ("running", "succeeded", "failed")
MEMORY_KINDS = ("note", "report")

agent_task_number_seq = Sequence("agent_task_number_seq", start=1)


class AgentTask(UUIDPrimaryKey, Base):
    """One piece of work given to an AI employee and everything needed to check it afterwards:
    the data its tools returned, the structured result, the checks run on it, and the AI run."""

    __tablename__ = "agent_tasks"
    __table_args__ = (
        CheckConstraint(_in("kind", AGENT_TASK_KINDS), name="kind_valid"),
        CheckConstraint(_in("status", AGENT_TASK_STATUSES), name="status_valid"),
        CheckConstraint("kind <> 'question' OR length(trim(coalesce(input_text, ''))) > 0", name="question_has_text"),
        CheckConstraint("status = 'running' OR finished_at IS NOT NULL", name="finished_has_date"),
        CheckConstraint("status <> 'failed' OR error_code IS NOT NULL", name="failure_has_code"),
        CheckConstraint("status <> 'succeeded' OR report IS NOT NULL", name="success_has_report"),
        # one task at a time per AI employee
        Index("uq_agent_tasks_one_running", "agent_id", unique=True, postgresql_where=text("status = 'running'")),
        Index("ix_agent_tasks_agent_started", "agent_id", "started_at"),
    )

    number: Mapped[int] = mapped_column(Integer, agent_task_number_seq, server_default=agent_task_number_seq.next_value(), nullable=False, unique=True)
    agent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("agents.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    input_text: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="running")
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(50))
    error_message: Mapped[str | None] = mapped_column(String(500))
    tools: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    report: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    checks: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    approval_ids: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    ai_run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("ai_runs.id", ondelete="SET NULL"))
    model_used: Mapped[str | None] = mapped_column(String(150))
    total_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    # the project a project review or plan is about (Phase 9); a deleted project keeps the task
    project_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("projects.id", ondelete="SET NULL"), index=True)
    # the lead a lead strategy (or a question) is about (Phase 9.2)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("leads.id", ondelete="SET NULL"), index=True)
    work_task_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("tasks.id", ondelete="SET NULL"), index=True)  # Phase 12.1

    @property
    def code(self) -> str:
        return f"AGT-{self.number:04d}"


class AgentMemory(UUIDPrimaryKey, Base):
    """What an AI employee remembers between tasks.

    note:   written by a person (e.g. "keep reports short"); the AI cannot write notes.
    report: the summary of one of its own finished reports, kept for a limited time, so the next
            report can say what changed. Created only by the runtime.
    """

    __tablename__ = "agent_memory"
    __table_args__ = (
        CheckConstraint(_in("kind", MEMORY_KINDS), name="kind_valid"),
        CheckConstraint("length(trim(content)) > 0 AND length(content) <= 2000", name="content_length"),
        CheckConstraint("kind <> 'report' OR task_id IS NOT NULL OR expires_at IS NOT NULL", name="report_from_task"),
        Index("ix_agent_memory_agent_kind_created", "agent_id", "kind", "created_at"),
    )

    agent_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("agents.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    task_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("agent_tasks.id", ondelete="SET NULL"))
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
