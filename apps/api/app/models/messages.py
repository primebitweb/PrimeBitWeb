"""Messages to leads and clients written by AI employees (Phase 13.2).

Each employee writes only the kinds of message its job covers (Laila: outreach and follow-ups to leads; Hassan:
support replies; Mona: payment reminders; Karim: delivery messages). A message is sent only with an approval: the
CEO's, given on the message, or a standing one the CEO turned on for that employee ("auto", within a daily limit).
Every sent email has its approval request and its row in the email outbox.

Phase 15.1: WhatsApp. The employee only writes the message ("ready"); the CEO opens it in WhatsApp on his phone, sends
it himself, and marks it sent. Nothing is ever sent to WhatsApp by the system, so there is no approval request.
"""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, UniqueConstraint, DateTime, ForeignKey, Index, Integer, Sequence, String, Text, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPrimaryKey
from app.models.clients import _in

MESSAGE_KINDS = ("outreach", "follow_up", "support_reply", "payment_reminder", "delivery")
MESSAGE_STATUSES = ("queued", "drafting", "draft_failed", "pending_approval", "ready", "sent", "send_failed", "rejected", "cancelled",
                    "expired")
MESSAGE_CHANNELS = ("email", "whatsapp")
message_number_seq = Sequence("outbound_message_number_seq", start=1)


class OutboundMessage(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "outbound_messages"
    __table_args__ = (
        CheckConstraint(_in("kind", MESSAGE_KINDS), name="kind_valid"),
        CheckConstraint(_in("status", MESSAGE_STATUSES), name="status_valid"),
        CheckConstraint(_in("channel", MESSAGE_CHANNELS), name="channel_valid"),
        CheckConstraint("(channel = 'email' AND position('@' in coalesce(to_email, '')) > 1) OR (channel = 'whatsapp' AND to_phone IS NOT NULL)",
                        name="has_address"),
        CheckConstraint("status <> 'ready' OR channel = 'whatsapp'", name="ready_is_whatsapp"),
        CheckConstraint("language IN ('ar', 'en')", name="language_valid"),
        CheckConstraint("num_nonnulls(lead_id, client_id, invoice_id, project_id) = 1", name="one_recipient_record"),
        CheckConstraint("status <> 'sent' OR sent_at IS NOT NULL", name="sent_has_date"),
        CheckConstraint("status NOT IN ('draft_failed', 'send_failed') OR error_code IS NOT NULL", name="failure_has_code"),
        Index("ix_outbound_messages_agent_sent", "agent_id", "sent_at"),
    )

    number: Mapped[int] = mapped_column(Integer, message_number_seq, server_default=message_number_seq.next_value(), nullable=False, unique=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="queued", index=True)
    agent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("agents.id", ondelete="SET NULL"), index=True)
    # who it is for (exactly one)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    client_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("clients.id", ondelete="CASCADE"), index=True)
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    channel: Mapped[str] = mapped_column(String(10), nullable=False, server_default="email")
    to_email: Mapped[str | None] = mapped_column(String(254))
    to_phone: Mapped[str | None] = mapped_column(String(20))         # E.164, WhatsApp messages
    to_name: Mapped[str | None] = mapped_column(String(200))
    language: Mapped[str] = mapped_column(String(2), nullable=False, server_default="ar")
    instructions: Mapped[str | None] = mapped_column(Text)            # what the CEO asked for (e.g. the client's question)
    subject: Mapped[str | None] = mapped_column(String(200))
    body: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[dict | None] = mapped_column(JSONB)               # the writer's notes for the CEO (assumptions, questions)
    agent_task_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("agent_tasks.id", ondelete="SET NULL"))
    approval_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("approval_requests.id", ondelete="SET NULL"), index=True)
    auto: Mapped[bool] = mapped_column(nullable=False, server_default=text("false"))   # sent on a standing approval
    scheduled: Mapped[bool] = mapped_column(nullable=False, server_default=text("false"))   # Phase 15.3: an automatic follow-up
    email_message_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("email_messages.id", ondelete="SET NULL"))
    email_ref: Mapped[str | None] = mapped_column(String(255), index=True)   # Phase 15.2: our Message-ID, to match replies
    unsubscribe_token: Mapped[str | None] = mapped_column(String(64), unique=True)
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    decided_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    drafted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(50))
    error_message: Mapped[str | None] = mapped_column(String(500))

    @property
    def code(self) -> str:
        return f"MSG-{self.number:04d}"


INBOUND_KINDS = ("reply", "unsubscribe", "auto_reply", "bounce")


class InboundEmail(UUIDPrimaryKey, Timestamps, Base):
    """Phase 15.2: an email that came back to the company inbox about our messages or from a known lead or client.

    Only these are kept (read-only over IMAP); any other email in the inbox is skipped and nothing of it is stored.
    """

    __tablename__ = "inbound_emails"
    __table_args__ = (
        CheckConstraint(_in("kind", INBOUND_KINDS), name="kind_valid"),
        UniqueConstraint("imap_uidvalidity", "imap_uid", name="imap_uid_unique"),
        Index("ix_inbound_emails_received", "received_at"),
    )

    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    imap_uidvalidity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    imap_uid: Mapped[int] = mapped_column(BigInteger, nullable=False)
    message_id: Mapped[str | None] = mapped_column(String(255), index=True)
    from_email: Mapped[str] = mapped_column(String(254), nullable=False)
    from_name: Mapped[str | None] = mapped_column(String(200))
    subject: Mapped[str | None] = mapped_column(String(300))
    body_text: Mapped[str | None] = mapped_column(Text)            # the new part of the email (quoted text removed)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    outbound_message_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("outbound_messages.id", ondelete="SET NULL"), index=True)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    client_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("clients.id", ondelete="CASCADE"), index=True)
