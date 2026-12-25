"""Projects (Phase 5.5): work PrimeBitWeb delivers, usually for a client, with milestones.

Progress is not typed by hand: it is the share of milestones marked done. A client that has
projects cannot be deleted (RESTRICT); set the client to "former" instead.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Integer, Numeric, Sequence, String, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Timestamps, UUIDPrimaryKey
from app.models.clients import Client, _in
from app.models.identity import User
from app.models.leads import LEAD_CURRENCIES
from app.models.organization import Department

PROJECT_STATUSES = ("planning", "in_progress", "on_hold", "review", "completed", "cancelled")
ACTIVE_PROJECT_STATUSES = ("planning", "in_progress", "on_hold", "review")
PROJECT_TYPES = ("website", "online_store", "redesign", "landing_page", "maintenance", "custom_development", "seo", "other")
PROJECT_PRIORITIES = ("low", "normal", "high", "urgent")

# Readable project numbers (PRJ-0001, PRJ-0002, …) that never repeat, even after a delete.
project_number_seq = Sequence("project_number_seq", metadata=Base.metadata)


class Project(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint(_in("status", PROJECT_STATUSES), name="status_valid"),
        CheckConstraint(_in("type", PROJECT_TYPES), name="type_valid"),
        CheckConstraint(_in("priority", PROJECT_PRIORITIES), name="priority_valid"),
        CheckConstraint(_in("currency", LEAD_CURRENCIES), name="currency_valid"),
        CheckConstraint("budget IS NULL OR budget >= 0", name="budget_not_negative"),
        CheckConstraint("due_date IS NULL OR start_date IS NULL OR due_date >= start_date", name="due_after_start"),
        CheckConstraint("(status = 'completed') = (completed_at IS NOT NULL)", name="completed_has_date"),
    )

    number: Mapped[int] = mapped_column(Integer, project_number_seq, server_default=project_number_seq.next_value(), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    # Internal projects (e.g. PrimeBitWeb's own site) have no client.
    client_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("clients.id", ondelete="RESTRICT"), index=True)
    type: Mapped[str] = mapped_column(String(30), nullable=False, server_default="website")
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="planning", index=True)
    priority: Mapped[str] = mapped_column(String(10), nullable=False, server_default="normal")
    description: Mapped[str | None] = mapped_column(Text)
    start_date: Mapped[date | None] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    budget: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="EGP")
    manager_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    department_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("departments.id", ondelete="SET NULL"), index=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))

    client: Mapped[Client | None] = relationship(foreign_keys=[client_id])
    manager: Mapped[User | None] = relationship(foreign_keys=[manager_user_id])
    department: Mapped[Department | None] = relationship(foreign_keys=[department_id])
    milestones: Mapped[list["ProjectMilestone"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True, order_by="ProjectMilestone.position"
    )

    @property
    def code(self) -> str:
        return f"PRJ-{self.number:04d}"


class ProjectMilestone(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "project_milestones"
    __table_args__ = (
        CheckConstraint("length(trim(title)) > 0", name="title_not_blank"),
        CheckConstraint("position >= 0", name="position_not_negative"),
        CheckConstraint("done = (done_at IS NOT NULL)", name="done_has_date"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date)
    done: Mapped[bool] = mapped_column(nullable=False, server_default=text("false"))
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))

    project: Mapped[Project] = relationship(back_populates="milestones")
