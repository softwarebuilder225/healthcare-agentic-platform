"""Site Selection

Revision ID: 9ba8d6816373
Revises: 4114d6a9efa5
Create Date: 2026-03-05 20:25:03.301357

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import ENUM
from common.utils.utils_alembic import create_table_safely


# revision identifiers, used by Alembic.
revision: str = '9ba8d6816373'
down_revision: Union[str, None] = '4114d6a9efa5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:

    # Create ENUM references for use in tables (enums already exist from schema file)
    site_status          = ENUM('shortlisted', 'qualified', 'disqualified', 'in_progress', 'archived', name='sitestatus', schema='site_selection', create_type=False)
    priority_type        = ENUM('low', 'medium', 'high', 'urgent', name='prioritytype', schema='site_selection', create_type=False)
    feasibility_form_status          = ENUM('draft', 'active', 'completed', 'archived', name='feasibilityformstatus', schema='site_selection', create_type=False)
    feasibility_form_response_status = ENUM('sent', 'viewed', 'in_progress', 'submitted', 'under_review', 'accepted', 'rejected', 'completed', name='feasibilityformresponsestatus', schema='site_selection', create_type=False)

    # -------------------------------------------------------
    # Site Contact Directory
    # -------------------------------------------------------

    # my_site_team_members - pure site-scoped contact record, shared across all trials at that site
    create_table_safely('my_site_team_members',
    [
        sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column('site_id', sa.BigInteger(), nullable=False),

        # Personal Information
        sa.Column('first_name', sa.String(100), nullable=False),
        sa.Column('last_name', sa.String(100), nullable=False),
        sa.Column('middle_name', sa.String(100), nullable=True),
        sa.Column('title', sa.String(255), nullable=True),
        sa.Column('email', sa.String(255), nullable=True),
        sa.Column('phone', sa.String(50), nullable=True),
        sa.Column('mobile_phone', sa.String(50), nullable=True),

        # Role and Status
        sa.Column('department', sa.String(255), nullable=True),
        sa.Column('role', sa.String(100), nullable=False),
        sa.Column('job_title', sa.String(255), nullable=True),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=True),

        sa.Column('credentials', postgresql.ARRAY(sa.String()), server_default='{}', nullable=True),
        sa.Column('qualifications', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('social_profiles', postgresql.JSONB(), server_default='{}', nullable=True),

        # CV and Documents
        sa.Column('cv_url', sa.String(512), nullable=True),
        sa.Column('cv_filename', sa.String(255), nullable=True),
        sa.Column('cv_info', postgresql.ARRAY(sa.String()), server_default='{}', nullable=True),

        # Additional metadata
        sa.Column('tags', postgresql.ARRAY(sa.String()), server_default='{}', nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('external_references', postgresql.JSONB(), server_default='{}', nullable=True),

        # Base columns
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
    ],
        schema='site_selection'
    )

    # my_site_team_member_associations - controls visibility of a contact per trial/module
    create_table_safely('my_site_team_member_associations',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('my_site_team_member_id', sa.BigInteger(), nullable=False),
        sa.Column('trial_id', sa.BigInteger(), nullable=False),
        sa.Column('module_id', sa.BigInteger(), nullable=False),

        sa.Column('tags', postgresql.ARRAY(sa.String()), server_default='{}', nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),

        # Base columns
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['my_site_team_member_id'], ['site_selection.my_site_team_members.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['trial_id'], ['my_trials.my_trials.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['module_id'], ['my_trials.my_trial_modules.id'], ondelete='CASCADE'),
        sa.UniqueConstraint('my_site_team_member_id', 'trial_id', 'module_id', name='uq_site_team_member_association'),
    ],
        schema='site_selection'
    )

    # -------------------------------------------------------
    # Site Selection Sites
    # -------------------------------------------------------

    # my_site_selection_sites - sites shortlisted for a trial module
    create_table_safely('my_site_selection_sites',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trial_id', sa.BigInteger(), nullable=False),
        sa.Column('module_id', sa.BigInteger(), nullable=False),
        sa.Column('site_id', sa.BigInteger(), nullable=False),

        sa.Column('status', site_status, nullable=False, server_default='shortlisted'),
        sa.Column('tags', sa.ARRAY(sa.String()), server_default='{}'),
        sa.Column('notes', sa.Text()),

        # Base class columns
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['trial_id'], ['my_trials.my_trials.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['module_id'], ['my_trials.my_trial_modules.id'], ondelete='CASCADE'),
        sa.UniqueConstraint('trial_id', 'module_id', 'site_id', name='uq_site_selection_sites'),
    ],
        schema='site_selection'
    )

    # -------------------------------------------------------
    # Site Feasibility Activities
    # -------------------------------------------------------

    create_table_safely('site_selection_activities',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('site_selection_site_id', sa.BigInteger(), nullable=False),

        sa.Column('activity_type', sa.String(100), nullable=False),
        sa.Column('activity_detail', sa.Text(), nullable=True),
        sa.Column('activity_info', postgresql.JSONB(), server_default='{}'),

        sa.Column('priority', priority_type, server_default='medium'),
        sa.Column('tags', sa.ARRAY(sa.String()), server_default='{}'),
        sa.Column('notes', sa.Text()),

        # Base class columns
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['site_selection_site_id'], ['site_selection.my_site_selection_sites.id'], ondelete='CASCADE'),
    ],
        schema='site_selection'
    )

    create_table_safely('site_selection_activity_documents',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('activity_id', sa.BigInteger(), nullable=False),

        sa.Column('document_type', sa.String(255), nullable=True),
        sa.Column('file_name', sa.String(255), nullable=False),
        sa.Column('file_path', sa.String(512), nullable=False),
        sa.Column('file_size', sa.BigInteger()),
        sa.Column('mime_type', sa.String(100)),
        sa.Column('description', sa.Text()),

        # Base class columns
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['activity_id'], ['site_selection.site_selection_activities.id'], ondelete='CASCADE'),
    ],
        schema='site_selection'
    )

    # -------------------------------------------------------
    # Site Selection Documents
    # -------------------------------------------------------

    create_table_safely('site_selection_documents',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trial_id', sa.BigInteger(), nullable=False),
        sa.Column('module_id', sa.BigInteger(), nullable=False),

        sa.Column('title', sa.String(255), nullable=False),
        sa.Column('version_number', sa.Float(), nullable=False),
        sa.Column('document_type', sa.String(255), nullable=True),
        sa.Column('file_name', sa.String(255), nullable=False),
        sa.Column('file_path', sa.String(512), nullable=False),
        sa.Column('file_size', sa.BigInteger()),
        sa.Column('mime_type', sa.String(100)),
        sa.Column('description', sa.Text()),

        # Base class columns
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['trial_id'], ['my_trials.my_trials.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['module_id'], ['my_trials.my_trial_modules.id'], ondelete='CASCADE'),
    ],
        schema='site_selection'
    )

    # -------------------------------------------------------
    # Feasibility Forms
    # -------------------------------------------------------

    # Global question bank - reusable questions across all trials
    create_table_safely('feasibility_form_question_bank',
    [
        sa.Column('id', sa.String(100), nullable=False),

        sa.Column('question_text', sa.Text(), nullable=False),
        sa.Column('question_type', sa.String(50), nullable=False),
        sa.Column('helper_text', sa.Text(), nullable=True),

        sa.Column('options', postgresql.JSONB(), server_default='{}', nullable=False),
        sa.Column('validation_rules', postgresql.JSONB(), server_default='{}', nullable=False),
        sa.Column('default_value', postgresql.JSONB(), server_default='{}', nullable=False),

        sa.Column('category', sa.String(100), nullable=True),
        sa.Column('tags', postgresql.ARRAY(sa.String()), server_default='{}', nullable=False),

        sa.Column('is_active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
        sa.Column('usage_count', sa.Integer(), server_default=sa.text('0'), nullable=False),

        # Base columns
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
    ],
        schema='site_selection'
    )

    # feasibility_form_trial - form definition scoped to a trial module
    create_table_safely('feasibility_form_trial',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('form_uq_id', sa.String(16), nullable=False),
        sa.Column('trial_id', sa.BigInteger(), nullable=False),
        sa.Column('module_id', sa.BigInteger(), nullable=False),

        sa.Column('title', sa.String(255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('status', feasibility_form_status, nullable=False, server_default='draft'),

        sa.Column('form_structure', postgresql.JSONB(), server_default='{}', nullable=False),

        sa.Column('tags', postgresql.ARRAY(sa.String()), server_default='{}', nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('additional_info', postgresql.JSONB(), server_default='{}', nullable=False),

        # Base columns
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['trial_id'], ['my_trials.my_trials.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['module_id'], ['my_trials.my_trial_modules.id'], ondelete='CASCADE'),
        sa.UniqueConstraint('form_uq_id', name='uq_feasibility_form_id'),
    ],
        schema='site_selection'
    )

    # feasibility_forms_sent - tracks which orgs a form has been sent to
    create_table_safely('feasibility_forms_sent',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('form_uq_id', sa.String(16), nullable=False),
        sa.Column('trial_id', sa.BigInteger(), nullable=True),
        sa.Column('module_id', sa.BigInteger(), nullable=True),
        sa.Column('response_org_id', sa.BigInteger(), nullable=False),
        sa.Column('site_selection_site_id', sa.BigInteger(), nullable=False),

        sa.Column('status', feasibility_form_response_status, nullable=False, server_default='sent'),

        sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('responded_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('score', sa.Float(), nullable=True),
        sa.Column('tags', postgresql.ARRAY(sa.String()), server_default='{}', nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),

        # Base columns
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['form_uq_id'], ['site_selection.feasibility_form_trial.form_uq_id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['trial_id'], ['my_trials.my_trials.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['module_id'], ['my_trials.my_trial_modules.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['response_org_id'], ['users.organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['site_selection_site_id'], ['site_selection.my_site_selection_sites.id'], ondelete='CASCADE'),
        sa.UniqueConstraint('form_uq_id', 'response_org_id', 'site_selection_site_id', name='uq_feasibility_form_sent'),
    ],
        schema='site_selection'
    )

    # feasibility_form_responses - individual question responses from an org
    create_table_safely('feasibility_form_responses',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('form_uq_id', sa.String(16), nullable=False),
        sa.Column('question_id', sa.String(100), nullable=False),
        sa.Column('trial_id', sa.BigInteger(), nullable=True),
        sa.Column('module_id', sa.BigInteger(), nullable=True),
        sa.Column('response_org_id', sa.BigInteger(), nullable=False),

        sa.Column('response_data', postgresql.JSONB(), server_default='{}', nullable=False),

        sa.Column('responded_by', sa.BigInteger(), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),

        # Base columns
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['form_uq_id'], ['site_selection.feasibility_form_trial.form_uq_id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['question_id'], ['site_selection.feasibility_form_question_bank.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['trial_id'], ['my_trials.my_trials.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['module_id'], ['my_trials.my_trial_modules.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['response_org_id'], ['users.organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['responded_by'], ['users.users.id'], ondelete='SET NULL'),
        sa.UniqueConstraint('form_uq_id', 'response_org_id', 'question_id', name='uq_feasibility_form_response'),
    ],
        schema='site_selection'
    )


def downgrade() -> None:
    # Drop in reverse dependency order
    op.drop_table('feasibility_form_responses', schema='site_selection')
    op.drop_table('feasibility_forms_sent', schema='site_selection')
    op.drop_table('feasibility_form_trial', schema='site_selection')
    op.drop_table('feasibility_form_question_bank', schema='site_selection')
    op.drop_table('site_selection_documents', schema='site_selection')
    op.drop_table('site_selection_activity_documents', schema='site_selection')
    op.drop_table('site_selection_activities', schema='site_selection')
    op.drop_table('my_site_selection_sites', schema='site_selection')
    op.drop_table('my_site_team_member_associations', schema='site_selection')
    op.drop_table('my_site_team_members', schema='site_selection')

