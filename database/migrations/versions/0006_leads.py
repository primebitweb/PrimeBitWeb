"""Phase 5.4 / CRM: leads and lead activities.

leads: potential clients moving through new → contacted → qualified → proposal → won / lost,
with value, follow-up date and a link to the client they became. lead_activities: the human
log of calls, WhatsApp, emails, meetings and notes (cascade with the lead).
updated_at kept by set_updated_at(). leads.read / leads.manage are added by the seed (db-init).

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-25 04:56:27.981603+00:00
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = '0006'
down_revision: str | None = '0005'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('leads',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('contact_name', sa.String(length=120), nullable=True),
    sa.Column('email', sa.String(length=254), nullable=True),
    sa.Column('phone', sa.String(length=16), nullable=True),
    sa.Column('website', sa.String(length=255), nullable=True),
    sa.Column('country', sa.String(length=80), nullable=True),
    sa.Column('city', sa.String(length=80), nullable=True),
    sa.Column('service', sa.String(length=200), nullable=True),
    sa.Column('source', sa.String(length=30), server_default='other', nullable=False),
    sa.Column('stage', sa.String(length=20), server_default='new', nullable=False),
    sa.Column('estimated_value', sa.Numeric(precision=12, scale=2), nullable=True),
    sa.Column('currency', sa.String(length=3), server_default='EGP', nullable=False),
    sa.Column('lost_reason', sa.String(length=500), nullable=True),
    sa.Column('notes', sa.Text(), nullable=True),
    sa.Column('next_follow_up_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('next_follow_up_note', sa.String(length=300), nullable=True),
    sa.Column('owner_user_id', sa.Uuid(), nullable=True),
    sa.Column('created_by_user_id', sa.Uuid(), nullable=True),
    sa.Column('converted_client_id', sa.Uuid(), nullable=True),
    sa.Column('converted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("currency IN ('EGP', 'USD', 'EUR', 'SAR', 'AED', 'KWD', 'QAR', 'GBP')", name=op.f('ck_leads_currency_valid')),
    sa.CheckConstraint("phone ~ '^\\+[1-9][0-9]{6,14}$'", name=op.f('ck_leads_phone_e164')),
    sa.CheckConstraint("source IN ('referral', 'website', 'social_media', 'freelance_platform', 'outreach', 'event', 'other')", name=op.f('ck_leads_source_valid')),
    sa.CheckConstraint("stage <> 'lost' OR length(trim(coalesce(lost_reason, ''))) > 0", name=op.f('ck_leads_lost_needs_reason')),
    sa.CheckConstraint("stage IN ('new', 'contacted', 'qualified', 'proposal', 'won', 'lost')", name=op.f('ck_leads_stage_valid')),
    sa.CheckConstraint('converted_client_id IS NULL OR converted_at IS NOT NULL', name=op.f('ck_leads_converted_has_date')),
    sa.CheckConstraint('estimated_value IS NULL OR estimated_value >= 0', name=op.f('ck_leads_value_not_negative')),
    sa.CheckConstraint('length(trim(name)) > 0', name=op.f('ck_leads_name_not_blank')),
    sa.ForeignKeyConstraint(['converted_client_id'], ['clients.id'], name=op.f('fk_leads_converted_client_id_clients'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id'], name=op.f('fk_leads_created_by_user_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['owner_user_id'], ['users.id'], name=op.f('fk_leads_owner_user_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_leads'))
    )
    op.create_index(op.f('ix_leads_converted_client_id'), 'leads', ['converted_client_id'], unique=False)
    op.create_index(op.f('ix_leads_email'), 'leads', ['email'], unique=False)
    op.create_index(op.f('ix_leads_next_follow_up_at'), 'leads', ['next_follow_up_at'], unique=False)
    op.create_index(op.f('ix_leads_owner_user_id'), 'leads', ['owner_user_id'], unique=False)
    op.create_index(op.f('ix_leads_stage'), 'leads', ['stage'], unique=False)
    op.create_table('lead_activities',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('lead_id', sa.Uuid(), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('created_by_user_id', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("kind IN ('note', 'call', 'whatsapp', 'email', 'meeting')", name=op.f('ck_lead_activities_kind_valid')),
    sa.CheckConstraint('length(trim(body)) > 0', name=op.f('ck_lead_activities_body_not_blank')),
    sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id'], name=op.f('fk_lead_activities_created_by_user_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['lead_id'], ['leads.id'], name=op.f('fk_lead_activities_lead_id_leads'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_lead_activities'))
    )
    op.create_index(op.f('ix_lead_activities_lead_id'), 'lead_activities', ['lead_id'], unique=False)
    for table in ("leads", "lead_activities"):
        op.execute(f"CREATE TRIGGER trg_{table}_updated_at BEFORE UPDATE ON {table} FOR EACH ROW EXECUTE FUNCTION set_updated_at()")


def downgrade() -> None:
    for table in ("lead_activities", "leads"):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_updated_at ON {table}")
    op.drop_index(op.f('ix_lead_activities_lead_id'), table_name='lead_activities')
    op.drop_table('lead_activities')
    op.drop_index(op.f('ix_leads_stage'), table_name='leads')
    op.drop_index(op.f('ix_leads_owner_user_id'), table_name='leads')
    op.drop_index(op.f('ix_leads_next_follow_up_at'), table_name='leads')
    op.drop_index(op.f('ix_leads_email'), table_name='leads')
    op.drop_index(op.f('ix_leads_converted_client_id'), table_name='leads')
    op.drop_table('leads')
