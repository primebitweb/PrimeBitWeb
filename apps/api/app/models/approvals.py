"""Approvals (Phase 5.7): the queue every external or irreversible action must pass through,
and the company-wide emergency stop.

A request carries the exact payload (who / what / how much) and its SHA-256 hash. Approval is
bound to that hash: whatever runs later must present the same payload, or it is refused.
Nothing in this phase executes actions; executors (Phase 7+) must go through
app.core.approvals.consume_approval().
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Integer, Sequence, String, Text, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.ai.policy import APPROVAL_ACTIONS
from app.models.base import Base, Timestamps, UUIDPrimaryKey
from app.models.clients import _in

APPROVAL_STATUSES = ("pending", "approved", "rejected", "cancelled", "expired", "executed")
RISK_LEVELS = ("low", "medium", "high")
RELATED_TYPES = ("lead", "client", "project", "task", "message")   # message: Phase 13.2

approval_number_seq = Sequence("approval_number_seq", metadata=Base.metadata)


class ApprovalRequest(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "approval_requests"
    __table_args__ = (
        CheckConstraint(_in("action", tuple(APPROVAL_ACTIONS)), name="action_valid"),
        CheckConstraint(_in("status", APPROVAL_STATUSES), name="status_valid"),
        CheckConstraint(_in("risk", RISK_LEVELS), name="risk_valid"),
        CheckConstraint("length(trim(title)) > 0", name="title_not_blank"),
        CheckConstraint("payload_hash ~ '^[0-9a-f]{64}$'", name="payload_hash_sha256"),
        # a person or an AI employee asks, never both (the service requires one; either may be removed later)
        CheckConstraint("requested_by_user_id IS NULL OR requested_by_agent_id IS NULL", name="single_requester"),
        CheckConstraint("workflow_run_id IS NULL OR (requested_by_user_id IS NULL AND requested_by_agent_id IS NULL)", name="workflow_is_requester"),
        CheckConstraint("status = 'pending' OR decided_at IS NOT NULL OR status = 'expired'", name="decided_has_date"),
        CheckConstraint("status <> 'rejected' OR length(trim(coalesce(decision_note, ''))) > 0", name="rejection_has_reason"),
        CheckConstraint("status <> 'executed' OR executed_at IS NOT NULL", name="executed_has_date"),
        CheckConstraint("related_type IS NULL OR " + _in("related_type", RELATED_TYPES), name="related_type_valid"),
        CheckConstraint("(related_type IS NULL) = (related_id IS NULL)", name="related_together"),
    )

    number: Mapped[int] = mapped_column(Integer, approval_number_seq, server_default=approval_number_seq.next_value(), nullable=False, unique=True)
    action: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    risk: Mapped[str] = mapped_column(String(10), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="pending", index=True)
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    requested_by_agent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("agents.id", ondelete="SET NULL"), index=True)
    # Phase 8: a request made by a workflow run (an approval checkpoint) has no person or AI employee as requester.
    workflow_run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("workflow_runs.id", ondelete="SET NULL"), index=True)
    related_type: Mapped[str | None] = mapped_column(String(20))
    related_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    decided_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(String(1000))
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    execution_note: Mapped[str | None] = mapped_column(Text)

    @property
    def code(self) -> str:
        return f"APR-{self.number:04d}"


class SystemControl(Timestamps, Base):
    """One row (id = 1) with company-wide switches."""

    __tablename__ = "system_controls"
    __table_args__ = (
        CheckConstraint("id = 1", name="single_row"),
        CheckConstraint("NOT emergency_stop OR length(trim(coalesce(emergency_reason, ''))) > 0", name="stop_has_reason"),
        CheckConstraint("NOT ai_paused OR length(trim(coalesce(ai_pause_reason, ''))) > 0", name="ai_pause_has_reason"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    emergency_stop: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    emergency_reason: Mapped[str | None] = mapped_column(String(500))
    emergency_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    emergency_changed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    # Global AI pause (Phase 6): no request goes to the AI provider while it is on.
    ai_paused: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    ai_pause_reason: Mapped[str | None] = mapped_column(String(500))
    ai_pause_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ai_pause_changed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    # Reading the inbox (Phase 15.2): how far it was read (IMAP UIDs are valid only with their UIDVALIDITY) and the last check.
    inbox_uidvalidity: Mapped[int | None] = mapped_column(BigInteger)
    inbox_last_uid: Mapped[int | None] = mapped_column(BigInteger)
    inbox_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    inbox_error: Mapped[str | None] = mapped_column(String(300))
