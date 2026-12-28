"""Phase 5.8: notifications carry what the interface needs to show them in the reader's language.

params (JSONB): values for the text (number, title, who, ...); entity_type / entity_id: the
record the notification is about (both or neither); dedupe_key: a reminder is created once per
user and key (unique per user when set). Index for "newest first for one user". No new
permissions: everyone with notifications.read sees only their own notifications.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-28 04:05:10.989308+00:00
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0010'
down_revision: str | None = '0009'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('notifications', sa.Column('params', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False))
    op.add_column('notifications', sa.Column('entity_type', sa.String(length=30), nullable=True))
    op.add_column('notifications', sa.Column('entity_id', sa.Uuid(), nullable=True))
    op.add_column('notifications', sa.Column('dedupe_key', sa.String(length=200), nullable=True))
    op.create_check_constraint(op.f('ck_notifications_entity_together'), 'notifications', '(entity_type IS NULL) = (entity_id IS NULL)')
    op.create_index('ix_notifications_user_created', 'notifications', ['user_id', 'created_at'], unique=False)
    op.create_index('uq_notifications_user_dedupe', 'notifications', ['user_id', 'dedupe_key'], unique=True, postgresql_where=sa.text('dedupe_key IS NOT NULL'))


def downgrade() -> None:
    op.drop_index('uq_notifications_user_dedupe', table_name='notifications', postgresql_where=sa.text('dedupe_key IS NOT NULL'))
    op.drop_index('ix_notifications_user_created', table_name='notifications')
    op.drop_constraint(op.f('ck_notifications_entity_together'), 'notifications', type_='check')
    op.drop_column('notifications', 'dedupe_key')
    op.drop_column('notifications', 'entity_id')
    op.drop_column('notifications', 'entity_type')
    op.drop_column('notifications', 'params')
