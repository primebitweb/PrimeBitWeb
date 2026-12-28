"""Approval queue, emergency stop and the execution guard.

Rules (security.md):
- Every external or irreversible action (APPROVAL_ACTIONS) needs an approved request first.
- Approval is bound to the exact payload through its SHA-256 hash; a different payload is refused.
- An approval is used once, only before it expires, and never while the emergency stop is on.
- Approving is impossible while the emergency stop is on. Rejecting needs a reason.
- Every decision, expiry, execution and refusal is written to the audit log.
Executors (AI tools from Phase 7) must call consume_approval() right before acting.
"""

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.ai.policy import ACTION_RISK, APPROVAL_ACTIONS, WORKFLOW_ACTIONS
from app.core import audit
from app.core.notify import notify, users_with_permission
from app.models import Agent, ApprovalRequest, SystemControl, User

MAX_PAYLOAD_BYTES = 20_000
DEFAULT_EXPIRY_HOURS = 72
MAX_EXPIRY_HOURS = 720  # 30 days


class ApprovalError(Exception):
    def __init__(self, status: int, code: str, message: str, field: str | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.field = status, code, message, field


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def canonical_json(payload: dict[str, Any]) -> str:
    def default(o: Any) -> Any:
        if isinstance(o, Decimal):
            return str(o)
        raise TypeError(f"Not JSON serializable: {type(o).__name__}")

    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=default)


def payload_hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


# ---------- emergency stop ----------

def get_controls(db: Session) -> SystemControl:
    """The single controls row (created switched off if a database was built without the migration)."""
    row = db.get(SystemControl, 1)
    if row is None:
        db.execute(insert(SystemControl).values(id=1, emergency_stop=False).on_conflict_do_nothing())
        db.flush()
        row = db.get(SystemControl, 1)
    return row


def emergency_state(db: Session) -> dict[str, Any]:
    c = get_controls(db)
    return {"active": c.emergency_stop, "reason": c.emergency_reason, "changed_at": c.emergency_changed_at}


def set_emergency_stop(db: Session, *, active: bool, reason: str | None, user: User, request: Request | None = None) -> SystemControl:
    c = get_controls(db)
    reason = (reason or "").strip() or None
    if active and not reason:
        raise ApprovalError(422, "reason_required", "Write why you are stopping everything", "reason")
    if c.emergency_stop == active:
        return c
    previous_reason = c.emergency_reason
    c.emergency_stop = active
    c.emergency_reason = reason if active else None
    c.emergency_changed_at = now_utc()
    c.emergency_changed_by_user_id = user.id
    audit.record(db, "system.emergency_stop_on" if active else "system.emergency_stop_off", request=request, user=user,
                 entity_type="system", details={"reason": reason} if active else {"previous_reason": previous_reason})
    everyone = db.scalars(select(User).where(User.is_active.is_(True)))
    if active:
        notify(db, everyone, "system.emergency_stop_on", title="Emergency stop is ON", body=reason,
               params={"reason": reason, "by": user.full_name}, link="/approvals", actor=user)
    else:
        notify(db, everyone, "system.emergency_stop_off", title="Emergency stop is off",
               params={"by": user.full_name}, link="/approvals", actor=user)
    return c


# ---------- requests ----------

def _params(r: ApprovalRequest, **extra: Any) -> dict[str, Any]:
    return {"code": r.code, "title": r.title, "action": r.action, "risk": r.risk, **{k: v for k, v in extra.items() if v is not None}}


def expire_due(db: Session) -> int:
    """Mark pending requests whose time ran out as expired (audited as the system)."""
    now = now_utc()
    rows = list(db.scalars(select(ApprovalRequest).where(ApprovalRequest.status == "pending", ApprovalRequest.expires_at <= now).with_for_update(skip_locked=True)))
    for r in rows:
        r.status = "expired"
        audit.record(db, "approval.expired", actor_type="system", actor_label="system", entity_type="approval", entity_id=r.id,
                     details={"code": r.code, "action": r.action, "title": r.title, "expired_at": r.expires_at.isoformat()})
        notify(db, [r.requested_by_user_id], "approval.expired", title=f"Expired without a decision: {r.code} {r.title}",
               params=_params(r), link=f"/approvals/{r.id}", entity=("approval", r.id), need="approvals.read",
               dedupe_key=f"approval.expired:{r.id}")
    if rows:
        db.flush()
    return len(rows)


