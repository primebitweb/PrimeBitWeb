"""In-app notifications (Phase 5.8).

`notify()` adds notifications in the caller's transaction, so a notification exists only if the
thing it reports was saved. Rules:
- only active users, and only those with the permission needed to open what it links to;
- never to the person who caused it (you don't get told about your own actions);
- a `dedupe_key` makes a reminder appear once per user (insert ... on conflict do nothing).

Reminders (task overdue / due today, lead follow-up due, approval about to expire) have no
background worker yet (Phase 8): `run_reminders()` is called when someone opens the bell, the
notifications page or the dashboard. It is idempotent thanks to the dedupe keys.

Phase 11.2: a person who turned on email for a category also gets that category's notifications by email
(queued here, in the same transaction, and sent by the worker). Nothing else leaves the system.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import and_, delete, exists, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import ApprovalRequest, Lead, Notification, Permission, Task, User
from app.models.identity import role_permissions, user_roles
from app.models.leads import OPEN_STAGES

# type -> (category, default severity)
TYPES: dict[str, tuple[str, str]] = {
    "approval.requested": ("approvals", "info"),
    "approval.approved": ("approvals", "success"),
    "approval.rejected": ("approvals", "warning"),
    "approval.cancelled": ("approvals", "info"),
    "approval.expiring": ("approvals", "warning"),
    "approval.expired": ("approvals", "warning"),
    "task.assigned": ("tasks", "info"),
    "task.completed": ("tasks", "success"),
    "task.due_today": ("tasks", "info"),
    "task.overdue": ("tasks", "warning"),
    "lead.follow_up_due": ("leads", "info"),
    "lead.received": ("leads", "info"),
    "task.output_ready": ("tasks", "info"),
    "project.ready_to_close": ("tasks", "info"),   # Phase 12.2: every task of a project is done
    "leads.campaign_done": ("leads", "info"),      # Phase 13.1: a lead campaign finished scanning or importing
    "message.ready": ("approvals", "info"),        # Phase 15.1: a WhatsApp message is written, for the CEO to send
    "lead.replied": ("leads", "success"),          # Phase 15.2: a lead or client answered our email
    "lead.unsubscribed": ("leads", "warning"),     # Phase 15.2: answered «إلغاء»: added to do-not-contact
    "message.bounced": ("leads", "warning"),       # Phase 15.2: our email came back (the address doesn't work)
    "lead.no_reply": ("leads", "info"),            # Phase 15.3: no answer after the last scheduled follow-up
    "system.emergency_stop_on": ("system", "error"),
    "system.emergency_stop_off": ("system", "success"),
    "system.ai_paused": ("system", "warning"),
    "system.ai_resumed": ("system", "success"),
    "workflow.notice": ("workflows", "info"),
    "workflow.failed": ("workflows", "error"),
    "team.announcement": ("system", "info"),
}
CATEGORIES = ("approvals", "tasks", "leads", "workflows", "system")

EXPIRING_WITHIN = timedelta(hours=24)
READ_KEPT_DAYS = 90          # read notifications older than this are removed
REMINDERS_PER_RUN = 20       # per user and kind, so a first run on old data stays small


def types_in(category: str) -> list[str]:
    return [t for t, (c, _) in TYPES.items() if c == category]


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def company_today():
    return datetime.now(get_settings().company_tz).date()


def users_with_permission(db: Session, permission: str) -> list[User]:
    """Active users whose roles include `permission`."""
    has = exists().where(
        user_roles.c.user_id == User.id,
        user_roles.c.role_id == role_permissions.c.role_id,
        role_permissions.c.permission_id == Permission.id,
        Permission.key == permission,
    )
    return list(db.scalars(select(User).where(User.is_active.is_(True), has)))


def _allowed(db: Session, user_ids: set[uuid.UUID], permission: str | None) -> set[uuid.UUID]:
    if not user_ids:
        return set()
    q = select(User.id).where(User.id.in_(user_ids), User.is_active.is_(True))
    if permission:
        q = q.where(
            exists().where(
                user_roles.c.user_id == User.id,
                user_roles.c.role_id == role_permissions.c.role_id,
                role_permissions.c.permission_id == Permission.id,
                Permission.key == permission,
            )
        )
    return set(db.scalars(q))


def notify(
    db: Session,
    recipients: Iterable[User | uuid.UUID | None],
    type: str,
    *,
    title: str,
    params: dict[str, Any] | None = None,
    body: str | None = None,
    link: str | None = None,
    entity: tuple[str, uuid.UUID] | None = None,
    severity: str | None = None,
    need: str | None = None,
    actor: User | uuid.UUID | None = None,
    dedupe_key: str | None = None,
) -> int:
    """Add one notification per allowed recipient. Returns how many were created."""
    if type not in TYPES:
        raise ValueError(f"unknown notification type {type!r}")
    ids = {r.id if isinstance(r, User) else r for r in recipients if r is not None}
    actor_id = actor.id if isinstance(actor, User) else actor
    ids.discard(actor_id)
    ids = _allowed(db, ids, need)
    if not ids:
        return 0
    rows = [
        {
            "user_id": uid, "type": type, "severity": severity or TYPES[type][1], "title": title[:200],
            "body": body, "link": link, "params": params or {},
            "entity_type": entity[0] if entity else None, "entity_id": entity[1] if entity else None,
            "dedupe_key": dedupe_key,
        }
        for uid in ids
    ]
    stmt = insert(Notification).values(rows)
    if dedupe_key:
        stmt = stmt.on_conflict_do_nothing(
            index_elements=["user_id", "dedupe_key"], index_where=Notification.dedupe_key.is_not(None)
        )
    made = db.execute(stmt.returning(Notification.id, Notification.user_id)).all()
    created = [r[0] for r in made]
    if created:  # Phase 11.2: also by email, for people who turned it on for this category
        from app.core.email import queue_notification_emails
        from app.core.push import queue as queue_push

        queue_notification_emails(db, get_settings(), created, type, TYPES[type][0], title, params or {}, link)
        # Phase 11b: and as a push notification with sound to their devices (sent after the commit)
        queue_push(db, get_settings(), [r[1] for r in made], type, TYPES[type][0], title, params or {}, link)
    return len(created)


# --- reminders -------------------------------------------------------------------------------

def _task_params(t: Task) -> dict[str, Any]:
    return {"code": t.code, "title": t.title, "due_date": t.due_date.isoformat() if t.due_date else None}


def remind_user(db: Session, user: User) -> int:
    """This person's own reminders: their open tasks due today or overdue, their leads' follow-ups."""
    made = 0
    today = company_today()
    open_tasks = select(Task).where(Task.assignee_user_id == user.id, Task.status != "done", Task.due_date.is_not(None))
    for t in db.scalars(open_tasks.where(Task.due_date < today).order_by(Task.due_date).limit(REMINDERS_PER_RUN)):
        made += notify(db, [user], "task.overdue", title=f"Overdue: {t.code} {t.title}", params=_task_params(t),
                       link=f"/tasks/{t.id}", entity=("task", t.id), need="tasks.read",
                       dedupe_key=f"task.overdue:{t.id}:{t.due_date.isoformat()}")
    for t in db.scalars(open_tasks.where(Task.due_date == today).order_by(Task.created_at).limit(REMINDERS_PER_RUN)):
        made += notify(db, [user], "task.due_today", title=f"Due today: {t.code} {t.title}", params=_task_params(t),
                       link=f"/tasks/{t.id}", entity=("task", t.id), need="tasks.read",
                       dedupe_key=f"task.due_today:{t.id}:{today.isoformat()}")
    # Leads: the owner is reminded; a lead with no owner reminds the person who added it.
    mine = or_(Lead.owner_user_id == user.id, and_(Lead.owner_user_id.is_(None), Lead.created_by_user_id == user.id))
    due = select(Lead).where(mine, Lead.stage.in_(OPEN_STAGES), Lead.next_follow_up_at.is_not(None), Lead.next_follow_up_at <= now_utc())
    for lead in db.scalars(due.order_by(Lead.next_follow_up_at).limit(REMINDERS_PER_RUN)):
        made += notify(db, [user], "lead.follow_up_due", title=f"Follow up: {lead.name}",
                       params={"name": lead.name, "note": lead.next_follow_up_note, "at": lead.next_follow_up_at.isoformat()},
                       link=f"/leads/{lead.id}", entity=("lead", lead.id), need="leads.read",
                       dedupe_key=f"lead.follow_up:{lead.id}:{lead.next_follow_up_at.isoformat()}")
    return made


def remind_approvals(db: Session) -> int:
    """Waiting approvals that expire within 24 hours: tell everyone who can decide (once per request)."""
    made = 0
    soon = select(ApprovalRequest).where(
        ApprovalRequest.status == "pending", ApprovalRequest.expires_at > now_utc(), ApprovalRequest.expires_at <= now_utc() + EXPIRING_WITHIN
    )
    rows = list(db.scalars(soon.order_by(ApprovalRequest.expires_at).limit(REMINDERS_PER_RUN)))
    if not rows:
        return 0
    deciders = users_with_permission(db, "approvals.decide")
    for r in rows:
        made += notify(db, deciders, "approval.expiring", title=f"Expires soon: {r.code} {r.title}",
                       params={"code": r.code, "title": r.title, "action": r.action, "risk": r.risk, "expires_at": r.expires_at.isoformat()},
                       link=f"/approvals/{r.id}", entity=("approval", r.id), need="approvals.decide",
                       severity="error" if r.risk == "high" else "warning",
                       dedupe_key=f"approval.expiring:{r.id}")
    return made


def prune(db: Session, user: User) -> None:
    db.execute(delete(Notification).where(
        Notification.user_id == user.id, Notification.read_at.is_not(None),
        Notification.read_at < now_utc() - timedelta(days=READ_KEPT_DAYS),
    ))


def run_reminders(db: Session, user: User) -> None:
    """Called when the bell, the notifications page or the dashboard is opened. Caller commits."""
    from app.core.approvals import expire_due  # late import: approvals imports this module

    expire_due(db)
    remind_approvals(db)
    remind_user(db, user)
    prune(db, user)
