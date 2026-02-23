"""My Trial Access

Revision ID: ab500bdb2700
Revises: f2baacb99586
Create Date: 2026-02-19 23:53:27.766536

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ENUM
from common.utils.utils_alembic import create_table_safely


# revision identifiers, used by Alembic.
revision: str = 'ab500bdb2700'
down_revision: Union[str, None] = 'f2baacb99586'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Enum already exists in the DB from the initial schema migration
    access_level = ENUM('deny', 'none', 'view', 'member', 'admin',
                        name='accesslevel', schema='my_trials', create_type=False)

    # =============================================================================
    # Teams
    # =============================================================================

    create_table_safely('my_trial_teams',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trial_id', sa.BigInteger(), nullable=False),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('trial_id', 'name', name='uq_my_trial_team_name'),
        sa.ForeignKeyConstraint(['trial_id'], ['my_trials.my_trials.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

    # Team Members
    create_table_safely('my_trial_team_members',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('team_id', sa.BigInteger(), nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('org_id', sa.BigInteger(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('team_id', 'user_id', 'org_id', name='uq_my_trial_team_member'),
        sa.ForeignKeyConstraint(['team_id'], ['my_trials.my_trial_teams.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['org_id'], ['users.organizations.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

    # =============================================================================
    # Team Permissions (one table per hierarchy level)
    # =============================================================================

    # Trial level
    create_table_safely('my_trial_team_trial_access',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trial_id', sa.BigInteger(), nullable=False),
        sa.Column('team_id', sa.BigInteger(), nullable=False),
        sa.Column('access_level', access_level, nullable=False, server_default='view'),
        sa.Column('granted_by_user_id', sa.BigInteger(), nullable=True),
        sa.Column('granted_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('trial_id', 'team_id', name='uq_my_trial_team_trial_access'),
        sa.ForeignKeyConstraint(['trial_id'], ['my_trials.my_trials.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['team_id'], ['my_trials.my_trial_teams.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['granted_by_user_id'], ['users.users.id'], ondelete='SET NULL'),
    ],
        schema='my_trials'
    )

    # Module level
    create_table_safely('my_trial_team_module_access',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trial_id', sa.BigInteger(), nullable=False),
        sa.Column('module_id', sa.BigInteger(), nullable=False),
        sa.Column('team_id', sa.BigInteger(), nullable=False),
        sa.Column('access_level', access_level, nullable=False, server_default='view'),
        sa.Column('granted_by_user_id', sa.BigInteger(), nullable=True),
        sa.Column('granted_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('module_id', 'team_id', name='uq_my_trial_team_module_access'),
        sa.ForeignKeyConstraint(['trial_id'], ['my_trials.my_trials.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['module_id'], ['my_trials.my_trial_modules.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['team_id'], ['my_trials.my_trial_teams.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['granted_by_user_id'], ['users.users.id'], ondelete='SET NULL'),
    ],
        schema='my_trials'
    )

    # Deliverable level
    create_table_safely('my_trial_team_deliverable_access',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trial_id', sa.BigInteger(), nullable=False),
        sa.Column('module_id', sa.BigInteger(), nullable=False),
        sa.Column('deliverable_id', sa.BigInteger(), nullable=False),
        sa.Column('team_id', sa.BigInteger(), nullable=False),
        sa.Column('access_level', access_level, nullable=False, server_default='view'),
        sa.Column('granted_by_user_id', sa.BigInteger(), nullable=True),
        sa.Column('granted_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('deliverable_id', 'team_id', name='uq_my_trial_team_deliverable_access'),
        sa.ForeignKeyConstraint(['trial_id'], ['my_trials.my_trials.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['module_id'], ['my_trials.my_trial_modules.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['deliverable_id'], ['my_trials.my_trial_deliverables.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['team_id'], ['my_trials.my_trial_teams.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['granted_by_user_id'], ['users.users.id'], ondelete='SET NULL'),
    ],
        schema='my_trials'
    )

    # Section level
    create_table_safely('my_trial_team_section_access',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trial_id', sa.BigInteger(), nullable=False),
        sa.Column('module_id', sa.BigInteger(), nullable=False),
        sa.Column('deliverable_id', sa.BigInteger(), nullable=False),
        sa.Column('section_id', sa.BigInteger(), nullable=False),
        sa.Column('team_id', sa.BigInteger(), nullable=False),
        sa.Column('access_level', access_level, nullable=False, server_default='view'),
        sa.Column('granted_by_user_id', sa.BigInteger(), nullable=True),
        sa.Column('granted_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('section_id', 'team_id', name='uq_my_trial_team_section_access'),
        sa.ForeignKeyConstraint(['trial_id'], ['my_trials.my_trials.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['module_id'], ['my_trials.my_trial_modules.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['deliverable_id'], ['my_trials.my_trial_deliverables.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['section_id'], ['my_trials.my_trial_sections.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['team_id'], ['my_trials.my_trial_teams.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['granted_by_user_id'], ['users.users.id'], ondelete='SET NULL'),
    ],
        schema='my_trials'
    )


def downgrade() -> None:
    pass
