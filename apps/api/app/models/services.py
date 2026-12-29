"""Services and packages catalog (Phase 10.1): what PrimeBitWeb sells and at what price.

A service has one price per currency (e.g. EGP for Egypt, SAR for Saudi Arabia). Quotations (10.2)
copy a service's name and price when they are written, so changing the catalog never changes a
quotation that was already sent.
"""

import uuid
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, Numeric, Sequence, String, Text, UniqueConstraint, Uuid, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Timestamps, UUIDPrimaryKey
from app.models.leads import LEAD_CURRENCIES

SERVICE_CATEGORIES = ("website", "online_store", "landing_page", "redesign", "maintenance", "seo", "hosting", "custom_development", "other")
PRICING_TYPES = ("fixed", "starting_from", "hourly", "monthly", "yearly")
SERVICE_CURRENCIES = LEAD_CURRENCIES

service_number_seq = Sequence("service_number_seq", start=1)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Service(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "services"
    __table_args__ = (
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint(_in("category", SERVICE_CATEGORIES), name="category_valid"),
        CheckConstraint(_in("pricing", PRICING_TYPES), name="pricing_valid"),
        CheckConstraint("delivery_days IS NULL OR delivery_days BETWEEN 1 AND 365", name="delivery_days_range"),
        CheckConstraint("jsonb_typeof(includes) = 'array'", name="includes_is_list"),
        Index("uq_services_name", func.lower(text("name")), unique=True),
        Index("ix_services_active_sort", "active", "sort_order"),
    )

    number: Mapped[int] = mapped_column(Integer, service_number_seq, server_default=service_number_seq.next_value(), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    name_ar: Mapped[str | None] = mapped_column(String(150))
    category: Mapped[str] = mapped_column(String(30), nullable=False, server_default="website")
    pricing: Mapped[str] = mapped_column(String(20), nullable=False, server_default="fixed")
    description: Mapped[str | None] = mapped_column(Text)
    description_ar: Mapped[str | None] = mapped_column(Text)
    includes: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))  # what the package includes
    delivery_days: Mapped[int | None] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))

    prices: Mapped[list["ServicePrice"]] = relationship(back_populates="service", cascade="all, delete-orphan",
                                                         order_by="ServicePrice.currency", lazy="selectin")

    @property
    def code(self) -> str:
        return f"SRV-{self.number:04d}"


class ServicePrice(UUIDPrimaryKey, Base):
    __tablename__ = "service_prices"
    __table_args__ = (
        UniqueConstraint("service_id", "currency", name="one_price_per_currency"),
        CheckConstraint(_in("currency", SERVICE_CURRENCIES), name="currency_valid"),
        CheckConstraint("amount > 0", name="amount_positive"),
    )

    service_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("services.id", ondelete="CASCADE"), nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)

    service: Mapped[Service] = relationship(back_populates="prices")
