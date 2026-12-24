"""Phase 5 / Departments: manager and lead AI employee, unique names.

departments.manager_user_id -> users (SET NULL), departments.head_agent_id -> agents (SET NULL).
Unique indexes on lower(name_en) and name_ar.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-24 08:59:02.107695+00:00
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = '0003'
down_revision: str | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('departments', sa.Column('manager_user_id', sa.Uuid(), nullable=True))
    op.add_column('departments', sa.Column('head_agent_id', sa.Uuid(), nullable=True))
    op.create_index(op.f('ix_departments_head_agent_id'), 'departments', ['head_agent_id'], unique=False)
    op.create_index(op.f('ix_departments_manager_user_id'), 'departments', ['manager_user_id'], unique=False)
    op.create_index('uq_departments_name_ar', 'departments', ['name_ar'], unique=True)
    op.create_index('uq_departments_name_en_lower', 'departments', [sa.literal_column('lower(name_en)')], unique=True)
    op.create_foreign_key(op.f('fk_departments_head_agent_id_agents'), 'departments', 'agents', ['head_agent_id'], ['id'], ondelete='SET NULL')
    op.create_foreign_key(op.f('fk_departments_manager_user_id_users'), 'departments', 'users', ['manager_user_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    op.drop_constraint(op.f('fk_departments_manager_user_id_users'), 'departments', type_='foreignkey')
    op.drop_constraint(op.f('fk_departments_head_agent_id_agents'), 'departments', type_='foreignkey')
    op.drop_index('uq_departments_name_en_lower', table_name='departments')
    op.drop_index('uq_departments_name_ar', table_name='departments')
    op.drop_index(op.f('ix_departments_manager_user_id'), table_name='departments')
    op.drop_index(op.f('ix_departments_head_agent_id'), table_name='departments')
    op.drop_column('departments', 'head_agent_id')
    op.drop_column('departments', 'manager_user_id')
