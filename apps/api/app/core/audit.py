"""Write entries to the append-only audit log."""

import ipaddress
import uuid
from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.models import AuditLog, User


def client_ip(request: Request | None) -> str | None:
    """The peer IP, or None when it is not a valid IP address (test clients, sockets)."""
    host = request.client.host if request is not None and request.client else None
    if not host:
        return None
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        return None


def record(
    db: Session,
    action: str,
    *,
    request: Request | None = None,
    user: User | None = None,
    actor_type: str | None = None,
    actor_label: str | None = None,
    entity_type: str | None = None,
    entity_id: uuid.UUID | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Add an audit entry to the session (the caller commits)."""
    entry = AuditLog(
        actor_type=actor_type or ("user" if user else "system"),
        actor_user_id=user.id if user else None,
        actor_label=actor_label or (user.email if user else None),
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details or {},
        ip_address=client_ip(request),
        request_id=getattr(request.state, "request_id", None) if request is not None else None,
    )
    db.add(entry)
    return entry
