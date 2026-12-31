"""Projects follow their tasks (Phase 12.2).

- A milestone that has tasks is done exactly when all of them are done (and reopens when one reopens). A milestone
  without tasks is ticked by hand, as before.
- A project still "planning" moves to "in progress" when work starts on one of its tasks.
- When the last open task of a project is done (and its milestones are), the people who manage projects are told it
  looks ready to close. The project is never closed by itself: a person decides.

Every automatic change is recorded in the activity log as done by the system, with what caused it.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.notify import notify, users_with_permission
from app.models import Project, ProjectMilestone, Task, User

WORKING = ("in_progress", "review", "done")
CLOSED_PROJECT = ("completed", "cancelled")


def milestone_progress(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[int, int]]:
    """milestone id -> (tasks, tasks done)."""
    if not ids:
        return {}
    rows = db.execute(select(Task.milestone_id, func.count(), func.count().filter(Task.status == "done"))
                      .where(Task.milestone_id.in_(ids)).group_by(Task.milestone_id)).all()
    return {m: (n, d) for m, n, d in rows}


def project_task_counts(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[int, int]]:
    """project id -> (top-level tasks, done). Subtasks are parts of their task, not counted twice."""
    if not ids:
        return {}
    rows = db.execute(select(Task.project_id, func.count(), func.count().filter(Task.status == "done"))
                      .where(Task.project_id.in_(ids), Task.parent_task_id.is_(None)).group_by(Task.project_id)).all()
    return {p: (n, d) for p, n, d in rows}


def sync_milestones(db: Session, ids: set[uuid.UUID | None], *, cause: str, request: Request | None, actor: User | None) -> list[dict]:
    changed = []
    ids = {i for i in ids if i}
    counts = milestone_progress(db, list(ids))
    now = datetime.now(timezone.utc)
    for mid in ids:
        m = db.get(ProjectMilestone, mid)
        if m is None or mid not in counts:
            continue
        total, done = counts[mid]
        should = total > 0 and done == total
        if m.done != should:
            m.done, m.done_at = should, (now if should else None)
            p = db.get(Project, m.project_id)
            audit.record(db, "project.milestone_done" if should else "project.milestone_reopened", request=request, user=actor,
                         entity_type="project", entity_id=m.project_id,
                         details={"code": p.code if p else None, "title": m.title, "automatic": True, "because": cause})
            changed.append({"milestone": m.title, "done": should})
    return changed


def after_task_change(db: Session, task: Task | None, *, before: dict[str, Any] | None, request: Request | None,
                      actor: User | None) -> None:
    """Call after a task was created, changed or deleted (before the commit). before: its earlier status, milestone and
    project (None for a new task). task: None when it was deleted."""
    before = before or {}
    cause = task.code if task is not None else before.get("code", "task")
    sync_milestones(db, {before.get("milestone_id"), task.milestone_id if task else None}, cause=cause, request=request, actor=actor)
    db.flush()
    projects = {before.get("project_id"), task.project_id if task else None} - {None}
    for pid in projects:
        p = db.get(Project, pid)
        if p is None:
            continue
        if task is not None and task.project_id == pid and task.status in WORKING and p.status == "planning":
            p.status = "in_progress"
            audit.record(db, "project.status_changed", request=request, user=actor, entity_type="project", entity_id=p.id,
                         details={"code": p.code, "name": p.name, "changes": {"status": ["planning", "in_progress"]},
                                  "automatic": True, "because": cause})
        became_done = task is not None and task.status == "done" and before.get("status") != "done"
        if became_done and p.status not in CLOSED_PROJECT and project_looks_done(db, p.id):
            notify(db, users_with_permission(db, "projects.manage"), "project.ready_to_close",
                   title=f"{p.code} {p.name}: every task is done — close the project?",
                   params={"code": p.code, "name": p.name}, link=f"/projects/{p.id}", entity=("project", p.id),
                   need="projects.read")


def project_looks_done(db: Session, project_id: uuid.UUID) -> bool:
    total, done = project_task_counts(db, [project_id]).get(project_id, (0, 0))
    if total == 0 or done < total:
        return False
    open_ms = db.scalar(select(func.count()).select_from(ProjectMilestone)
                        .where(ProjectMilestone.project_id == project_id, ProjectMilestone.done.is_(False))) or 0
    return open_ms == 0


def task_state(t: Task) -> dict[str, Any]:
    return {"code": t.code, "status": t.status, "milestone_id": t.milestone_id, "project_id": t.project_id}
