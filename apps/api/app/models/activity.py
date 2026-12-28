"""Audit logs and notifications."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, Uuid, func, text
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPrimaryKey


class AuditLog(UUIDPrimaryKey, Base):
    """Append-only record of who did what.

    A database trigger rejects UPDATE and DELETE on this table (see migration 0001).
    actor_label keeps a readable name even if the user or agent is later removed.
    """

    __tablename__ = "audit_logs"
    __table_args__ = (
        CheckConstraint("actor_type IN ('user', 'agent', 'system')", name="actor_type"),
        CheckConstraint("length(trim(action)) > 0", name="action_not_blank"),
        Index("ix_audit_logs_entity", "entity_type", "entity_id"),
    )

    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    actor_type: Mapped[str] = mapped_column(String(10), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    actor_agent_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("agents.id", ondelete="SET NULL"), index=True
    )
    actor_label: Mapped[str | None] = mapped_column(String(200))
    action: Mapped[str] = mapped_column(String(100), nullable=False)  # e.g. "department.update"
    entity_type: Mapped[str | None] = mapped_column(String(50))
    entity_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    ip_address: Mapped[str | None] = mapped_column(INET)
    request_id: Mapped[str | None] = mapped_column(String(64))


class Notification(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint("severity IN ('info', 'success', 'warning', 'error')", name="severity"),
        CheckConstraint("length(trim(title)) > 0", name="title_not_blank"),
        CheckConstraint("(entity_type IS NULL) = (entity_id IS NULL)", name="entity_together"),
        # Fast "unread for this user" lookups.
        Index("ix_notifications_user_unread", "user_id", postgresql_where=text("read_at IS NULL")),
        # Newest first for one user.
        Index("ix_notifications_user_created", "user_id", "created_at"),
        # A reminder is created once per user and key (e.g. "task.overdue:<id>:<due date>").
        Index("uq_notifications_user_dedupe", "user_id", "dedupe_key", unique=True, postgresql_where=text("dedupe_key IS NOT NULL")),
    )

    # CASCADE: a user's notifications go with the user.
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    type: Mapped[str] = mapped_column(String(50), nullable=False)  # e.g. "approval.requested"
    severity: Mapped[str] = mapped_column(String(10), nullable=False, server_default="info")
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str | None] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(String(500))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Values the interface puts into the reader's language (number, title, who, ...);
    # `title` / `body` keep an English version for the API and logs.
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    entity_type: Mapped[str | None] = mapped_column(String(30))
    entity_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    dedupe_key: Mapped[str | None] = mapped_column(String(200))
