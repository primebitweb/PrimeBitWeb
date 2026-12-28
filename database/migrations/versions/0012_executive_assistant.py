"""Phase 7: first AI employee — the Executive Assistant.

agent_tasks: each task given to an AI employee (daily brief, weekly report, question) with the
data its tools returned, the structured report, the checks run on it, approvals it asked for, and
the AI run; at most one running task per employee. Readable number AGT-0001 from
agent_task_number_seq (created here: Alembic does not create sequences).
agent_memory: notes written by people and summaries of the employee's own reports.
The Executive Assistant gets its recommended setup (read tools, company.read / audit.read /
drafts.create, memory on) only if it was never configured; it stays "draft" until the CEO
activates it. agents.run is added by the seed.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-28 09:59:30.483160+00:00
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0012'
down_revision: str | None = '0011'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


EA_TOOLS = '["tasks.overview", "projects.overview", "leads.overview", "approvals.overview", "clients.overview", "activity.recent"]'
EA_PERMISSIONS = '["company.read", "audit.read", "drafts.create"]'
EA_MEMORY = '{"enabled": true, "recent_reports": 3}'


def upgrade() -> None:
    op.execute("CREATE SEQUENCE agent_task_number_seq START 1")
    op.create_table('agent_tasks',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('number', sa.Integer(), server_default=sa.text("nextval('agent_task_number_seq')"), nullable=False),
    sa.Column('agent_id', sa.Uuid(), nullable=True),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('input_text', sa.Text(), nullable=True),
    sa.Column('status', sa.String(length=10), server_default='running', nullable=False),
    sa.Column('requested_by_user_id', sa.Uuid(), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('error_code', sa.String(length=50), nullable=True),
    sa.Column('error_message', sa.String(length=500), nullable=True),
    sa.Column('tools', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('report', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('checks', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('approval_ids', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('ai_run_id', sa.Uuid(), nullable=True),
    sa.Column('model_used', sa.String(length=150), nullable=True),
    sa.Column('total_tokens', sa.Integer(), nullable=True),
    sa.Column('latency_ms', sa.Integer(), nullable=True),
    sa.CheckConstraint("kind <> 'question' OR length(trim(coalesce(input_text, ''))) > 0", name=op.f('ck_agent_tasks_question_has_text')),
    sa.CheckConstraint("kind IN ('daily_brief', 'weekly_report', 'question')", name=op.f('ck_agent_tasks_kind_valid')),
    sa.CheckConstraint("status <> 'failed' OR error_code IS NOT NULL", name=op.f('ck_agent_tasks_failure_has_code')),
    sa.CheckConstraint("status <> 'succeeded' OR report IS NOT NULL", name=op.f('ck_agent_tasks_success_has_report')),
    sa.CheckConstraint("status = 'running' OR finished_at IS NOT NULL", name=op.f('ck_agent_tasks_finished_has_date')),
    sa.CheckConstraint("status IN ('running', 'succeeded', 'failed')", name=op.f('ck_agent_tasks_status_valid')),
    sa.ForeignKeyConstraint(['agent_id'], ['agents.id'], name=op.f('fk_agent_tasks_agent_id_agents'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['ai_run_id'], ['ai_runs.id'], name=op.f('fk_agent_tasks_ai_run_id_ai_runs'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['requested_by_user_id'], ['users.id'], name=op.f('fk_agent_tasks_requested_by_user_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_agent_tasks')),
    sa.UniqueConstraint('number', name=op.f('uq_agent_tasks_number'))
    )
    op.create_index('ix_agent_tasks_agent_started', 'agent_tasks', ['agent_id', 'started_at'], unique=False)
    op.create_index(op.f('ix_agent_tasks_requested_by_user_id'), 'agent_tasks', ['requested_by_user_id'], unique=False)
    op.create_index('uq_agent_tasks_one_running', 'agent_tasks', ['agent_id'], unique=True, postgresql_where=sa.text("status = 'running'"))
    op.create_table('agent_memory',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('agent_id', sa.Uuid(), nullable=False),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('content', sa.Text(), nullable=False),
    sa.Column('task_id', sa.Uuid(), nullable=True),
    sa.Column('created_by_user_id', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("kind <> 'report' OR task_id IS NOT NULL OR expires_at IS NOT NULL", name=op.f('ck_agent_memory_report_from_task')),
    sa.CheckConstraint("kind IN ('note', 'report')", name=op.f('ck_agent_memory_kind_valid')),
    sa.CheckConstraint('length(trim(content)) > 0 AND length(content) <= 2000', name=op.f('ck_agent_memory_content_length')),
    sa.ForeignKeyConstraint(['agent_id'], ['agents.id'], name=op.f('fk_agent_memory_agent_id_agents'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id'], name=op.f('fk_agent_memory_created_by_user_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['task_id'], ['agent_tasks.id'], name=op.f('fk_agent_memory_task_id_agent_tasks'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_agent_memory'))
    )
    op.create_index('ix_agent_memory_agent_kind_created', 'agent_memory', ['agent_id', 'kind', 'created_at'], unique=False)
    op.execute(
        f"""UPDATE agents SET tools = '{EA_TOOLS}'::jsonb, permissions = '{EA_PERMISSIONS}'::jsonb, memory_config = '{EA_MEMORY}'::jsonb
            WHERE key = 'executive-assistant' AND status = 'draft' AND tools = '[]'::jsonb AND permissions = '[]'::jsonb"""
    )


def downgrade() -> None:
    op.drop_index('ix_agent_memory_agent_kind_created', table_name='agent_memory')
    op.drop_table('agent_memory')
    op.drop_index('uq_agent_tasks_one_running', table_name='agent_tasks', postgresql_where=sa.text("status = 'running'"))
    op.drop_index(op.f('ix_agent_tasks_requested_by_user_id'), table_name='agent_tasks')
    op.drop_index('ix_agent_tasks_agent_started', table_name='agent_tasks')
    op.drop_table('agent_tasks')
    op.execute("DROP SEQUENCE IF EXISTS agent_task_number_seq")
    # The Executive Assistant's setup is kept on downgrade: it is valid data for Phase 6 too.
