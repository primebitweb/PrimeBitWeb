"""Read the audit log (requires the audit.read permission)."""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_permission
from app.models import AuditLog

router = APIRouter(prefix="/audit-logs", tags=["audit"])


class AuditEntry(BaseModel):
    id: str
    occurred_at: datetime
    actor_type: str
    actor_label: str | None
    action: str
    entity_type: str | None
    entity_id: str | None = None
    details: dict[str, Any]
    ip_address: str | None
    request_id: str | None


class AuditPage(BaseModel):
    items: list[AuditEntry]
    next_cursor: str | None  # pass as ?cursor= to get the next (older) page


@router.get("", response_model=AuditPage, summary="Latest audit entries, newest first")
def list_audit_logs(
    limit: int = Query(50, ge=1, le=200),
    cursor: str | None = Query(None, max_length=100, description="next_cursor from the previous page"),
    action: str | None = Query(None, max_length=100, description="Filter by action prefix, e.g. 'auth.'"),
    entity_type: str | None = Query(None, max_length=50, description="e.g. 'department'"),
    entity_id: uuid.UUID | None = Query(None),
    _=Depends(require_permission("audit.read")),
    db: Session = Depends(get_db),
) -> AuditPage:
    q = select(AuditLog).order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc()).limit(limit + 1)
    if cursor:
        # Entries written in one transaction share occurred_at, so page on (occurred_at, id).
        try:
            ts, _, raw_id = cursor.partition("|")
            key = (datetime.fromisoformat(ts), uuid.UUID(raw_id))
        except ValueError:
            raise HTTPException(status_code=422, detail={"code": "invalid_cursor", "message": "Invalid cursor"}) from None
        q = q.where(tuple_(AuditLog.occurred_at, AuditLog.id) < key)
    if action:
        q = q.where(AuditLog.action.startswith(action, autoescape=True))
    if entity_type:
        q = q.where(AuditLog.entity_type == entity_type)
    if entity_id:
        q = q.where(AuditLog.entity_id == entity_id)
    rows = list(db.scalars(q))
    more = len(rows) > limit
    rows = rows[:limit]
    return AuditPage(
        items=[
            AuditEntry(
                id=str(r.id),
                occurred_at=r.occurred_at,
                actor_type=r.actor_type,
                actor_label=r.actor_label,
                action=r.action,
                entity_type=r.entity_type,
                entity_id=str(r.entity_id) if r.entity_id else None,
                details=r.details,
                ip_address=str(r.ip_address) if r.ip_address is not None else None,
                request_id=r.request_id,
            )
            for r in rows
        ],
        next_cursor=f"{rows[-1].occurred_at.isoformat()}|{rows[-1].id}" if more and rows else None,
    )
