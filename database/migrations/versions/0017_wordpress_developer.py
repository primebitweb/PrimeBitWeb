"""Phase 9.4: the WordPress Developer — site audits and implementation plans (drafts only).

- agent_tasks: new kinds site_audit and implementation_plan (use project_id from 0014).
- The WordPress Developer gets its tools (projects, one project, the client's public website) and
  permissions (read, drafts, public research — no website.modify), only if nobody changed it yet.

Revision ID: 0017
Revises: 0016
"""
from collections.abc import Sequence

from alembic import op

revision: str = '0017'
down_revision: str | None = '0016'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_KINDS = ("kind IN ('daily_brief', 'weekly_report', 'question', 'project_review', 'project_plan', 'pipeline_review', "
             "'lead_strategy', 'lead_research')")
NEW_KINDS = ("kind IN ('daily_brief', 'weekly_report', 'question', 'project_review', 'project_plan', 'pipeline_review', "
             "'lead_strategy', 'lead_research', 'site_audit', 'implementation_plan')")
WD_TOOLS = '["projects.overview", "project.detail", "site.audit"]'
WD_PERMISSIONS = '["company.read", "drafts.create", "research.public"]'
WD_MEMORY = '{"enabled": true, "recent_reports": 3}'


def upgrade() -> None:
    op.drop_constraint(op.f('ck_agent_tasks_kind_valid'), 'agent_tasks', type_='check')
    op.create_check_constraint(op.f('ck_agent_tasks_kind_valid'), 'agent_tasks', NEW_KINDS)
    op.execute(
        f"""UPDATE agents SET tools = '{WD_TOOLS}'::jsonb, permissions = '{WD_PERMISSIONS}'::jsonb, memory_config = '{WD_MEMORY}'::jsonb
            WHERE key = 'wordpress-developer' AND status = 'draft' AND tools = '[]'::jsonb AND permissions = '[]'::jsonb"""
    )


def downgrade() -> None:
    op.execute("DELETE FROM agent_memory WHERE task_id IN (SELECT id FROM agent_tasks WHERE kind IN ('site_audit', 'implementation_plan'))")
    op.execute("DELETE FROM agent_tasks WHERE kind IN ('site_audit', 'implementation_plan')")
    op.drop_constraint(op.f('ck_agent_tasks_kind_valid'), 'agent_tasks', type_='check')
    op.create_check_constraint(op.f('ck_agent_tasks_kind_valid'), 'agent_tasks', OLD_KINDS)
