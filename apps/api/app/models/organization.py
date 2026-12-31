"""Departments and AI employees (agents)."""

import uuid
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text, Uuid, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import KEY_PATTERN, Base, Timestamps, UUIDPrimaryKey

AGENT_STATUSES = ("draft", "active", "paused", "disabled")


class Department(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "departments"
    __table_args__ = (
        CheckConstraint(f"key ~ '{KEY_PATTERN}'", name="key_format"),
        CheckConstraint("length(trim(name_en)) > 0 AND length(trim(name_ar)) > 0", name="names_not_blank"),
        CheckConstraint("sort_order >= 0", name="sort_order_positive"),
        # Names are unique (case-insensitive), so two departments cannot look the same in the UI.
        Index("uq_departments_name_en_lower", func.lower(text("name_en")), unique=True),
        Index("uq_departments_name_ar", "name_ar", unique=True),
    )

    key: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    name_en: Mapped[str] = mapped_column(String(100), nullable=False)
    name_ar: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    is_active: Mapped[bool] = mapped_column(nullable=False, server_default=text("true"))
    # Human manager (a user) and the AI employee who leads the department. Both optional;
    # SET NULL keeps the department if the user or agent is removed.
    manager_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    head_agent_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("agents.id", ondelete="SET NULL", use_alter=True), index=True
    )

    # Phase 12.3: what the team leader (head_agent) does in the daily follow-up
    auto_assign: Mapped[bool] = mapped_column(nullable=False, server_default=text("true"))   # give the department's unassigned tasks to its employees
    auto_start: Mapped[bool] = mapped_column(nullable=False, server_default=text("false"))   # and ask them for an output (uses AI tokens)

    agents: Mapped[list["Agent"]] = relationship(back_populates="department", foreign_keys="Agent.department_id")
    manager: Mapped["User | None"] = relationship(foreign_keys=[manager_user_id])  # noqa: F821
    head_agent: Mapped["Agent | None"] = relationship(foreign_keys=[head_agent_id], post_update=True)


class Agent(UUIDPrimaryKey, Timestamps, Base):
    """An AI employee profile.

    Execution history, metrics and memory storage come with agent runs (Phase 7+).
    model_provider / model_name stay empty until a provider is verified in Phase 6.
    """

    __tablename__ = "agents"
    __table_args__ = (
        CheckConstraint(f"key ~ '{KEY_PATTERN}'", name="key_format"),
        CheckConstraint("status IN ('draft', 'active', 'paused', 'disabled')", name="status"),
        CheckConstraint("length(avatar_initials) BETWEEN 1 AND 3", name="avatar_initials_length"),
        CheckConstraint("length(trim(name)) > 0 AND length(trim(job_title)) > 0", name="names_not_blank"),
        CheckConstraint("jsonb_typeof(responsibilities) = 'array'", name="responsibilities_is_array"),
        CheckConstraint("jsonb_typeof(tools) = 'array'", name="tools_is_array"),
        CheckConstraint("jsonb_typeof(permissions) = 'array'", name="permissions_is_array"),
        CheckConstraint("jsonb_typeof(memory_config) = 'object'", name="memory_config_is_object"),
    )

    key: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    name_ar: Mapped[str | None] = mapped_column(String(100))
    job_title: Mapped[str] = mapped_column(String(120), nullable=False)
    job_title_ar: Mapped[str | None] = mapped_column(String(120))
    # RESTRICT: a department that still has employees cannot be deleted.
    department_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    avatar_initials: Mapped[str] = mapped_column(String(3), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    responsibilities: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    system_instructions: Mapped[str | None] = mapped_column(Text)
    model_provider: Mapped[str | None] = mapped_column(String(50))
    model_name: Mapped[str | None] = mapped_column(String(100))
    tools: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    permissions: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    memory_config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    # Phase 13.2: sending messages {"mode": "approval" | "auto", "daily_limit": n, "auto_by": user id, "auto_at": iso}; null = off
    messaging: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="draft", index=True)

    department: Mapped[Department] = relationship(back_populates="agents", foreign_keys=[department_id])