def create_request(
    db: Session,
    *,
    action: str,
    title: str,
    payload: dict[str, Any],
    requested_by_user: User | None = None,
    requested_by_agent: Agent | None = None,
    requested_by_workflow_run: Any | None = None,  # WorkflowRun (Phase 8 approval checkpoint)
    related: tuple[str, uuid.UUID] | None = None,
    expires_in_hours: int = DEFAULT_EXPIRY_HOURS,
    request: Request | None = None,
) -> ApprovalRequest:
    if action not in APPROVAL_ACTIONS:
        raise ApprovalError(422, "invalid_action", "This action does not go through approvals", "action")
    if sum(x is not None for x in (requested_by_user, requested_by_agent, requested_by_workflow_run)) != 1:
        raise ApprovalError(422, "requester_required", "A request needs exactly one requester (a person, an AI employee or a workflow)")
    if action in WORKFLOW_ACTIONS and requested_by_workflow_run is None:
        raise ApprovalError(422, "workflow_only", "Only a workflow can ask for this action", "action")
    if requested_by_agent is not None and action not in (requested_by_agent.permissions or []):
        # An AI employee may only ask for actions it has been allowed to do (AI employee permissions, 5.2).
        raise ApprovalError(403, "agent_not_permitted", "This AI employee is not allowed to ask for this action")
    if not 1 <= expires_in_hours <= MAX_EXPIRY_HOURS:
        raise ApprovalError(422, "invalid_expiry", f"Expiry must be between 1 and {MAX_EXPIRY_HOURS} hours", "expires_in_hours")
    if len(canonical_json(payload).encode("utf-8")) > MAX_PAYLOAD_BYTES:
        raise ApprovalError(422, "payload_too_large", "The request details are too long", "content")
    r = ApprovalRequest(
        action=action, risk=ACTION_RISK[action], title=" ".join(title.split()), payload=payload, payload_hash=payload_hash(payload),
        status="pending", requested_by_user_id=requested_by_user.id if requested_by_user else None,
        requested_by_agent_id=requested_by_agent.id if requested_by_agent else None,
        workflow_run_id=requested_by_workflow_run.id if requested_by_workflow_run is not None else None,
        related_type=related[0] if related else None, related_id=related[1] if related else None,
        expires_at=now_utc() + timedelta(hours=expires_in_hours),
    )
    db.add(r)
    db.flush()
    db.refresh(r)
    audit.record(
        db, "approval.requested", request=request, user=requested_by_user,
        actor_type="agent" if requested_by_agent else ("system" if requested_by_workflow_run is not None else None),
        actor_label=requested_by_agent.name if requested_by_agent else (
            f"workflow {requested_by_workflow_run.code}" if requested_by_workflow_run is not None else None),
        entity_type="approval", entity_id=r.id,
        details={"code": r.code, "action": r.action, "risk": r.risk, "title": r.title, "payload_hash": r.payload_hash,
                 "expires_at": r.expires_at.isoformat(), **({"related": {"type": related[0], "id": str(related[1])}} if related else {})},
    )
    if requested_by_user:
        by = requested_by_user.full_name
    elif requested_by_agent:
        by = requested_by_agent.name
    else:
        by = requested_by_workflow_run.workflow_name
    notify(db, users_with_permission(db, "approvals.decide"), "approval.requested", title=f"Approval requested: {r.code} {r.title}",
           params=_params(r, by=by, by_agent=bool(requested_by_agent) or None, by_workflow=(requested_by_workflow_run is not None) or None,
                          expires_at=r.expires_at.isoformat()),
           link=f"/approvals/{r.id}", entity=("approval", r.id), need="approvals.decide",
           severity="warning" if r.risk == "high" else "info", actor=requested_by_user)
    return r


