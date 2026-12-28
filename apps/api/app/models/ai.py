"""AI execution log (Phase 6): one row per request to the AI provider, or per request refused before it."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, Uuid, text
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
