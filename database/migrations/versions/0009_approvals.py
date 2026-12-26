"""Phase 5.7: approval requests and the company-wide emergency stop.

approval_requests: APR-0001 numbers (approval_number_seq), action from the external-action
catalog, risk, exact payload (JSONB) + SHA-256 hash, status, requester (person or AI employee),
optional related lead/client/project/task, expiry, decision, execution. system_controls: one row
(id = 1) holding the emergency stop, created here switched off. approvals.read / approvals.request
are added by the seed (approvals.decide and agents.control already exist).

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-26 03:45:59.058706+00:00
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0009'
down_revision: str | None = '0008'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SEQUENCE approval_number_seq")
    op.create_table('system_controls',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('emergency_stop', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('emergency_reason', sa.String(length=500), nullable=True),
    sa.Column('emergency_changed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('emergency_changed_by_user_id', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("NOT emergency_stop OR length(trim(coalesce(emergency_reason, ''))) > 0", name=op.f('ck_system_controls_stop_has_reason')),
    sa.CheckConstraint('id = 1', name=op.f('ck_system_controls_single_row')),
    sa.ForeignKeyConstraint(['emergency_changed_by_user_id'], ['users.id'], name=op.f('fk_system_controls_emergency_changed_by_user_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_system_controls'))
    )
    op.create_table('approval_requests',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('number', sa.Integer(), server_default=sa.text("nextval('approval_number_seq')"), nullable=False),
    sa.Column('action', sa.String(length=30), nullable=False),
    sa.Column('risk', sa.String(length=10), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('payload_hash', sa.String(length=64), nullable=False),
    sa.Column('status', sa.String(length=20), server_default='pending', nullable=False),
    sa.Column('requested_by_user_id', sa.Uuid(), nullable=True),
    sa.Column('requested_by_agent_id', sa.Uuid(), nullable=True),
    sa.Column('related_type', sa.String(length=20), nullable=True),
    sa.Column('related_id', sa.Uuid(), nullable=True),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('decided_by_user_id', sa.Uuid(), nullable=True),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('decision_note', sa.String(length=1000), nullable=True),
    sa.Column('executed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('execution_note', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("action IN ('email.send', 'client.contact', 'social.publish', 'proposal.send', 'payment.make', 'website.modify', 'data.delete')", name=op.f('ck_approval_requests_action_valid')),
    sa.CheckConstraint("payload_hash ~ '^[0-9a-f]{64}$'", name=op.f('ck_approval_requests_payload_hash_sha256')),
    sa.CheckConstraint("related_type IS NULL OR related_type IN ('lead', 'client', 'project', 'task')", name=op.f('ck_approval_requests_related_type_valid')),
    sa.CheckConstraint("risk IN ('medium', 'high')", name=op.f('ck_approval_requests_risk_valid')),
    sa.CheckConstraint("status <> 'executed' OR executed_at IS NOT NULL", name=op.f('ck_approval_requests_executed_has_date')),
    sa.CheckConstraint("status <> 'rejected' OR length(trim(coalesce(decision_note, ''))) > 0", name=op.f('ck_approval_requests_rejection_has_reason')),
    sa.CheckConstraint("status = 'pending' OR decided_at IS NOT NULL OR status = 'expired'", name=op.f('ck_approval_requests_decided_has_date')),
    sa.CheckConstraint("status IN ('pending', 'approved', 'rejected', 'cancelled', 'expired', 'executed')", name=op.f('ck_approval_requests_status_valid')),
    sa.CheckConstraint('(related_type IS NULL) = (related_id IS NULL)', name=op.f('ck_approval_requests_related_together')),
    sa.CheckConstraint('length(trim(title)) > 0', name=op.f('ck_approval_requests_title_not_blank')),
    sa.CheckConstraint('requested_by_user_id IS NULL OR requested_by_agent_id IS NULL', name=op.f('ck_approval_requests_single_requester')),
    sa.ForeignKeyConstraint(['decided_by_user_id'], ['users.id'], name=op.f('fk_approval_requests_decided_by_user_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['requested_by_agent_id'], ['agents.id'], name=op.f('fk_approval_requests_requested_by_agent_id_agents'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['requested_by_user_id'], ['users.id'], name=op.f('fk_approval_requests_requested_by_user_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_approval_requests')),
    sa.UniqueConstraint('number', name=op.f('uq_approval_requests_number'))
    )
    op.create_index(op.f('ix_approval_requests_action'), 'approval_requests', ['action'], unique=False)
    op.create_index(op.f('ix_approval_requests_expires_at'), 'approval_requests', ['expires_at'], unique=False)
    op.create_index(op.f('ix_approval_requests_requested_by_agent_id'), 'approval_requests', ['requested_by_agent_id'], unique=False)
    op.create_index(op.f('ix_approval_requests_requested_by_user_id'), 'approval_requests', ['requested_by_user_id'], unique=False)
    op.create_index(op.f('ix_approval_requests_status'), 'approval_requests', ['status'], unique=False)
    for table in ("approval_requests", "system_controls"):
        op.execute(f"CREATE TRIGGER trg_{table}_updated_at BEFORE UPDATE ON {table} FOR EACH ROW EXECUTE FUNCTION set_updated_at()")
    op.execute("INSERT INTO system_controls (id, emergency_stop) VALUES (1, false)")


def downgrade() -> None:
    for table in ("system_controls", "approval_requests"):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_updated_at ON {table}")
    op.drop_index(op.f('ix_approval_requests_status'), table_name='approval_requests')
    op.drop_index(op.f('ix_approval_requests_requested_by_user_id'), table_name='approval_requests')
    op.drop_index(op.f('ix_approval_requests_requested_by_agent_id'), table_name='approval_requests')
    op.drop_index(op.f('ix_approval_requests_expires_at'), table_name='approval_requests')
    op.drop_index(op.f('ix_approval_requests_action'), table_name='approval_requests')
    op.drop_table('approval_requests')
    op.execute("DROP SEQUENCE IF EXISTS approval_number_seq")
    op.drop_table('system_controls')
