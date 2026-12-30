"""Push notifications (Phase 11b, CEO request): the browsers and phones that asked to get notifications with sound.

One row per device (browser or Home Screen app). The endpoint is the push service address the browser gave
(Apple, Google, Mozilla, Microsoft); p256dh and auth are the browser's public keys that the message is
encrypted for. Rows whose push service answers "gone" are removed automatically.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps, UUIDPrimaryKey


class PushSubscription(UUIDPrimaryKey, Timestamps, Base):
    __tablename__ = "push_subscriptions"
    __table_args__ = (
        CheckConstraint("left(endpoint, 8) = 'https://'", name="endpoint_https"),
        CheckConstraint("failures >= 0", name="failures_not_negative"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    endpoint: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    p256dh: Mapped[str] = mapped_column(String(200), nullable=False)
    auth: Mapped[str] = mapped_column(String(100), nullable=False)
    device: Mapped[str | None] = mapped_column(String(120))   # e.g. "iPhone", "Windows · Edge"
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failures: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
