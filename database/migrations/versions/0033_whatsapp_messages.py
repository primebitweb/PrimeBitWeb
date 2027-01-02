"""Phase 15.1: WhatsApp messages written by AI employees, sent by the CEO from his phone.

outbound_messages gets a channel (email / whatsapp) and a phone (E.164); the email becomes optional for WhatsApp.
New status "ready": a WhatsApp message written and waiting for the CEO to send it himself.

Revision ID: 0033
Revises: 0032
Create Date: 2027-01-02 04:54:53.475653+00:00
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = '0033'
down_revision: str | None = '0032'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_STATUSES = "('queued', 'drafting', 'draft_failed', 'pending_approval', 'sent', 'send_failed', 'rejected', 'cancelled', 'expired')"
NEW_STATUSES = "('queued', 'drafting', 'draft_failed', 'pending_approval', 'ready', 'sent', 'send_failed', 'rejected', 'cancelled', 'expired')"


def _status(values: str) -> None:
    op.drop_constraint(op.f("ck_outbound_messages_status_valid"), "outbound_messages", type_="check")
    op.create_check_constraint(op.f("ck_outbound_messages_status_valid"), "outbound_messages", f"status IN {values}")


def upgrade() -> None:
    op.add_column('outbound_messages', sa.Column('channel', sa.String(length=10), server_default='email', nullable=False))
    op.add_column('outbound_messages', sa.Column('to_phone', sa.String(length=20), nullable=True))
    op.alter_column('outbound_messages', 'to_email', existing_type=sa.VARCHAR(length=254), nullable=True)
    op.drop_constraint(op.f("ck_outbound_messages_to_has_at"), "outbound_messages", type_="check")
    op.create_check_constraint(op.f("ck_outbound_messages_channel_valid"), "outbound_messages", "channel IN ('email', 'whatsapp')")
    op.create_check_constraint(op.f("ck_outbound_messages_has_address"), "outbound_messages",
                               "(channel = 'email' AND position('@' in coalesce(to_email, '')) > 1) OR (channel = 'whatsapp' AND to_phone IS NOT NULL)")
    op.create_check_constraint(op.f("ck_outbound_messages_ready_is_whatsapp"), "outbound_messages", "status <> 'ready' OR channel = 'whatsapp'")
    _status(NEW_STATUSES)


def downgrade() -> None:
    op.execute("DELETE FROM outbound_messages WHERE channel = 'whatsapp'")
    _status(OLD_STATUSES)
    op.drop_constraint(op.f("ck_outbound_messages_ready_is_whatsapp"), "outbound_messages", type_="check")
    op.drop_constraint(op.f("ck_outbound_messages_has_address"), "outbound_messages", type_="check")
    op.drop_constraint(op.f("ck_outbound_messages_channel_valid"), "outbound_messages", type_="check")
    op.create_check_constraint(op.f("ck_outbound_messages_to_has_at"), "outbound_messages", "position('@' in to_email) > 1")
    op.alter_column('outbound_messages', 'to_email', existing_type=sa.VARCHAR(length=254), nullable=False)
    op.drop_column('outbound_messages', 'to_phone')
    op.drop_column('outbound_messages', 'channel')
