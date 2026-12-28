"""Phase 8: workflow engine.

workflows: definitions (steps as JSON, validated by the app), trigger (manual / daily / weekly at a
time in the company time zone), on/off, the person scheduled runs act for, built-in flag.
workflow_runs: each run with a copy of the steps, status, current step, retry time; readable number
WFR-0001 from workflow_run_number_seq (created here); one run per schedule slot.
workflow_run_steps: every step of a run with its output, attempts and errors, linked task / approval.
approval_requests: a request can come from a workflow run (approval checkpoint); new action
team.announce (low risk, workflows only). LangGraph's own checkpoint tables are created by db-init
(PostgresSaver.setup), not by this migration. workflows.read / workflows.manage come from the seed.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-28 10:42:50.285109+00:00
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0013'
down_revision: str | None = '0012'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


OLD_ACTIONS = "('email.send', 'client.contact', 'social.publish', 'proposal.send', 'payment.make', 'website.modify', 'data.delete')"
NEW_ACTIONS = "('email.send', 'client.contact', 'social.publish', 'proposal.send', 'payment.make', 'website.modify', 'data.delete', 'team.announce')"


def upgrade() -> None:
    op.execute("CREATE SEQUENCE workflow_run_number_seq START 1")
    op.create_table('workflows',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('key', sa.String(length=50), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('name_ar', sa.String(length=120), nullable=True),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('description_ar', sa.Text(), nullable=True),
    sa.Column('steps', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('trigger', sa.String(length=10), server_default='manual', nullable=False),
    sa.Column('trigger_time', sa.String(length=5), nullable=True),
    sa.Column('trigger_weekday', sa.Integer(), nullable=True),
    sa.Column('enabled', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('enabled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('owner_user_id', sa.Uuid(), nullable=True),
    sa.Column('built_in', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("jsonb_typeof(steps) = 'array' AND jsonb_array_length(steps) > 0", name=op.f('ck_workflows_has_steps')),
    sa.CheckConstraint("trigger <> 'weekly' OR (trigger_weekday BETWEEN 0 AND 6)", name=op.f('ck_workflows_weekly_has_day')),
    sa.CheckConstraint("trigger = 'manual' OR trigger_time ~ '^([01][0-9]|2[0-3]):[0-5][0-9]$'", name=op.f('ck_workflows_scheduled_has_time')),
    sa.CheckConstraint("trigger IN ('manual', 'daily', 'weekly')", name=op.f('ck_workflows_trigger_valid')),
    sa.CheckConstraint('NOT enabled OR owner_user_id IS NOT NULL', name=op.f('ck_workflows_enabled_has_owner')),
    sa.ForeignKeyConstraint(['owner_user_id'], ['users.id'], name=op.f('fk_workflows_owner_user_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_workflows')),
    sa.UniqueConstraint('key', name=op.f('uq_workflows_key'))
    )
    op.create_table('workflow_runs',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('number', sa.Integer(), server_default=sa.text("nextval('workflow_run_number_seq')"), nullable=False),
    sa.Column('workflow_id', sa.Uuid(), nullable=True),
    sa.Column('workflow_key', sa.String(length=50), nullable=False),
    sa.Column('workflow_name', sa.String(length=120), nullable=False),
    sa.Column('steps', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('trigger', sa.String(length=10), nullable=False),
    sa.Column('scheduled_for', sa.DateTime(timezone=True), nullable=True),
    sa.Column('status', sa.String(length=20), server_default='queued', nullable=False),
    sa.Column('requested_by_user_id', sa.Uuid(), nullable=True),
    sa.Column('current_step', sa.String(length=50), nullable=True),
    sa.Column('next_attempt_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('claimed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('error_code', sa.String(length=50), nullable=True),
    sa.Column('error_message', sa.String(length=500), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status <> 'waiting_retry' OR next_attempt_at IS NOT NULL", name=op.f('ck_workflow_runs_retry_has_time')),
    sa.CheckConstraint("status IN ('queued', 'running', 'waiting_approval', 'waiting_retry', 'succeeded', 'failed', 'rejected', 'cancelled')", name=op.f('ck_workflow_runs_status_valid')),
    sa.CheckConstraint("status NOT IN ('failed', 'rejected') OR error_code IS NOT NULL", name=op.f('ck_workflow_runs_failure_has_code')),
    sa.CheckConstraint("status NOT IN ('succeeded', 'failed', 'rejected', 'cancelled') OR finished_at IS NOT NULL", name=op.f('ck_workflow_runs_finished_has_date')),
    sa.CheckConstraint("trigger <> 'schedule' OR scheduled_for IS NOT NULL", name=op.f('ck_workflow_runs_scheduled_has_slot')),
    sa.CheckConstraint("trigger IN ('manual', 'schedule')", name=op.f('ck_workflow_runs_trigger_valid')),
    sa.ForeignKeyConstraint(['requested_by_user_id'], ['users.id'], name=op.f('fk_workflow_runs_requested_by_user_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['workflow_id'], ['workflows.id'], name=op.f('fk_workflow_runs_workflow_id_workflows'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_workflow_runs')),
    sa.UniqueConstraint('number', name=op.f('uq_workflow_runs_number'))
    )
    op.create_index(op.f('ix_workflow_runs_requested_by_user_id'), 'workflow_runs', ['requested_by_user_id'], unique=False)
    op.create_index('ix_workflow_runs_status', 'workflow_runs', ['status', 'next_attempt_at'], unique=False)
    op.create_index('ix_workflow_runs_workflow_created', 'workflow_runs', ['workflow_id', 'created_at'], unique=False)
    op.create_index('uq_workflow_runs_slot', 'workflow_runs', ['workflow_id', 'scheduled_for'], unique=True, postgresql_where=sa.text('scheduled_for IS NOT NULL'))
    op.create_table('workflow_run_steps',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('run_id', sa.Uuid(), nullable=False),
    sa.Column('step_key', sa.String(length=50), nullable=False),
    sa.Column('step_type', sa.String(length=20), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=10), server_default='running', nullable=False),
    sa.Column('attempts', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('output', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('errors', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('error_code', sa.String(length=50), nullable=True),
    sa.Column('error_message', sa.String(length=500), nullable=True),
    sa.Column('agent_task_id', sa.Uuid(), nullable=True),
    sa.Column('approval_id', sa.Uuid(), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("status <> 'failed' OR error_code IS NOT NULL", name=op.f('ck_workflow_run_steps_failure_has_code')),
    sa.CheckConstraint("status IN ('running', 'waiting', 'succeeded', 'failed', 'skipped')", name=op.f('ck_workflow_run_steps_status_valid')),
    sa.CheckConstraint('attempts >= 0', name=op.f('ck_workflow_run_steps_attempts_non_negative')),
    sa.ForeignKeyConstraint(['agent_task_id'], ['agent_tasks.id'], name=op.f('fk_workflow_run_steps_agent_task_id_agent_tasks'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['approval_id'], ['approval_requests.id'], name=op.f('fk_workflow_run_steps_approval_id_approval_requests'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['run_id'], ['workflow_runs.id'], name=op.f('fk_workflow_run_steps_run_id_workflow_runs'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_workflow_run_steps')),
    sa.UniqueConstraint('run_id', 'step_key', name='uq_workflow_run_steps_run_step')
    )
    op.create_index(op.f('ix_workflow_run_steps_run_id'), 'workflow_run_steps', ['run_id'], unique=False)
    op.add_column('approval_requests', sa.Column('workflow_run_id', sa.Uuid(), nullable=True))
    op.create_index(op.f('ix_approval_requests_workflow_run_id'), 'approval_requests', ['workflow_run_id'], unique=False)
    op.create_foreign_key(op.f('fk_approval_requests_workflow_run_id_workflow_runs'), 'approval_requests', 'workflow_runs', ['workflow_run_id'], ['id'], ondelete='SET NULL')
    op.execute("CREATE TRIGGER trg_workflows_updated_at BEFORE UPDATE ON workflows FOR EACH ROW EXECUTE FUNCTION set_updated_at()")
    op.drop_constraint(op.f('ck_approval_requests_action_valid'), 'approval_requests', type_='check')
    op.create_check_constraint(op.f('ck_approval_requests_action_valid'), 'approval_requests', f"action IN {NEW_ACTIONS}")
    op.drop_constraint(op.f('ck_approval_requests_risk_valid'), 'approval_requests', type_='check')
    op.create_check_constraint(op.f('ck_approval_requests_risk_valid'), 'approval_requests', "risk IN ('low', 'medium', 'high')")
    op.create_check_constraint(op.f('ck_approval_requests_workflow_is_requester'), 'approval_requests',
                               "workflow_run_id IS NULL OR (requested_by_user_id IS NULL AND requested_by_agent_id IS NULL)")


def downgrade() -> None:
    # Workflow-only approval requests cannot exist without workflows.
    op.execute("DELETE FROM approval_requests WHERE action = 'team.announce' OR workflow_run_id IS NOT NULL")
    op.drop_constraint(op.f('ck_approval_requests_workflow_is_requester'), 'approval_requests', type_='check')
    op.drop_constraint(op.f('ck_approval_requests_risk_valid'), 'approval_requests', type_='check')
    op.create_check_constraint(op.f('ck_approval_requests_risk_valid'), 'approval_requests', "risk IN ('medium', 'high')")
    op.drop_constraint(op.f('ck_approval_requests_action_valid'), 'approval_requests', type_='check')
    op.create_check_constraint(op.f('ck_approval_requests_action_valid'), 'approval_requests', f"action IN {OLD_ACTIONS}")
    op.execute("DROP TRIGGER IF EXISTS trg_workflows_updated_at ON workflows")
    op.drop_constraint(op.f('fk_approval_requests_workflow_run_id_workflow_runs'), 'approval_requests', type_='foreignkey')
    op.drop_index(op.f('ix_approval_requests_workflow_run_id'), table_name='approval_requests')
    op.drop_column('approval_requests', 'workflow_run_id')
    op.drop_index(op.f('ix_workflow_run_steps_run_id'), table_name='workflow_run_steps')
    op.drop_table('workflow_run_steps')
    op.drop_index('uq_workflow_runs_slot', table_name='workflow_runs', postgresql_where=sa.text('scheduled_for IS NOT NULL'))
    op.drop_index('ix_workflow_runs_workflow_created', table_name='workflow_runs')
    op.drop_index('ix_workflow_runs_status', table_name='workflow_runs')
    op.drop_index(op.f('ix_workflow_runs_requested_by_user_id'), table_name='workflow_runs')
    op.drop_table('workflow_runs')
    op.drop_table('workflows')
    op.execute("DROP SEQUENCE IF EXISTS workflow_run_number_seq")
