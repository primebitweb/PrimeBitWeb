"""CRM leads (Phase 5.4): people or companies who may become clients, and what was done with them.

A lead moves through stages new → contacted → qualified → proposal → won / lost. A won lead
can be converted into a client (one click) and keeps a link to it. Activities are the human
record of calls, messages, meetings and notes — nothing here contacts anyone automatically.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, String, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.phone import E164_PATTERN
from app.models.base import Base, Timestamps, UUIDPrimaryKey
from app.models.clients import CLIENT_SOURCES, Client, _in
from app.models.identity import User

LEAD_STAGES = ("new", "contacted", "qualified", "proposal", "won", "lost")
OPEN_STAGES = ("new", "contacted", "qualified", "proposal")
LEAD_CURRENCIES = ("EGP", "USD", "EUR", "SAR", "AED", "KWD", "QAR", "GBP")
ACTIVITY_KINDS = ("note", "call", "whatsapp", "email", "meeting")


class Lead(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "leads"
    __table_args__ = (
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint(_in("stage", LEAD_STAGES), name="stage_valid"),
        CheckConstraint(_in("source", CLIENT_SOURCES), name="source_valid"),
        CheckConstraint(_in("currency", LEAD_CURRENCIES), name="currency_valid"),
        CheckConstraint("estimated_value IS NULL OR estimated_value >= 0", name="value_not_negative"),
        CheckConstraint(f"phone ~ '{E164_PATTERN}'", name="phone_e164"),
        CheckConstraint("stage <> 'lost' OR length(trim(coalesce(lost_reason, ''))) > 0", name="lost_needs_reason"),
        CheckConstraint("converted_client_id IS NULL OR converted_at IS NOT NULL", name="converted_has_date"),
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)  # company or person
    contact_name: Mapped[str | None] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(254), index=True)
    phone: Mapped[str | None] = mapped_column(String(16))
    website: Mapped[str | None] = mapped_column(String(255))
    country: Mapped[str | None] = mapped_column(String(80))
    city: Mapped[str | None] = mapped_column(String(80))
    service: Mapped[str | None] = mapped_column(String(200))  # what they want, e.g. "WooCommerce store"
    source: Mapped[str] = mapped_column(String(30), nullable=False, server_default="other")
    stage: Mapped[str] = mapped_column(String(20), nullable=False, server_default="new", index=True)
    estimated_value: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="EGP")
    lost_reason: Mapped[str | None] = mapped_column(String(500))
    notes: Mapped[str | None] = mapped_column(Text)
    next_follow_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    next_follow_up_note: Mapped[str | None] = mapped_column(String(300))
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    # Set together when a won lead becomes (or is linked to) a client. Deleting the client keeps the lead.
    converted_client_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("clients.id", ondelete="SET NULL"), index=True)
    converted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    owner: Mapped[User | None] = relationship(foreign_keys=[owner_user_id])
    converted_client: Mapped[Client | None] = relationship(foreign_keys=[converted_client_id])
    activities: Mapped[list["LeadActivity"]] = relationship(back_populates="lead", cascade="all, delete-orphan", passive_deletes=True)


class LeadActivity(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "lead_activities"
    __table_args__ = (
        CheckConstraint(_in("kind", ACTIVITY_KINDS), name="kind_valid"),
        CheckConstraint("length(trim(body)) > 0", name="body_not_blank"),
    )

    lead_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))

    lead: Mapped[Lead] = relationship(back_populates="activities")
