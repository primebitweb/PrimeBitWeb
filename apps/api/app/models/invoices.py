"""Invoices and payments (Phase 10.3): what a client owes and what they paid.

An invoice is an internal record (not an official e-invoice). It is written as a draft, then issued: an issued
invoice can't be edited, only cancelled while nothing was paid on it. Totals and the amount paid are computed by
the platform; payments can't add up to more than the total. An invoice can come from an accepted quotation, in
full or as a payment stage (e.g. 50%), and the stages of one quotation can't add up to more than 100%.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Numeric, Sequence, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Timestamps, UUIDPrimaryKey
from app.models.leads import LEAD_CURRENCIES
from app.models.quotations import DISCOUNT_TYPES, QUOTATION_LANGUAGES, _in
from app.models.services import PRICING_TYPES

INVOICE_STATUSES = ("draft", "issued", "cancelled")
PAYMENT_METHODS = ("bank_transfer", "instapay", "vodafone_cash", "cash", "card", "paypal", "cheque", "other")

invoice_number_seq = Sequence("invoice_number_seq", start=1)


class Invoice(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "invoices"
    __table_args__ = (
        CheckConstraint("length(trim(title)) > 0", name="title_not_blank"),
        CheckConstraint(_in("status", INVOICE_STATUSES), name="status_valid"),
        CheckConstraint(_in("currency", LEAD_CURRENCIES), name="currency_valid"),
        CheckConstraint(_in("language", QUOTATION_LANGUAGES), name="language_valid"),
        CheckConstraint(_in("discount_type", DISCOUNT_TYPES), name="discount_type_valid"),
        CheckConstraint("discount_value >= 0", name="discount_not_negative"),
        CheckConstraint("discount_type <> 'percent' OR discount_value <= 100", name="discount_percent_range"),
        CheckConstraint("tax_rate >= 0 AND tax_rate <= 100", name="tax_rate_range"),
        CheckConstraint("due_date >= issue_date", name="due_after_issue"),
        CheckConstraint("total >= 0", name="total_not_negative"),
        CheckConstraint("amount_paid >= 0 AND amount_paid <= total", name="paid_within_total"),
        CheckConstraint("quotation_percent IS NULL OR (quotation_percent > 0 AND quotation_percent <= 100)", name="quotation_percent_range"),
        Index("ix_invoices_status_due", "status", "due_date"),
    )

    number: Mapped[int] = mapped_column(Integer, invoice_number_seq, server_default=invoice_number_seq.next_value(), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    client_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("clients.id", ondelete="SET NULL"), index=True)
    lead_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("leads.id", ondelete="SET NULL"), index=True)
    customer_name: Mapped[str] = mapped_column(String(200), nullable=False)
    customer_contact: Mapped[str | None] = mapped_column(String(120))
    customer_email: Mapped[str | None] = mapped_column(String(254))
    customer_phone: Mapped[str | None] = mapped_column(String(16))
    # made from an accepted quotation: in full (100) or as a stage (e.g. 50)
    quotation_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("quotations.id", ondelete="SET NULL"), index=True)
    quotation_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    language: Mapped[str] = mapped_column(String(2), nullable=False, server_default="ar")
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="draft", index=True)
    issue_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    discount_type: Mapped[str] = mapped_column(String(10), nullable=False, server_default="none")
    discount_value: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, server_default="0")
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, server_default="0")
    tax_label: Mapped[str | None] = mapped_column(String(40))
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, server_default="0")
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, server_default="0")
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, server_default="0")
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, server_default="0")
    amount_paid: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, server_default="0")
    notes: Mapped[str | None] = mapped_column(Text)
    terms: Mapped[str | None] = mapped_column(Text)  # how to pay, printed
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    # Phase 11.1: the monthly draft was copied from this invoice (last month's) by the monthly-invoices workflow
    repeats_invoice_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("invoices.id", ondelete="SET NULL"), index=True)

    items: Mapped[list["InvoiceItem"]] = relationship(back_populates="invoice", cascade="all, delete-orphan",
                                                      order_by="InvoiceItem.position", lazy="selectin")
    payments: Mapped[list["Payment"]] = relationship(back_populates="invoice", order_by="Payment.paid_on", lazy="selectin",
                                                     cascade="all, delete-orphan")

    @property
    def code(self) -> str:
        return f"INV-{self.number:04d}"

    @property
    def balance(self) -> Decimal:
        return self.total - self.amount_paid


class InvoiceItem(UUIDPrimaryKey, Base):
    __tablename__ = "invoice_items"
    __table_args__ = (
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint(_in("pricing", PRICING_TYPES), name="pricing_valid"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price >= 0", name="unit_price_not_negative"),
    )

    invoice_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    service_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("services.id", ondelete="SET NULL"))
    service_code: Mapped[str | None] = mapped_column(String(12))
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    pricing: Mapped[str] = mapped_column(String(20), nullable=False, server_default="fixed")
    quantity: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, server_default="1")
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)

    invoice: Mapped[Invoice] = relationship(back_populates="items")


class Payment(UUIDPrimaryKey, Timestamps, Base):
    """Money received against an issued invoice, in the invoice's currency."""

    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint(_in("method", PAYMENT_METHODS), name="method_valid"),
        Index("ix_payments_paid_on", "paid_on"),
    )

    invoice_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("invoices.id", ondelete="RESTRICT"), nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    paid_on: Mapped[date] = mapped_column(Date, nullable=False)
    method: Mapped[str] = mapped_column(String(20), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(120))  # transfer / receipt number
    note: Mapped[str | None] = mapped_column(String(500))
    recorded_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))

    invoice: Mapped[Invoice] = relationship(back_populates="payments")
