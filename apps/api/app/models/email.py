"""Email outbox (Phase 11.2): every email the system sends is a row here first.

The background worker sends queued rows with retries (1, 5, 30 minutes), so a slow or failing mail server never
blocks a page. Nothing is sent during the emergency stop. The SMTP password is never stored here.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPrimaryKey

EMAIL_STATUSES = ("queued", "sent", "failed")
EMAIL_KINDS = ("test", "notification", "quotation", "invoice", "message")   # message: Phase 13.2
MAX_EMAIL_ATTEMPTS = 4


class EmailMessage(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "email_messages"
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'sent', 'failed')", name="status_valid"),
        CheckConstraint("kind IN ('test', 'notification', 'quotation', 'invoice', 'message')", name="kind_valid"),
        Index("ix_email_messages_entity", "entity_type", "entity_id"),
        CheckConstraint("position('@' in to_address) > 1", name="to_has_at"),
        CheckConstraint("attempts >= 0", name="attempts_not_negative"),
        Index("ix_email_messages_due", "status", "next_attempt_at"),
    )

    to_address: Mapped[str] = mapped_column(String(254), nullable=False)
    subject: Mapped[str] = mapped_column(String(250), nullable=False)
    body_text: Mapped[str] = mapped_column(Text, nullable=False)
    body_html: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="queued", index=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(40))
    error_message: Mapped[str | None] = mapped_column(String(500))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    notification_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("notifications.id", ondelete="SET NULL"))
    # Phase 11.3: a quotation or invoice sent to a client (who else got it, and which document)
    cc: Mapped[str | None] = mapped_column(String(1000))
    entity_type: Mapped[str | None] = mapped_column(String(20))
    entity_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
