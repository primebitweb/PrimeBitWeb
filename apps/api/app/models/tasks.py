"""Tasks and subtasks (Phase 5.6).

A task may belong to a project (deleted with it) or stand alone. Subtasks are one level deep:
a subtask belongs to a parent task, always in the parent's project, and cannot have subtasks.
Assignees are people for now; AI employees get tasks once they can work (Phase 7+).
"""

import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Integer, Sequence, String, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Timestamps, UUIDPrimaryKey
from app.models.clients import _in
from app.models.identity import User
from app.models.projects import PROJECT_PRIORITIES, Project

TASK_STATUSES = ("todo", "in_progress", "review", "done")
OPEN_TASK_STATUSES = ("todo", "in_progress", "review")

task_number_seq = Sequence("task_number_seq", metadata=Base.metadata)


class Task(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint("length(trim(title)) > 0", name="title_not_blank"),
        CheckConstraint(_in("status", TASK_STATUSES), name="status_valid"),
        CheckConstraint(_in("priority", PROJECT_PRIORITIES), name="priority_valid"),
        CheckConstraint("(status = 'done') = (completed_at IS NOT NULL)", name="completed_has_date"),
        CheckConstraint("parent_task_id IS NULL OR parent_task_id <> id", name="not_own_parent"),
        CheckConstraint("position >= 0", name="position_not_negative"),
    )

    number: Mapped[int] = mapped_column(Integer, task_number_seq, server_default=task_number_seq.next_value(), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    project_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    parent_task_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    assignee_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="todo", index=True)
    priority: Mapped[str] = mapped_column(String(10), nullable=False, server_default="normal")
    due_date: Mapped[date | None] = mapped_column(Date, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))

    project: Mapped[Project | None] = relationship(foreign_keys=[project_id])
    assignee: Mapped[User | None] = relationship(foreign_keys=[assignee_user_id])
    parent: Mapped["Task | None"] = relationship(remote_side="Task.id", back_populates="subtasks")
    subtasks: Mapped[list["Task"]] = relationship(back_populates="parent", cascade="all, delete-orphan", passive_deletes=True, order_by="Task.position")

    @property
    def code(self) -> str:
        return f"TSK-{self.number:04d}"
