"""Phase 9.1: the Project Manager — project reviews and plans.

- agent_tasks: new kinds project_review and project_plan; project_id (the project a task is about, SET NULL).
- The Project Manager gets its read tools, permissions and memory, only if nobody changed it yet.

Revision ID: 0014
Revises: 0013
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0014'
down_revision: str | None = '0013'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_KINDS = "kind IN ('daily_brief', 'weekly_report', 'question')"
NEW_KINDS = "kind IN ('daily_brief', 'weekly_report', 'question', 'project_review', 'project_plan')"
PM_TOOLS = '["projects.overview", "tasks.overview", "project.detail", "team.workload"]'
PM_PERMISSIONS = '["company.read", "drafts.create"]'
PM_MEMORY = '{"enabled": true, "recent_reports": 3}'


def upgrade() -> None:
    op.add_column('agent_tasks', sa.Column('project_id', sa.Uuid(), nullable=True))
    op.create_index(op.f('ix_agent_tasks_project_id'), 'agent_tasks', ['project_id'], unique=False)
    op.create_foreign_key(op.f('fk_agent_tasks_project_id_projects'), 'agent_tasks', 'projects', ['project_id'], ['id'], ondelete='SET NULL')
    op.drop_constraint(op.f('ck_agent_tasks_kind_valid'), 'agent_tasks', type_='check')
    op.create_check_constraint(op.f('ck_agent_tasks_kind_valid'), 'agent_tasks', NEW_KINDS)
    op.execute(
        f"""UPDATE agents SET tools = '{PM_TOOLS}'::jsonb, permissions = '{PM_PERMISSIONS}'::jsonb, memory_config = '{PM_MEMORY}'::jsonb
            WHERE key = 'project-manager' AND status = 'draft' AND tools = '[]'::jsonb AND permissions = '[]'::jsonb"""
    )


def downgrade() -> None:
    # tasks of the new kinds cannot exist in the old schema
    op.execute("DELETE FROM agent_memory WHERE task_id IN (SELECT id FROM agent_tasks WHERE kind IN ('project_review', 'project_plan'))")
    op.execute("DELETE FROM agent_tasks WHERE kind IN ('project_review', 'project_plan')")
    op.drop_constraint(op.f('ck_agent_tasks_kind_valid'), 'agent_tasks', type_='check')
    op.create_check_constraint(op.f('ck_agent_tasks_kind_valid'), 'agent_tasks', OLD_KINDS)
    op.drop_constraint(op.f('fk_agent_tasks_project_id_projects'), 'agent_tasks', type_='foreignkey')
    op.drop_index(op.f('ix_agent_tasks_project_id'), table_name='agent_tasks')
    op.drop_column('agent_tasks', 'project_id')
    # The Project Manager's setup is kept: it is valid data for Phase 8 too (its tools are just not run).
