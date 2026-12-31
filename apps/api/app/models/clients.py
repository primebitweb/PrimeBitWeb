"""Clients (Phase 5.3). Leads and the sales pipeline come separately in 5.4."""

import uuid

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.phone import E164_PATTERN
from app.models.base import Base, Timestamps, UUIDPrimaryKey
from app.models.identity import User

CLIENT_STATUSES = ("active", "on_hold", "former")
CLIENT_SOURCES = ("referral", "website", "social_media", "freelance_platform", "outreach", "event", "public_data", "other")  # public_data: Phase 13.1
CLIENT_LANGUAGES = ("ar", "en")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Client(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "clients"
    __table_args__ = (
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint(_in("status", CLIENT_STATUSES), name="status_valid"),
        CheckConstraint(_in("source", CLIENT_SOURCES), name="source_valid"),
        CheckConstraint(_in("preferred_language", CLIENT_LANGUAGES), name="language_valid"),
        # International format only (E.164, e.g. +201001234567); validated per country by the API (0005).
        CheckConstraint(f"phone ~ '{E164_PATTERN}'", name="phone_e164"),
        # One record per company and per email address (case-insensitive).
        Index("uq_clients_name_lower", func.lower(text("name")), unique=True),
        Index("uq_clients_email_lower", func.lower(text("email")), unique=True, postgresql_where=text("email IS NOT NULL")),
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    contact_name: Mapped[str | None] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(254))
    phone: Mapped[str | None] = mapped_column(String(16))
    website: Mapped[str | None] = mapped_column(String(255))
    country: Mapped[str | None] = mapped_column(String(80))
    city: Mapped[str | None] = mapped_column(String(80))
    industry: Mapped[str | None] = mapped_column(String(100))
    source: Mapped[str] = mapped_column(String(30), nullable=False, server_default="other")
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="active", index=True)
    preferred_language: Mapped[str] = mapped_column(String(2), nullable=False, server_default="ar")
    notes: Mapped[str | None] = mapped_column(Text)
    # Who at PrimeBitWeb looks after this client, and who added it. SET NULL keeps the client.
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))

    owner: Mapped[User | None] = relationship(foreign_keys=[owner_user_id])
