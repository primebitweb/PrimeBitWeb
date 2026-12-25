"""Phase 5 / Clients: the clients table.

One row per client company; unique name and email (case-insensitive). Owner and creator
reference users with SET NULL. updated_at kept by the shared set_updated_at() trigger.
The clients.read / clients.manage permissions are added by the seed (db-init).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-24 17:43:56.371317+00:00
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = '0004'
down_revision: str | None = '0003'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('clients',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('contact_name', sa.String(length=120), nullable=True),
    sa.Column('email', sa.String(length=254), nullable=True),
    sa.Column('phone', sa.String(length=30), nullable=True),
    sa.Column('website', sa.String(length=255), nullable=True),
    sa.Column('country', sa.String(length=80), nullable=True),
    sa.Column('city', sa.String(length=80), nullable=True),
    sa.Column('industry', sa.String(length=100), nullable=True),
    sa.Column('source', sa.String(length=30), server_default='other', nullable=False),
    sa.Column('status', sa.String(length=20), server_default='active', nullable=False),
    sa.Column('preferred_language', sa.String(length=2), server_default='ar', nullable=False),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('owner_user_id', sa.Uuid(), nullable=True),
    sa.Column('created_by_user_id', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("preferred_language IN ('ar', 'en')", name=op.f('ck_clients_language_valid')),
    sa.CheckConstraint("source IN ('referral', 'website', 'social_media', 'freelance_platform', 'outreach', 'event', 'other')", name=op.f('ck_clients_source_valid')),
    sa.CheckConstraint("status IN ('active', 'on_hold', 'former')", name=op.f('ck_clients_status_valid')),
    sa.CheckConstraint('length(trim(name)) > 0', name=op.f('ck_clients_name_not_blank')),
    sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id'], name=op.f('fk_clients_created_by_user_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['owner_user_id'], ['users.id'], name=op.f('fk_clients_owner_user_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_clients'))
    )
    op.create_index(op.f('ix_clients_owner_user_id'), 'clients', ['owner_user_id'], unique=False)
    op.create_index(op.f('ix_clients_status'), 'clients', ['status'], unique=False)
    op.create_index('uq_clients_email_lower', 'clients', [sa.literal_column('lower(email)')], unique=True, postgresql_where=sa.text('email IS NOT NULL'))
    op.create_index('uq_clients_name_lower', 'clients', [sa.literal_column('lower(name)')], unique=True)
    op.execute("CREATE TRIGGER trg_clients_updated_at BEFORE UPDATE ON clients FOR EACH ROW EXECUTE FUNCTION set_updated_at()")


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_clients_updated_at ON clients")
    op.drop_index('uq_clients_name_lower', table_name='clients')
    op.drop_index('uq_clients_email_lower', table_name='clients', postgresql_where=sa.text('email IS NOT NULL'))
    op.drop_index(op.f('ix_clients_status'), table_name='clients')
    op.drop_index(op.f('ix_clients_owner_user_id'), table_name='clients')
    op.drop_table('clients')
