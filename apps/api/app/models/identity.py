"""Users, roles and permissions (role-based access control data).

Authentication (password hashing, sessions) and permission checks are Phase 3.
"""

from datetime import datetime

import uuid

from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, String, Table, Text, Uuid, func, text
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import KEY_PATTERN, Base, Timestamps, UUIDPrimaryKey

user_roles = Table(
    "user_roles",
    Base.metadata,
    Column("user_id", Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("role_id", Uuid, ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True, index=True),
)

role_permissions = Table(
    "role_permissions",
    Base.metadata,
    Column("role_id", Uuid, ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
    Column("permission_id", Uuid, ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True, index=True),
)


class User(UUIDPrimaryKey, Timestamps, Base):
    """A human user of the platform (the CEO first)."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("email = lower(email) AND position('@' in email) > 1", name="email_format"),
        CheckConstraint("length(trim(full_name)) > 0", name="full_name_not_blank"),
        CheckConstraint("preferred_language IN ('ar', 'en')", name="preferred_language"),
        CheckConstraint("failed_login_attempts >= 0", name="failed_login_attempts_positive"),
    )

    email: Mapped[str] = mapped_column(String(254), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    # Set in Phase 3 (bcrypt/argon2 hash). Never store plain passwords.
    password_hash: Mapped[str | None] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    preferred_language: Mapped[str] = mapped_column(String(2), nullable=False, server_default="ar")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Brute-force protection: consecutive failures; the account is locked until locked_until.
    failed_login_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Phase 11.2: notifications of these categories are also emailed (empty = none), to this address
    # (empty = the sign-in email).
    email_categories: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    notification_email: Mapped[str | None] = mapped_column(String(254))
    # Notification categories also sent as push notifications with sound to this person's devices.
    push_categories: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))

    roles: Mapped[list["Role"]] = relationship(secondary=user_roles, back_populates="users")


class Role(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "roles"
    __table_args__ = (CheckConstraint(f"key ~ '{KEY_PATTERN}'", name="key_format"),)

    key: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    # System roles are created by seeds and cannot be deleted from the UI (enforced in Phase 3+).
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))

    users: Mapped[list[User]] = relationship(secondary=user_roles, back_populates="roles")
    permissions: Mapped[list["Permission"]] = relationship(secondary=role_permissions, back_populates="roles")


class Permission(UUIDPrimaryKey, Timestamps, Base):
    """A permission key such as 'departments.read'."""

    __tablename__ = "permissions"
    __table_args__ = (CheckConstraint(f"key ~ '{KEY_PATTERN}'", name="key_format"),)

    key: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)

    roles: Mapped[list[Role]] = relationship(secondary=role_permissions, back_populates="permissions")


class UserSession(UUIDPrimaryKey, Base):
    """A signed-in browser session.

    The browser holds a random token in an HttpOnly cookie; only its SHA-256 hash is
    stored here, so a database leak does not expose usable sessions.
    """

    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint("expires_at > created_at", name="expires_after_created"),
        Index("ix_sessions_active_user", "user_id", postgresql_where=text("revoked_at IS NULL")),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ip_address: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str | None] = mapped_column(String(300))

    user: Mapped[User] = relationship()
