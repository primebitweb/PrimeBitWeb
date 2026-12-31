"""Tasks and subtasks (Phase 5.6).

A task may belong to a project (deleted with it) or stand alone. Subtasks are one level deep:
a subtask belongs to a parent task, always in the parent's project, and cannot have subtasks.
Assignees are people. From Phase 12.1 a task can also be given to an AI employee, who delivers an output on it
(TaskOutput, one row per version) that the CEO approves, sends back with a note, or rejects.
From Phase 12.4 a task can follow stages (TaskStage, from a template such as Sales → Operations → Engineering → Review →
Delivery): one stage is active at a time; approving its output hands the task to the next stage's department.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Sequence, String, Text, UniqueConstraint, Uuid, text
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
    # Phase 12.1: the AI employee who works on it (the person in assignee_user_id stays responsible)
    assignee_agent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("agents.id", ondelete="SET NULL"), index=True)
    # Phase 12.2: the project milestone this task belongs to (a milestone with tasks is done when they all are)
    milestone_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("project_milestones.id", ondelete="SET NULL"), index=True)
    # Phase 12.4: the stage template the task follows (its stages are copied into task_stages)
    stage_template: Mapped[str | None] = mapped_column(String(50))

    project: Mapped[Project | None] = relationship(foreign_keys=[project_id])
    assignee: Mapped[User | None] = relationship(foreign_keys=[assignee_user_id])
    parent: Mapped["Task | None"] = relationship(remote_side="Task.id", back_populates="subtasks")
    subtasks: Mapped[list["Task"]] = relationship(back_populates="parent", cascade="all, delete-orphan", passive_deletes=True, order_by="Task.position")

    @property
    def code(self) -> str:
        return f"TSK-{self.number:04d}"


STAGE_STATUSES = ("waiting", "active", "done", "skipped")


class TaskStage(UUIDPrimaryKey, Timestamps, Base):
    """One stage of a task's handoffs (Phase 12.4), copied from a template when the stages are set, so later template
    changes never move a task that is under way."""

    __tablename__ = "task_stages"
    __table_args__ = (
        CheckConstraint(_in("status", STAGE_STATUSES), name="status_valid"),
        CheckConstraint("position >= 0", name="position_not_negative"),
        CheckConstraint("length(trim(title)) > 0", name="title_not_blank"),
        CheckConstraint("status <> 'active' OR started_at IS NOT NULL", name="active_has_start"),
        CheckConstraint("status NOT IN ('done', 'skipped') OR finished_at IS NOT NULL", name="finished_has_date"),
        UniqueConstraint("task_id", "position", name="uq_task_stages_task_position"),
        Index("uq_task_stages_one_active", "task_id", unique=True, postgresql_where=text("status = 'active'")),
    )

    task_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    key: Mapped[str] = mapped_column(String(50), nullable=False)
    department_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("departments.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    title_ar: Mapped[str | None] = mapped_column(String(120))
    deliver: Mapped[str | None] = mapped_column(Text)          # what this stage hands over (for the AI employee)
    agent_key: Mapped[str | None] = mapped_column(String(80))  # the template's preferred AI employee, if any
    agent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("agents.id", ondelete="SET NULL"))  # who took it
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="waiting")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


OUTPUT_STATUSES = ("queued", "running", "ready", "failed", "approved", "changes_requested", "rejected")
OPEN_OUTPUT_STATUSES = ("queued", "running")


class TaskOutput(UUIDPrimaryKey, Timestamps, Base):
    """One version of an AI employee's output on a task (Phase 12.1). The content is the AI task's report
    (agent_tasks.report), so what the model saw and returned stays checkable in one place."""

    __tablename__ = "task_outputs"
    __table_args__ = (
        CheckConstraint(_in("status", OUTPUT_STATUSES), name="status_valid"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint("status <> 'failed' OR error_code IS NOT NULL", name="failure_has_code"),
        CheckConstraint("status NOT IN ('approved', 'changes_requested', 'rejected') OR reviewed_at IS NOT NULL", name="review_has_date"),
        CheckConstraint("status <> 'changes_requested' OR length(trim(coalesce(review_note, ''))) > 0", name="changes_have_note"),
        UniqueConstraint("task_id", "version", name="uq_task_outputs_task_version"),
        # one waiting or running output per task
        Index("uq_task_outputs_one_open", "task_id", unique=True, postgresql_where=text("status IN ('queued', 'running')")),
    )

    task_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    agent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("agents.id", ondelete="SET NULL"), index=True)
    agent_task_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("agent_tasks.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="queued", index=True)
    instructions: Mapped[str | None] = mapped_column(Text)        # what the CEO added for this version (e.g. the change note)
    review_note: Mapped[str | None] = mapped_column(Text)         # the CEO's note when reviewing this version
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(50))
    error_message: Mapped[str | None] = mapped_column(String(500))
    # Phase 12.4: the stage this version was made for (null for tasks without stages)
    stage_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("task_stages.id", ondelete="SET NULL"), index=True)
