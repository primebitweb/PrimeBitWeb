"""Push notifications with sound (Phase 11b): each signed-in person turns them on for their own devices.

  GET    /push/config                 is it set up, the server's public key, your devices
  POST   /push/subscriptions          this device: save (or move to you) the browser's push subscription
  POST   /push/unsubscribe            this device: stop (by its endpoint)
  DELETE /push/subscriptions/{id}     one of your devices: stop
  POST   /push/test                   send a test to all your devices now and say what happened

Which notifications are pushed is your choice of categories (PATCH /auth/me push_categories).
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.deps import AuthContext, get_auth, get_db
from app.core.notify import CATEGORIES
from app.core.push import message, send_now
from app.models import PushSubscription

router = APIRouter(prefix="/push", tags=["push notifications"])
MAX_DEVICES = 10


def problem(status: int, code: str, message_: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message_})


class Keys(BaseModel):
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=8, max_length=100)


class SubscriptionIn(BaseModel):
    endpoint: str = Field(min_length=12, max_length=2000, pattern=r"^https://")
    keys: Keys
    device: str | None = Field(None, max_length=120)


class EndpointIn(BaseModel):
    endpoint: str = Field(min_length=12, max_length=2000)


def _device(s: PushSubscription) -> dict[str, Any]:
    return {"id": str(s.id), "device": s.device, "created_at": s.created_at.isoformat(),
            "last_success_at": s.last_success_at.isoformat() if s.last_success_at else None, "failures": s.failures,
            "service": s.endpoint.split("/")[2], "tail": s.endpoint[-24:]}   # lets a browser recognise itself


@router.get("/config")
def push_config(request: Request, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> dict[str, Any]:
    s = request.app.state.settings
    subs = db.scalars(select(PushSubscription).where(PushSubscription.user_id == auth.user.id)
                      .order_by(PushSubscription.created_at)).all()
    return {"configured": s.push_configured, "public_key": s.vapid_public_key or None,
            "categories": list(auth.user.push_categories or []), "devices": [_device(x) for x in subs]}


@router.post("/subscriptions", status_code=201)
def subscribe(body: SubscriptionIn, request: Request, auth: AuthContext = Depends(get_auth),
              db: Session = Depends(get_db)) -> dict[str, Any]:
    if not request.app.state.settings.push_configured:
        raise problem(409, "push_not_configured", "Push notifications are not set up on the server yet")
    sub = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    if sub is None:
        count = db.scalar(select(func.count()).select_from(PushSubscription).where(PushSubscription.user_id == auth.user.id))
        if count >= MAX_DEVICES:
            raise problem(422, "too_many_devices", f"At most {MAX_DEVICES} devices; remove one first")
        sub = PushSubscription(user_id=auth.user.id, endpoint=body.endpoint)
        db.add(sub)
    sub.user_id, sub.p256dh, sub.auth, sub.device, sub.failures = auth.user.id, body.keys.p256dh, body.keys.auth, body.device, 0
    if not auth.user.push_categories:  # first device: everything, the person narrows it down in Settings
        auth.user.push_categories = list(CATEGORIES)
    db.flush()
    audit.record(db, "push.subscribed", request=request, user=auth.user, entity_type="push_subscription", entity_id=sub.id,
                 details={"device": body.device, "service": body.endpoint.split("/")[2]})
    db.commit()
    return _device(sub)


def _remove(db: Session, request: Request, auth: AuthContext, sub: PushSubscription | None) -> None:
    if sub is None or sub.user_id != auth.user.id:
        return
    audit.record(db, "push.unsubscribed", request=request, user=auth.user, entity_type="push_subscription", entity_id=sub.id,
                 details={"device": sub.device})
    db.delete(sub)
    db.commit()


@router.post("/unsubscribe", status_code=204)
def unsubscribe(body: EndpointIn, request: Request, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> None:
    _remove(db, request, auth, db.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint)))


@router.delete("/subscriptions/{sub_id}", status_code=204)
def remove_device(sub_id: uuid.UUID, request: Request, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> None:
    sub = db.get(PushSubscription, sub_id)
    if sub is None or sub.user_id != auth.user.id:
        raise problem(404, "not_found", "Device not found")
    _remove(db, request, auth, sub)


@router.post("/test")
def push_test(request: Request, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> dict[str, Any]:
    s = request.app.state.settings
    if not s.push_configured:
        raise problem(409, "push_not_configured", "Push notifications are not set up on the server yet")
    subs = db.scalars(select(PushSubscription).where(PushSubscription.user_id == auth.user.id)).all()
    if not subs:
        raise problem(422, "no_devices", "Turn on notifications on a device first")
    ar = auth.user.preferred_language == "ar"
    msg = message(auth.user.preferred_language, "push.test", "", {}, "/settings") | (
        {"title": "الإشعارات شغالة 🔔", "body": "كده هيوصلك أي تنبيه جديد بصوت على الجهاز ده."} if ar
        else {"title": "Notifications work 🔔", "body": "New notifications will now reach this device with sound."})
    stats = send_now(db, s, list(subs), msg)
    db.expire_all()
    return stats | {"devices": len(subs)}
