"""Your own notifications (Phase 5.8). Permission: notifications.read.

Nobody can see or change another person's notifications: every query is limited to the signed-in
user, and someone else's notification answers 404. Opening the list or the count also runs the
reminders (app.core.notify.run_reminders) until background jobs exist (Phase 8).
"""

import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.v1.clients import problem
from app.core.deps import AuthContext, get_db, require_permission
from app.core.notify import CATEGORIES, TYPES, now_utc, run_reminders, types_in
from app.models import Notification

router = APIRouter(prefix="/notifications", tags=["notifications"])
READ = require_permission("notifications.read")

Category = Literal["approvals", "tasks", "leads", "workflows", "system"]
assert set(Category.__args__) == set(CATEGORIES)


class NotificationItem(BaseModel):
    id: str
    type: str
    category: str
    severity: str
    title: str
    body: str | None
    params: dict[str, Any]
    link: str | None
    entity_type: str | None
    entity_id: str | None
    read_at: datetime | None
    created_at: datetime


class NotificationPage(BaseModel):
    items: list[NotificationItem]
    total: int
    unread: int
    unread_by_category: dict[str, int]
    limit: int
    offset: int


class UnreadCount(BaseModel):
    unread: int
    latest: list[NotificationItem]


def item(n: Notification) -> dict[str, Any]:
    return {
        "id": str(n.id), "type": n.type, "category": TYPES.get(n.type, ("system", "info"))[0], "severity": n.severity,
        "title": n.title, "body": n.body, "params": n.params or {}, "link": n.link,
        "entity_type": n.entity_type, "entity_id": str(n.entity_id) if n.entity_id else None,
        "read_at": n.read_at, "created_at": n.created_at,
    }


def mine(auth: AuthContext):
    return Notification.user_id == auth.user.id


def unread_counts(db: Session, auth: AuthContext) -> tuple[int, dict[str, int]]:
    rows = db.execute(
        select(Notification.type, func.count()).where(mine(auth), Notification.read_at.is_(None)).group_by(Notification.type)
    ).all()
    by_cat = {c: 0 for c in CATEGORIES}
    for t, n in rows:
        by_cat[TYPES.get(t, ("system", ""))[0]] += n
    return sum(by_cat.values()), by_cat


def refresh_reminders(db: Session, auth: AuthContext) -> None:
    run_reminders(db, auth.user)
    db.commit()


def get_own(db: Session, auth: AuthContext, notification_id: str) -> Notification:
    try:
        nid = uuid.UUID(notification_id)
    except ValueError:
        raise problem(404, "not_found", "Notification not found") from None
    n = db.scalar(select(Notification).where(Notification.id == nid, mine(auth)))
    if n is None:
        raise problem(404, "not_found", "Notification not found")
    return n


@router.get("", response_model=NotificationPage, summary="My notifications, newest first")
def list_notifications(
    status: Literal["all", "unread"] = "all",
    category: Category | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    auth: AuthContext = Depends(READ),
    db: Session = Depends(get_db),
) -> dict:
    refresh_reminders(db, auth)
    q = select(Notification).where(mine(auth))
    if status == "unread":
        q = q.where(Notification.read_at.is_(None))
    if category:
        q = q.where(Notification.type.in_(types_in(category)))
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(q.order_by(Notification.created_at.desc(), Notification.id.desc()).limit(limit).offset(offset))
    unread, by_cat = unread_counts(db, auth)
    return {"items": [item(n) for n in rows], "total": total, "unread": unread, "unread_by_category": by_cat, "limit": limit, "offset": offset}


@router.get("/unread", response_model=UnreadCount, summary="Unread count and the latest few (for the bell)")
def unread(latest: int = Query(8, ge=0, le=20), auth: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict:
    refresh_reminders(db, auth)
    count, _ = unread_counts(db, auth)
    rows = db.scalars(select(Notification).where(mine(auth)).order_by(Notification.created_at.desc(), Notification.id.desc()).limit(latest)) if latest else []
    return {"unread": count, "latest": [item(n) for n in rows]}


@router.post("/{notification_id}/read", response_model=NotificationItem, summary="Mark one as read")
def mark_read(notification_id: str, auth: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict:
    n = get_own(db, auth, notification_id)
    if n.read_at is None:
        n.read_at = now_utc()
        db.commit()
        db.refresh(n)
    return item(n)


@router.post("/{notification_id}/unread", response_model=NotificationItem, summary="Mark one as unread")
def mark_unread(notification_id: str, auth: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> dict:
    n = get_own(db, auth, notification_id)
    if n.read_at is not None:
        n.read_at = None
        db.commit()
        db.refresh(n)
    return item(n)


@router.post("/read-all", status_code=204, summary="Mark all (or one category) as read")
def mark_all_read(category: Category | None = None, auth: AuthContext = Depends(READ), db: Session = Depends(get_db)) -> Response:
    q = update(Notification).where(mine(auth), Notification.read_at.is_(None))
    if category:
        q = q.where(Notification.type.in_(types_in(category)))
    db.execute(q.values(read_at=now_utc()))
    db.commit()
    return Response(status_code=204)
