"""Phase 6: AI infrastructure — execution log and the global AI pause.

ai_runs: one row per request to the AI provider (or per request refused before it: paused,
emergency stop, daily limit, not configured): purpose, provider, model asked / used, status,
error code and safe message, HTTP status, latency, tokens (when the provider reports them),
short input/output previews, who asked (person or AI employee). Never the API key.
system_controls gains the AI pause (reason required while on). ai.read is added by the seed.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-28 04:45:23.188098+00:00
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = '0011'
down_revision: str | None = '0010'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('ai_runs',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('purpose', sa.String(length=50), nullable=False),
    sa.Column('provider', sa.String(length=30), nullable=False),
    sa.Column('model', sa.String(length=150), nullable=True),
    sa.Column('model_used', sa.String(length=150), nullable=True),
    sa.Column('status', sa.String(length=10), server_default='running', nullable=False),
    sa.Column('error_code', sa.String(length=50), nullable=True),
    sa.Column('error_message', sa.String(length=500), nullable=True),
    sa.Column('http_status', sa.Integer(), nullable=True),
    sa.Column('latency_ms', sa.Integer(), nullable=True),
    sa.Column('prompt_tokens', sa.Integer(), nullable=True),
    sa.Column('completion_tokens', sa.Integer(), nullable=True),
    sa.Column('total_tokens', sa.Integer(), nullable=True),
    sa.Column('usage_reported', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('structured', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('attempts', sa.Integer(), server_default=sa.text('1'), nullable=False),
    sa.Column('input_preview', sa.Text(), nullable=True),
    sa.Column('output_preview', sa.Text(), nullable=True),
    sa.Column('requested_by_user_id', sa.Uuid(), nullable=True),
    sa.Column('agent_id', sa.Uuid(), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status = 'running' OR finished_at IS NOT NULL", name=op.f('ck_ai_runs_finished_has_date')),
    sa.CheckConstraint("status IN ('running', 'success') OR error_code IS NOT NULL", name=op.f('ck_ai_runs_failure_has_code')),
    sa.CheckConstraint("status IN ('running', 'success', 'error', 'blocked')", name=op.f('ck_ai_runs_status_valid')),
    sa.CheckConstraint('coalesce(prompt_tokens, 0) >= 0 AND coalesce(completion_tokens, 0) >= 0 AND coalesce(total_tokens, 0) >= 0', name=op.f('ck_ai_runs_tokens_non_negative')),
    sa.CheckConstraint('latency_ms IS NULL OR latency_ms >= 0', name=op.f('ck_ai_runs_latency_non_negative')),
    sa.CheckConstraint('length(trim(purpose)) > 0', name=op.f('ck_ai_runs_purpose_not_blank')),
    sa.ForeignKeyConstraint(['agent_id'], ['agents.id'], name=op.f('fk_ai_runs_agent_id_agents'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['requested_by_user_id'], ['users.id'], name=op.f('fk_ai_runs_requested_by_user_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_ai_runs'))
    )
    op.create_index(op.f('ix_ai_runs_agent_id'), 'ai_runs', ['agent_id'], unique=False)
    op.create_index(op.f('ix_ai_runs_requested_by_user_id'), 'ai_runs', ['requested_by_user_id'], unique=False)
    op.create_index('ix_ai_runs_started_at', 'ai_runs', ['started_at'], unique=False)
    op.create_index('ix_ai_runs_status_started', 'ai_runs', ['status', 'started_at'], unique=False)
    op.add_column('system_controls', sa.Column('ai_paused', sa.Boolean(), server_default=sa.text('false'), nullable=False))
    op.add_column('system_controls', sa.Column('ai_pause_reason', sa.String(length=500), nullable=True))
    op.add_column('system_controls', sa.Column('ai_pause_changed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('system_controls', sa.Column('ai_pause_changed_by_user_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f('fk_system_controls_ai_pause_changed_by_user_id_users'), 'system_controls', 'users', ['ai_pause_changed_by_user_id'], ['id'], ondelete='SET NULL')
    op.create_check_constraint(op.f('ck_system_controls_ai_pause_has_reason'), 'system_controls', "NOT ai_paused OR length(trim(coalesce(ai_pause_reason, ''))) > 0")


def downgrade() -> None:
    op.drop_constraint(op.f('ck_system_controls_ai_pause_has_reason'), 'system_controls', type_='check')
    op.drop_constraint(op.f('fk_system_controls_ai_pause_changed_by_user_id_users'), 'system_controls', type_='foreignkey')
    op.drop_column('system_controls', 'ai_pause_changed_by_user_id')
    op.drop_column('system_controls', 'ai_pause_changed_at')
    op.drop_column('system_controls', 'ai_pause_reason')
    op.drop_column('system_controls', 'ai_paused')
    op.drop_index('ix_ai_runs_status_started', table_name='ai_runs')
    op.drop_index('ix_ai_runs_started_at', table_name='ai_runs')
    op.drop_index(op.f('ix_ai_runs_requested_by_user_id'), table_name='ai_runs')
    op.drop_index(op.f('ix_ai_runs_agent_id'), table_name='ai_runs')
    op.drop_table('ai_runs')
