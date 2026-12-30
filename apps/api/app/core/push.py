"""Push notifications with sound (Phase 11b, CEO request).

When a notification is created for someone who turned on push for its category, a push message goes to each of
their devices (a Home Screen app on the iPhone, Chrome or Edge on the PC) through the browser's push service,
encrypted for that device and signed with the server's VAPID key (Web Push standard, via `pywebpush`).

Messages are collected during the database transaction and sent right after it commits, in a background thread,
so a page never waits for Apple or Google and nothing is sent for work that was rolled back. A device whose push
service answers 404/410 (unsubscribed, app removed) is deleted. Push is an internal message to our own people, so
it is not blocked by the emergency stop.
"""

from __future__ import annotations

import base64
import json
import logging
import threading
from datetime import datetime, timezone
from typing import Any

import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pywebpush import WebPushException, webpush
from sqlalchemy import delete, event, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.email import notification_text
from app.models import PushSubscription, User

logger = logging.getLogger("app.push")
PENDING = "pbw_push"
TTL_SECONDS = 24 * 3600      # a phone that is off gets it when it comes back, for up to a day
TIMEOUT_SECONDS = 10
GONE = (404, 410)

# Tests replace this with a session that answers locally.
SESSION_FACTORY = requests.Session


def b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def generate_keys() -> tuple[str, str]:
    """A new VAPID key pair: (public key for browsers, private key for .env), both base64url."""
    key = ec.generate_private_key(ec.SECP256R1())
    private = key.private_numbers().private_value.to_bytes(32, "big")
    public = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return b64url(public), b64url(private)


def message(lang: str, type_: str, title: str, params: dict[str, Any], link: str | None) -> dict[str, Any]:
    heading, body = notification_text(lang, type_, title, params)
    if lang != "ar" and not body:
        heading, body = "PrimeBitWeb", title
    return {"title": heading[:120], "body": body[:300], "url": link or "/notifications", "tag": type_}


def queue(db: Session, settings: Settings, user_ids: list, type_: str, category: str, title: str,
          params: dict[str, Any], link: str | None) -> int:
    """Remember push messages for the devices of these people (those who chose this category); sent after commit."""
    if not user_ids or not settings.push_configured:
        return 0
    rows = db.execute(select(PushSubscription, User.preferred_language).join(User, User.id == PushSubscription.user_id)
                      .where(PushSubscription.user_id.in_(user_ids), User.is_active.is_(True),
                             User.push_categories.contains([category]))).all()
    pending = db.info.setdefault(PENDING, [])
    for sub, lang in rows:
        pending.append((sub.id, _info(sub), json.dumps(message(lang, type_, title, params, link), ensure_ascii=False)))
    return len(rows)


def _info(sub: PushSubscription) -> dict[str, Any]:
    return {"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}}


def send_one(settings: Settings, info: dict[str, Any], data: str) -> int:
    """Send one message; returns the push service's HTTP status (201 = accepted)."""
    session = SESSION_FACTORY()
    try:
        r = webpush(info, data, vapid_private_key=settings.vapid_private_key.get_secret_value(),
                    vapid_claims={"sub": settings.vapid_contact}, ttl=TTL_SECONDS, timeout=TIMEOUT_SECONDS,
                    headers={"Urgency": "high"}, requests_session=session)
        return r.status_code
    except WebPushException as e:
        return e.response.status_code if e.response is not None else 0
    except Exception:  # network trouble or a malformed device record: count it as "no answer"
        logger.exception("Push send error")
        return 0
    finally:
        session.close()


def deliver(engine: Engine, settings: Settings, items: list[tuple]) -> dict[str, int]:
    """Send messages and keep the device list clean. Runs outside any request."""
    stats = {"sent": 0, "gone": 0, "failed": 0}
    now = datetime.now(timezone.utc)
    with Session(engine) as db:
        for sub_id, info, data in items:
            status = send_one(settings, info, data)
            if 200 <= status < 300:
                stats["sent"] += 1
                db.execute(update(PushSubscription).where(PushSubscription.id == sub_id)
                           .values(last_success_at=now, failures=0))
            elif status in GONE:
                stats["gone"] += 1
                db.execute(delete(PushSubscription).where(PushSubscription.id == sub_id))
            else:
                stats["failed"] += 1
                logger.warning("Push to %s failed with %s", info["endpoint"].split("/")[2], status or "no answer")
                db.execute(update(PushSubscription).where(PushSubscription.id == sub_id)
                           .values(failures=PushSubscription.failures + 1))
        db.commit()
    return stats


def send_now(db: Session, settings: Settings, subs: list[PushSubscription], msg: dict[str, Any]) -> dict[str, int]:
    """Send to these devices right away and wait (the "Send a test" button)."""
    return deliver(db.get_bind(), settings, [(s.id, _info(s), json.dumps(msg, ensure_ascii=False)) for s in subs])


@event.listens_for(Session, "after_commit")
def _send_after_commit(session: Session) -> None:
    items = session.info.pop(PENDING, None)
    if not items:
        return
    from app.core.config import get_settings

    engine, settings = session.get_bind(), get_settings()
    threading.Thread(target=_safe_deliver, args=(engine, settings, items), name="push-send", daemon=True).start()


def _safe_deliver(engine: Engine, settings: Settings, items: list[tuple]) -> None:
    try:
        deliver(engine, settings, items)
    except Exception:  # never let a push problem surface anywhere else
        logger.exception("Push delivery failed")


@event.listens_for(Session, "after_rollback")
def _drop_after_rollback(session: Session) -> None:
    session.info.pop(PENDING, None)
