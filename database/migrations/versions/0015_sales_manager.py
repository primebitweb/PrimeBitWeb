"""Phase 9.2: the Sales Manager — pipeline reviews and lead strategies.

- agent_tasks: new kinds pipeline_review and lead_strategy; lead_id (the lead a task is about, SET NULL).
- The Sales Manager gets its read tools, permissions and memory, only if nobody changed it yet.
  No external permission: its proposals and messages stay drafts.

Revision ID: 0015
Revises: 0014
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0015'
down_revision: str | None = '0014'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_KINDS = "kind IN ('daily_brief', 'weekly_report', 'question', 'project_review', 'project_plan')"
NEW_KINDS = "kind IN ('daily_brief', 'weekly_report', 'question', 'project_review', 'project_plan', 'pipeline_review', 'lead_strategy')"
SM_TOOLS = '["leads.overview", "leads.pipeline", "lead.detail"]'
SM_PERMISSIONS = '["company.read", "drafts.create"]'
SM_MEMORY = '{"enabled": true, "recent_reports": 3}'


def upgrade() -> None:
    op.add_column('agent_tasks', sa.Column('lead_id', sa.Uuid(), nullable=True))
    op.create_index(op.f('ix_agent_tasks_lead_id'), 'agent_tasks', ['lead_id'], unique=False)
    op.create_foreign_key(op.f('fk_agent_tasks_lead_id_leads'), 'agent_tasks', 'leads', ['lead_id'], ['id'], ondelete='SET NULL')
    op.drop_constraint(op.f('ck_agent_tasks_kind_valid'), 'agent_tasks', type_='check')
    op.create_check_constraint(op.f('ck_agent_tasks_kind_valid'), 'agent_tasks', NEW_KINDS)
    op.execute(
        f"""UPDATE agents SET tools = '{SM_TOOLS}'::jsonb, permissions = '{SM_PERMISSIONS}'::jsonb, memory_config = '{SM_MEMORY}'::jsonb
            WHERE key = 'sales-manager' AND status = 'draft' AND tools = '[]'::jsonb AND permissions = '[]'::jsonb"""
    )


def downgrade() -> None:
    op.execute("DELETE FROM agent_memory WHERE task_id IN (SELECT id FROM agent_tasks WHERE kind IN ('pipeline_review', 'lead_strategy'))")
    op.execute("DELETE FROM agent_tasks WHERE kind IN ('pipeline_review', 'lead_strategy')")
    op.drop_constraint(op.f('ck_agent_tasks_kind_valid'), 'agent_tasks', type_='check')
    op.create_check_constraint(op.f('ck_agent_tasks_kind_valid'), 'agent_tasks', OLD_KINDS)
    op.drop_constraint(op.f('fk_agent_tasks_lead_id_leads'), 'agent_tasks', type_='foreignkey')
    op.drop_index(op.f('ix_agent_tasks_lead_id'), table_name='agent_tasks')
    op.drop_column('agent_tasks', 'lead_id')
    # The Sales Manager's setup is kept: it is valid data for 9.1 too (its tools are just not run).
