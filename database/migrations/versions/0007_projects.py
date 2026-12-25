"""Phase 5.5: projects and project milestones.

projects: readable number (PRJ-0001 from project_number_seq), client (RESTRICT: a client with
projects cannot be deleted; NULL = internal project), type, status, priority, dates, budget,
manager, department. project_milestones: ordered checklist that gives the progress.
updated_at kept by set_updated_at(). projects.read / projects.manage are added by the seed.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-25 05:41:58.778939+00:00
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = '0007'
down_revision: str | None = '0006'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SEQUENCE project_number_seq")
    op.create_table('projects',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('number', sa.Integer(), server_default=sa.text("nextval('project_number_seq')"), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('client_id', sa.Uuid(), nullable=True),
    sa.Column('type', sa.String(length=30), server_default='website', nullable=False),
    sa.Column('status', sa.String(length=20), server_default='planning', nullable=False),
    sa.Column('priority', sa.String(length=10), server_default='normal', nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('start_date', sa.Date(), nullable=True),
    sa.Column('due_date', sa.Date(), nullable=True),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('budget', sa.Numeric(precision=12, scale=2), nullable=True),
    sa.Column('currency', sa.String(length=3), server_default='EGP', nullable=False),
    sa.Column('manager_user_id', sa.Uuid(), nullable=True),
    sa.Column('department_id', sa.Uuid(), nullable=True),
    sa.Column('created_by_user_id', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(status = 'completed') = (completed_at IS NOT NULL)", name=op.f('ck_projects_completed_has_date')),
    sa.CheckConstraint("currency IN ('EGP', 'USD', 'EUR', 'SAR', 'AED', 'KWD', 'QAR', 'GBP')", name=op.f('ck_projects_currency_valid')),
    sa.CheckConstraint("priority IN ('low', 'normal', 'high', 'urgent')", name=op.f('ck_projects_priority_valid')),
    sa.CheckConstraint("status IN ('planning', 'in_progress', 'on_hold', 'review', 'completed', 'cancelled')", name=op.f('ck_projects_status_valid')),
    sa.CheckConstraint("type IN ('website', 'online_store', 'redesign', 'landing_page', 'maintenance', 'custom_development', 'seo', 'other')", name=op.f('ck_projects_type_valid')),
    sa.CheckConstraint('budget IS NULL OR budget >= 0', name=op.f('ck_projects_budget_not_negative')),
    sa.CheckConstraint('due_date IS NULL OR start_date IS NULL OR due_date >= start_date', name=op.f('ck_projects_due_after_start')),
    sa.CheckConstraint('length(trim(name)) > 0', name=op.f('ck_projects_name_not_blank')),
    sa.ForeignKeyConstraint(['client_id'], ['clients.id'], name=op.f('fk_projects_client_id_clients'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id'], name=op.f('fk_projects_created_by_user_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['department_id'], ['departments.id'], name=op.f('fk_projects_department_id_departments'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['manager_user_id'], ['users.id'], name=op.f('fk_projects_manager_user_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_projects')),
    sa.UniqueConstraint('number', name=op.f('uq_projects_number'))
    )
    op.create_index(op.f('ix_projects_client_id'), 'projects', ['client_id'], unique=False)
    op.create_index(op.f('ix_projects_department_id'), 'projects', ['department_id'], unique=False)
    op.create_index(op.f('ix_projects_due_date'), 'projects', ['due_date'], unique=False)
    op.create_index(op.f('ix_projects_manager_user_id'), 'projects', ['manager_user_id'], unique=False)
    op.create_index(op.f('ix_projects_status'), 'projects', ['status'], unique=False)
    op.create_table('project_milestones',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('due_date', sa.Date(), nullable=True),
    sa.Column('done', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('done_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('position', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('done = (done_at IS NOT NULL)', name=op.f('ck_project_milestones_done_has_date')),
    sa.CheckConstraint('length(trim(title)) > 0', name=op.f('ck_project_milestones_title_not_blank')),
    sa.CheckConstraint('position >= 0', name=op.f('ck_project_milestones_position_not_negative')),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name=op.f('fk_project_milestones_project_id_projects'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_project_milestones'))
    )
    op.create_index(op.f('ix_project_milestones_project_id'), 'project_milestones', ['project_id'], unique=False)
    for table in ("projects", "project_milestones"):
        op.execute(f"CREATE TRIGGER trg_{table}_updated_at BEFORE UPDATE ON {table} FOR EACH ROW EXECUTE FUNCTION set_updated_at()")


def downgrade() -> None:
    for table in ("project_milestones", "projects"):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_updated_at ON {table}")
    op.drop_index(op.f('ix_project_milestones_project_id'), table_name='project_milestones')
    op.drop_table('project_milestones')
    op.drop_index(op.f('ix_projects_status'), table_name='projects')
    op.drop_index(op.f('ix_projects_manager_user_id'), table_name='projects')
    op.drop_index(op.f('ix_projects_due_date'), table_name='projects')
    op.drop_index(op.f('ix_projects_department_id'), table_name='projects')
    op.drop_index(op.f('ix_projects_client_id'), table_name='projects')
    op.drop_table('projects')
    op.execute("DROP SEQUENCE IF EXISTS project_number_seq")