def decide(db: Session, r: ApprovalRequest, *, approve: bool, user: User, note: str | None, request: Request | None = None) -> ApprovalRequest:
    expire_due(db)
    db.refresh(r)
    if r.status != "pending":
        raise ApprovalError(409, f"approval_{r.status}", f"This request is already {r.status}")
    note = (note or "").strip() or None
    if approve and get_controls(db).emergency_stop:
        raise ApprovalError(409, "emergency_stop_active", "The emergency stop is on; nothing can be approved until it is turned off")
    if not approve and not note:
        raise ApprovalError(422, "reason_required", "Write why you reject this request", "note")
    r.status = "approved" if approve else "rejected"
    r.decided_by_user_id = user.id
    r.decided_at = now_utc()
    r.decision_note = note
    audit.record(db, "approval.approved" if approve else "approval.rejected", request=request, user=user, entity_type="approval", entity_id=r.id,
                 details={"code": r.code, "action": r.action, "title": r.title, "note": note, "payload_hash": r.payload_hash,
                          "self_approved": bool(approve and r.requested_by_user_id == user.id)})
    notify(db, [r.requested_by_user_id], "approval.approved" if approve else "approval.rejected",
           title=f"{'Approved' if approve else 'Rejected'}: {r.code} {r.title}", body=note,
           params=_params(r, by=user.full_name, note=note), link=f"/approvals/{r.id}", entity=("approval", r.id),
           need="approvals.read", actor=user)
    return r


def cancel(db: Session, r: ApprovalRequest, *, user: User, note: str | None, request: Request | None = None) -> ApprovalRequest:
    expire_due(db)
    db.refresh(r)
    if r.status not in ("pending", "approved"):
        raise ApprovalError(409, f"approval_{r.status}", f"This request is already {r.status}")
    r.status = "cancelled"
    r.decided_at = r.decided_at or now_utc()
    r.decided_by_user_id = r.decided_by_user_id or user.id
    note = (note or "").strip() or None
    audit.record(db, "approval.cancelled", request=request, user=user, entity_type="approval", entity_id=r.id,
                 details={"code": r.code, "action": r.action, "title": r.title, "note": note})
    notify(db, [r.requested_by_user_id], "approval.cancelled", title=f"Withdrawn: {r.code} {r.title}", body=note,
           params=_params(r, by=user.full_name, note=note), link=f"/approvals/{r.id}", entity=("approval", r.id),
           need="approvals.read", actor=user)
    return r


def consume_approval(db: Session, approval_id: uuid.UUID, *, action: str, payload: dict[str, Any], executor: str) -> ApprovalRequest:
    """The execution guard. Call it right before doing the external action; it either marks the
    approval as used and returns it, or refuses (and records the refusal) with an ApprovalError.

    Uses a row lock so the same approval can never be used twice, even by two workers at once.
    """
    r = db.scalar(select(ApprovalRequest).where(ApprovalRequest.id == approval_id).with_for_update())

    def refuse(code: str, message: str) -> ApprovalError:
        if r is not None:
            audit.record(db, "approval.execution_blocked", actor_type="system", actor_label=executor, entity_type="approval", entity_id=r.id,
                         details={"code": r.code, "reason": code, "action": action})
            db.commit()
        return ApprovalError(409, code, message)

    if r is None:
        raise ApprovalError(404, "approval_not_found", "Approval not found")
    if get_controls(db).emergency_stop:
        raise refuse("emergency_stop_active", "The emergency stop is on")
    if r.status == "executed":
        raise refuse("approval_used", "This approval was already used")
    if r.status != "approved":
        raise refuse("approval_not_approved", f"This request is {r.status}, not approved")
    if r.expires_at <= now_utc():
        raise refuse("approval_expired", "This approval expired before it was used")
    if r.action != action:
        raise refuse("approval_action_mismatch", "The approval is for a different action")
    if payload_hash(payload) != r.payload_hash:
        raise refuse("approval_payload_mismatch", "What is about to run is not what was approved")
    r.status = "executed"
    r.executed_at = now_utc()
    r.execution_note = f"Run by {executor}"
    audit.record(db, "approval.executed", actor_type="system", actor_label=executor, entity_type="approval", entity_id=r.id,
                 details={"code": r.code, "action": r.action, "payload_hash": r.payload_hash})
    db.flush()
    return r


def mark_requester_agent_removed(db: Session, agent_id: uuid.UUID) -> None:
    """Pending requests of a deleted AI employee are cancelled (nobody is left to act on them)."""
    for r in db.scalars(select(ApprovalRequest).where(ApprovalRequest.requested_by_agent_id == agent_id, ApprovalRequest.status.in_(("pending", "approved")))):
        r.status = "cancelled"
        r.decided_at = r.decided_at or now_utc()
        audit.record(db, "approval.cancelled", actor_type="system", actor_label="system", entity_type="approval", entity_id=r.id,
                     details={"code": r.code, "action": r.action, "title": r.title, "note": "AI employee deleted"})
