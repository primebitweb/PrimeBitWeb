"""Phase 9.3: the Sales Researcher — research and qualify a lead from its record and public website.

- agent_tasks: new kind lead_research (uses lead_id from 0015).
- The Sales Researcher gets its tools (leads, one lead, the lead's public website) and permissions
  (read, drafts, public research — nothing external), only if nobody changed it yet.

Revision ID: 0016
Revises: 0015
"""
from collections.abc import Sequence

from alembic import op

revision: str = '0016'
down_revision: str | None = '0015'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_KINDS = "kind IN ('daily_brief', 'weekly_report', 'question', 'project_review', 'project_plan', 'pipeline_review', 'lead_strategy')"
NEW_KINDS = ("kind IN ('daily_brief', 'weekly_report', 'question', 'project_review', 'project_plan', 'pipeline_review', "
             "'lead_strategy', 'lead_research')")
SR_TOOLS = '["leads.pipeline", "lead.detail", "website.check"]'
SR_PERMISSIONS = '["company.read", "drafts.create", "research.public"]'
SR_MEMORY = '{"enabled": true, "recent_reports": 3}'


def upgrade() -> None:
    op.drop_constraint(op.f('ck_agent_tasks_kind_valid'), 'agent_tasks', type_='check')
    op.create_check_constraint(op.f('ck_agent_tasks_kind_valid'), 'agent_tasks', NEW_KINDS)
    op.execute(
        f"""UPDATE agents SET tools = '{SR_TOOLS}'::jsonb, permissions = '{SR_PERMISSIONS}'::jsonb, memory_config = '{SR_MEMORY}'::jsonb
            WHERE key = 'sales-researcher' AND status = 'draft' AND tools = '[]'::jsonb AND permissions = '[]'::jsonb"""
    )


def downgrade() -> None:
    op.execute("DELETE FROM agent_memory WHERE task_id IN (SELECT id FROM agent_tasks WHERE kind = 'lead_research')")
    op.execute("DELETE FROM agent_tasks WHERE kind = 'lead_research'")
    op.drop_constraint(op.f('ck_agent_tasks_kind_valid'), 'agent_tasks', type_='check')
    op.create_check_constraint(op.f('ck_agent_tasks_kind_valid'), 'agent_tasks', OLD_KINDS)
    # The Sales Researcher's setup is kept; on 0015 its website tool is simply unknown and not run.
