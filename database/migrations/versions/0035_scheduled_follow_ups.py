"""Phase 15.3: scheduled follow-ups — outbound_messages.scheduled marks a follow-up the system asked for by itself.

Revision ID: 0035
Revises: 0034
Create Date: 2027-01-02 06:20:43.176491+00:00
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = '0035'
down_revision: str | None = '0034'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('outbound_messages', sa.Column('scheduled', sa.Boolean(), server_default=sa.text('false'), nullable=False))


def downgrade() -> None:
    op.drop_column('outbound_messages', 'scheduled')
