"""Phase 15.2: reading the company inbox (read-only, IMAP) for replies, opt-outs and bounces.

inbound_emails keeps only emails about our messages or from known leads and clients; outbound_messages.email_ref is
the Message-ID we sent (replies point to it); system_controls remembers how far the inbox was read.

Revision ID: 0034
Revises: 0033
Create Date: 2027-01-02 05:30:31.888142+00:00
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = '0034'
down_revision: str | None = '0033'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('inbound_emails',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('imap_uidvalidity', sa.BigInteger(), nullable=False),
    sa.Column('imap_uid', sa.BigInteger(), nullable=False),
    sa.Column('message_id', sa.String(length=255), nullable=True),
    sa.Column('from_email', sa.String(length=254), nullable=False),
    sa.Column('from_name', sa.String(length=200), nullable=True),
    sa.Column('subject', sa.String(length=300), nullable=True),
    sa.Column('body_text', sa.Text(), nullable=True),
    sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('outbound_message_id', sa.Uuid(), nullable=True),
    sa.Column('lead_id', sa.Uuid(), nullable=True),
    sa.Column('client_id', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("kind IN ('reply', 'unsubscribe', 'auto_reply', 'bounce')", name=op.f('ck_inbound_emails_kind_valid')),
    sa.ForeignKeyConstraint(['client_id'], ['clients.id'], name=op.f('fk_inbound_emails_client_id_clients'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['lead_id'], ['leads.id'], name=op.f('fk_inbound_emails_lead_id_leads'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['outbound_message_id'], ['outbound_messages.id'], name=op.f('fk_inbound_emails_outbound_message_id_outbound_messages'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_inbound_emails')),
    sa.UniqueConstraint('imap_uidvalidity', 'imap_uid', name='imap_uid_unique')
    )
    op.create_index(op.f('ix_inbound_emails_client_id'), 'inbound_emails', ['client_id'], unique=False)
    op.create_index(op.f('ix_inbound_emails_lead_id'), 'inbound_emails', ['lead_id'], unique=False)
    op.create_index(op.f('ix_inbound_emails_message_id'), 'inbound_emails', ['message_id'], unique=False)
    op.create_index(op.f('ix_inbound_emails_outbound_message_id'), 'inbound_emails', ['outbound_message_id'], unique=False)
    op.create_index('ix_inbound_emails_received', 'inbound_emails', ['received_at'], unique=False)
    op.add_column('outbound_messages', sa.Column('email_ref', sa.String(length=255), nullable=True))
    op.create_index(op.f('ix_outbound_messages_email_ref'), 'outbound_messages', ['email_ref'], unique=False)
    op.add_column('system_controls', sa.Column('inbox_uidvalidity', sa.BigInteger(), nullable=True))
    op.add_column('system_controls', sa.Column('inbox_last_uid', sa.BigInteger(), nullable=True))
    op.add_column('system_controls', sa.Column('inbox_checked_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('system_controls', sa.Column('inbox_error', sa.String(length=300), nullable=True))
    op.execute("CREATE TRIGGER trg_inbound_emails_updated_at BEFORE UPDATE ON inbound_emails FOR EACH ROW EXECUTE FUNCTION set_updated_at()")


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_inbound_emails_updated_at ON inbound_emails")
    op.drop_column('system_controls', 'inbox_error')
    op.drop_column('system_controls', 'inbox_checked_at')
    op.drop_column('system_controls', 'inbox_last_uid')
    op.drop_column('system_controls', 'inbox_uidvalidity')
    op.drop_index(op.f('ix_outbound_messages_email_ref'), table_name='outbound_messages')
    op.drop_column('outbound_messages', 'email_ref')
    op.drop_index('ix_inbound_emails_received', table_name='inbound_emails')
    op.drop_index(op.f('ix_inbound_emails_outbound_message_id'), table_name='inbound_emails')
    op.drop_index(op.f('ix_inbound_emails_message_id'), table_name='inbound_emails')
    op.drop_index(op.f('ix_inbound_emails_lead_id'), table_name='inbound_emails')
    op.drop_index(op.f('ix_inbound_emails_client_id'), table_name='inbound_emails')
    op.drop_table('inbound_emails')
