"""Quotations (Phase 10.2): price offers for a client or a lead.

A quotation copies each line's name and price when it is written, so changing the catalog never changes a
quotation. Totals are computed by the platform, never typed in. Only a draft can be edited: once it is marked
as sent it stays as the client received it (make a copy to revise it). The platform never sends a quotation
itself: "sent" records that a person sent it (printed / saved as PDF and shared).
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Numeric, Sequence, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Timestamps, UUIDPrimaryKey
from app.models.leads import LEAD_CURRENCIES
from app.models.services import PRICING_TYPES

QUOTATION_STATUSES = ("draft", "sent", "accepted", "rejected", "cancelled")
DISCOUNT_TYPES = ("none", "percent", "amount")
QUOTATION_LANGUAGES = ("ar", "en")

quotation_number_seq = Sequence("quotation_number_seq", start=1)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Quotation(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "quotations"
    __table_args__ = (
        CheckConstraint("length(trim(title)) > 0", name="title_not_blank"),
        CheckConstraint(_in("status", QUOTATION_STATUSES), name="status_valid"),
        CheckConstraint(_in("currency", LEAD_CURRENCIES), name="currency_valid"),
        CheckConstraint(_in("language", QUOTATION_LANGUAGES), name="language_valid"),
        CheckConstraint(_in("discount_type", DISCOUNT_TYPES), name="discount_type_valid"),
        CheckConstraint("discount_value >= 0", name="discount_not_negative"),
        CheckConstraint("discount_type <> 'percent' OR discount_value <= 100", name="discount_percent_range"),
        CheckConstraint("tax_rate >= 0 AND tax_rate <= 100", name="tax_rate_range"),
        CheckConstraint("valid_until >= issue_date", name="valid_after_issue"),
        CheckConstraint("total >= 0", name="total_not_negative"),
        Index("ix_quotations_status_issue", "status", "issue_date"),
    )

    number: Mapped[int] = mapped_column(Integer, quotation_number_seq, server_default=quotation_number_seq.next_value(), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    client_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("clients.id", ondelete="SET NULL"), index=True)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("leads.id", ondelete="SET NULL"), index=True)
    # who it is for, copied when the quotation is written (kept even if the client or lead is deleted later)
    customer_name: Mapped[str] = mapped_column(String(200), nullable=False)
    customer_contact: Mapped[str | None] = mapped_column(String(120))
    customer_email: Mapped[str | None] = mapped_column(String(254))
    customer_phone: Mapped[str | None] = mapped_column(String(16))
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    language: Mapped[str] = mapped_column(String(2), nullable=False, server_default="ar")
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="draft", index=True)
    issue_date: Mapped[date] = mapped_column(Date, nullable=False)
    valid_until: Mapped[date] = mapped_column(Date, nullable=False)
    discount_type: Mapped[str] = mapped_column(String(10), nullable=False, server_default="none")
    discount_value: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, server_default="0")
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, server_default="0")
    tax_label: Mapped[str | None] = mapped_column(String(40))
    # computed by the platform from the lines
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, server_default="0")
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, server_default="0")
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, server_default="0")
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, server_default="0")
    recurring_monthly: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, server_default="0")
    recurring_yearly: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, server_default="0")
    notes: Mapped[str | None] = mapped_column(Text)  # printed for the client
    terms: Mapped[str | None] = mapped_column(Text)  # payment terms, printed
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_task_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("agent_tasks.id", ondelete="SET NULL"))  # made from an AI draft
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))

    items: Mapped[list["QuotationItem"]] = relationship(back_populates="quotation", cascade="all, delete-orphan",
                                                         order_by="QuotationItem.position", lazy="selectin")

    @property
    def code(self) -> str:
        return f"QUO-{self.number:04d}"


class QuotationItem(UUIDPrimaryKey, Base):
    __tablename__ = "quotation_items"
    __table_args__ = (
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint(_in("pricing", PRICING_TYPES), name="pricing_valid"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price >= 0", name="unit_price_not_negative"),
    )

    quotation_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("quotations.id", ondelete="CASCADE"), nullable=False, index=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    service_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("services.id", ondelete="SET NULL"))
    service_code: Mapped[str | None] = mapped_column(String(12))
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    pricing: Mapped[str] = mapped_column(String(20), nullable=False, server_default="fixed")
    quantity: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, server_default="1")
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)

    quotation: Mapped[Quotation] = relationship(back_populates="items")
