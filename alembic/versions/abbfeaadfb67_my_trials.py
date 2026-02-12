"""My Trials

Revision ID: abbfeaadfb67
Revises: 92ade6a3a1aa
Create Date: 2026-02-09 17:43:44.868739

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import ENUM
from common.utils.utils_alembic import create_table_safely
from pgvector.sqlalchemy import Vector


# revision identifiers, used by Alembic.
revision: str = 'abbfeaadfb67'
down_revision: Union[str, None] = '92ade6a3a1aa'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create ENUM references for use in tables (enums already exist from schema file)
    trial_status = ENUM('initialized', 'active', 'on_hold', 'completed', 'archived', 
                        name='trialstatus', schema='my_trials', create_type=False)
    module_type = ENUM('regulatory_documents', 'site_selection', 'pre_screening',
                       name='moduletype', schema='my_trials', create_type=False)
    access_level = ENUM('deny', 'none', 'view', 'member', 'admin',
                        name='accesslevel', schema='my_trials', create_type=False)
    section_type = ENUM('objectives_endpoints', 'study_design', 'eligibility_criteria', 'study_intervention', 
                        'schedule_activities', 'statistical_considerations',
                        'csr_synopsis', 'csr_introduction', 'csr_study_objectives', 'csr_investigational_plan', 
                        'csr_study_patients', 'csr_efficacy_evaluation', 'csr_safety_evaluation', 'csr_discussion_conclusions',
                        'knowledge_base', 'general', 'benchmarking', 'delta', 'regulatory', 'medical_writing', 
                        name='sectiontype', schema='my_trials', create_type=False)
    section_status = ENUM('not_started', 'in_progress', 'draft', 'ai_generated', 'in_review', 
                          'revision_requested', 'approved', 'locked', 
                          name='sectionstatus', schema='my_trials', create_type=False)
    deliverable_type = ENUM('reg_strategy_memo', 'tpp_profile', 'label_gap_assess', 'protocol_synopsis', 'full_protocol', 
                           'elig_criteria_pkg', 'investigator_brochure', 'informed_consent_form', 'stat_analysis_plan', 
                           'preind_slide_deck', 'meeting_request_letter', 'briefing_package', 'minutes_recon', 
                           'eop_meeting_package', 'odd_designation', 'fasttrack_designation', 'bt_rmat_prime_pkg',
                           'ipsp_plan', 'pip_plan', 'ind_readiness_map', 'cta_impd_package', 'ind_amendments', 
                           'ind_annual_report', 'clinical_study_report', 'clinical_overview_25', 'clinical_summaries_27', 
                           'nonclinical_overview_24', 'nonclinical_summaries_26', 'quality_overall_summary', 
                           'labeling_pack', 'adcom_briefing_book',
                           name='deliverabletype', schema='my_trials', create_type=False)
    workflow_type = ENUM('section_approval', 'protocol_approval', 
                         name='workflowtype', schema='my_trials', create_type=False)
    workflow_stage_type = ENUM('author', 'review', 'approve', 
                               name='workflowstagetype', schema='my_trials', create_type=False)
    content_version_status = ENUM('draft', 'submitted', 'approved', 'rejected', 'archived', 
                                  name='contentversionstatus', schema='my_trials', create_type=False)
    workflow_status = ENUM('not_started', 'in_progress', 'completed', 'pending', 
                           name='workflowstatus', schema='my_trials', create_type=False)
    workflow_action = ENUM('submit_for_review', 'submit_for_approval', 'request_changes', 'reject', 'approve', 
                           name='workflowaction', schema='my_trials', create_type=False)
    comment_type = ENUM('comment', 'feedback', 
                        name='commenttype', schema='my_trials', create_type=False)

    # =============================================================================
    # Level 1: Trial (Master)
    # =============================================================================
    
    create_table_safely('my_trials',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trial_uq_id', sa.String(16), nullable=False),
        sa.Column('trial_display_id', sa.String(255), nullable=True),
        sa.Column('trial_version', sa.String(100), nullable=True),
        sa.Column('trial_identifiers', postgresql.ARRAY(sa.String()), nullable=True),
        sa.Column('trial_title', sa.String(512), nullable=True),
        sa.Column('official_title', sa.String(512), nullable=True),
        sa.Column('conditions', postgresql.ARRAY(sa.String()), nullable=True),
        sa.Column('interventions', postgresql.ARRAY(sa.String()), nullable=True),
        sa.Column('phase', sa.String(50), nullable=True),
        sa.Column('study_type', sa.String(100), nullable=True),
        sa.Column('primary_sponsors', postgresql.ARRAY(sa.String()), nullable=True),
        sa.Column('all_sponsors', postgresql.ARRAY(sa.String()), nullable=True),
        sa.Column('study_duration', sa.String(100), nullable=True),
        sa.Column('target_enrollment', sa.Integer(), nullable=True),
        sa.Column('brief_summary', sa.Text(), nullable=True),
        sa.Column('detailed_description', sa.Text(), nullable=True),
        sa.Column('status', trial_status, nullable=False, server_default='initialized'),
        sa.Column('tags', postgresql.ARRAY(sa.String()), server_default='{}', nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('trial_uq_id', name='uq_my_trials_trial_uq_id'),
    ],
        schema='my_trials'
    )

    # Trial Permissions
    create_table_safely('my_trial_access',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trial_id', sa.BigInteger(), nullable=False),
        sa.Column('org_id', sa.BigInteger(), nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('access_level', access_level, nullable=False, server_default='view'),
        sa.Column('role', sa.String(100), nullable=True),
        sa.Column('is_owner', sa.Boolean(), nullable=True, server_default='false'),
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
        sa.UniqueConstraint('trial_id', 'org_id', 'user_id', name='uq_my_trial_access'),
        sa.ForeignKeyConstraint(['trial_id'], ['my_trials.my_trials.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['org_id'], ['users.organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['granted_by_user_id'], ['users.users.id'], ondelete='SET NULL'),
    ],
        schema='my_trials'
    )

    # =============================================================================
    # Level 2: Module
    # =============================================================================
    
    create_table_safely('my_trial_modules',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trial_id', sa.BigInteger(), nullable=False),
        sa.Column('module_type', module_type, nullable=False),
        sa.Column('module_name', sa.String(255), nullable=False),
        sa.Column('module_description', sa.Text(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('status', trial_status, nullable=False, server_default='initialized'),
        sa.Column('module_config', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('tags', postgresql.ARRAY(sa.String()), server_default='{}', nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('trial_id', 'module_type', name='uq_my_trial_modules_trial_type'),
        sa.ForeignKeyConstraint(['trial_id'], ['my_trials.my_trials.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

    # Module Permissions
    create_table_safely('my_trial_module_access',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trial_id', sa.BigInteger(), nullable=False),
        sa.Column('module_id', sa.BigInteger(), nullable=False),
        sa.Column('org_id', sa.BigInteger(), nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('access_level', access_level, nullable=False, server_default='view'),
        sa.Column('role', sa.String(100), nullable=True),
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
        sa.UniqueConstraint('module_id', 'org_id', 'user_id', name='uq_my_trial_module_access'),
        sa.ForeignKeyConstraint(['trial_id'], ['my_trials.my_trials.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['module_id'], ['my_trials.my_trial_modules.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['org_id'], ['users.organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['granted_by_user_id'], ['users.users.id'], ondelete='SET NULL'),
    ],
        schema='my_trials'
    )

    # =============================================================================
    # Reference Tables
    # =============================================================================
    
    # Reference Modules
    create_table_safely('ref_modules',
    [
        sa.Column('module_uq_id', sa.String(100), nullable=False),
        sa.Column('sequence_order', sa.Integer(), nullable=True),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('module_uq_id'),
    ],
        schema='my_trials'
    )
    
    # Reference Deliverables
    create_table_safely('ref_deliverables',
    [
        sa.Column('deliverable_uq_id', deliverable_type, nullable=False),
        sa.Column('module_uq_id', sa.String(100), nullable=False),
        sa.Column('sequence_order', sa.Integer(), nullable=True),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('stage', sa.String(100), nullable=True),
        sa.Column('category', sa.String(100), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('tags', postgresql.ARRAY(sa.String()), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('deliverable_uq_id'),
        sa.ForeignKeyConstraint(['module_uq_id'], ['my_trials.ref_modules.module_uq_id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )
    
    # Reference Sections
    create_table_safely('ref_sections',
    [
        sa.Column('section_uq_id', sa.String(100), nullable=False),
        sa.Column('module_uq_id', sa.String(100), nullable=False),
        sa.Column('deliverable_uq_id', deliverable_type, nullable=False),
        sa.Column('section_type', section_type, nullable=False),
        sa.Column('sequence_order', sa.Integer(), nullable=True),
        sa.Column('section_number', sa.String(20), nullable=True),
        sa.Column('title', sa.String(255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('is_virtual', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('auto_initialize', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('section_uq_id'),
        sa.UniqueConstraint('deliverable_uq_id', 'section_type', name='uq_ref_sections_deliverable_section'),
        sa.ForeignKeyConstraint(['module_uq_id'], ['my_trials.ref_modules.module_uq_id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['deliverable_uq_id'], ['my_trials.ref_deliverables.deliverable_uq_id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

    # =============================================================================
    # Workflow Tables (needed before deliverables)
    # =============================================================================
    
    create_table_safely('workflow_definitions',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('name', sa.String(100), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('workflow_type', workflow_type, nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('is_default', sa.Boolean(), nullable=True, server_default='false'),
        sa.Column('stages_config', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
    ],
        schema='my_trials'
    )

    create_table_safely('workflow_stages',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('workflow_definition_id', sa.BigInteger(), nullable=False),
        sa.Column('stage_name', sa.String(100), nullable=False),
        sa.Column('stage_type', workflow_stage_type, nullable=False),
        sa.Column('stage_order', sa.Integer(), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('is_required', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('can_skip', sa.Boolean(), nullable=True, server_default='false'),
        sa.Column('min_approvers', sa.Integer(), nullable=True, server_default='1'),
        sa.Column('max_approvers', sa.Integer(), nullable=True, server_default='1'),
        sa.Column('workflow_actions', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['workflow_definition_id'], ['my_trials.workflow_definitions.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

    # =============================================================================
    # Level 3: Deliverable
    # =============================================================================
    
    create_table_safely('my_trial_deliverables',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trial_id', sa.BigInteger(), nullable=False),
        sa.Column('module_id', sa.BigInteger(), nullable=False),
        sa.Column('workflow_definition_id', sa.BigInteger(), nullable=True),
        sa.Column('deliverable_type', deliverable_type, nullable=False),
        sa.Column('deliverable_name', sa.String(255), nullable=False),
        sa.Column('deliverable_description', sa.Text(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('status', trial_status, nullable=False, server_default='initialized'),
        sa.Column('stage', sa.String(100), nullable=True),
        sa.Column('category', sa.String(100), nullable=True),
        sa.Column('display_order', sa.Integer(), nullable=True),
        sa.Column('deliverable_config', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('tags', postgresql.ARRAY(sa.String()), server_default='{}', nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['trial_id'], ['my_trials.my_trials.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['module_id'], ['my_trials.my_trial_modules.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['workflow_definition_id'], ['my_trials.workflow_definitions.id']),
    ],
        schema='my_trials'
    )

    # Deliverable Permissions
    create_table_safely('my_trial_deliverable_access',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trial_id', sa.BigInteger(), nullable=False),
        sa.Column('module_id', sa.BigInteger(), nullable=False),
        sa.Column('deliverable_id', sa.BigInteger(), nullable=False),
        sa.Column('org_id', sa.BigInteger(), nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('access_level', access_level, nullable=False, server_default='view'),
        sa.Column('role', sa.String(100), nullable=True),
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
        sa.UniqueConstraint('deliverable_id', 'org_id', 'user_id', name='uq_my_trial_deliverable_access'),
        sa.ForeignKeyConstraint(['trial_id'], ['my_trials.my_trials.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['module_id'], ['my_trials.my_trial_modules.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['deliverable_id'], ['my_trials.my_trial_deliverables.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['org_id'], ['users.organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['granted_by_user_id'], ['users.users.id'], ondelete='SET NULL'),
    ],
        schema='my_trials'
    )

    # Deliverable Context
    create_table_safely('my_trial_deliverable_context',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('deliverable_id', sa.BigInteger(), nullable=False),
        sa.Column('info_type', sa.String(50), nullable=False),
        sa.Column('info_content', sa.Text(), nullable=True),
        sa.Column('info_metadata', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('tags', postgresql.ARRAY(sa.String()), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['deliverable_id'], ['my_trials.my_trial_deliverables.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

    # =============================================================================
    # Level 4: Section
    # =============================================================================
    
    create_table_safely('my_trial_sections',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trial_id', sa.BigInteger(), nullable=False),
        sa.Column('module_id', sa.BigInteger(), nullable=False),
        sa.Column('deliverable_id', sa.BigInteger(), nullable=False),
        sa.Column('section_type', section_type, nullable=False),
        sa.Column('section_name', sa.String(255), nullable=False),
        sa.Column('section_description', sa.Text(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('status', trial_status, nullable=False, server_default='initialized'),
        sa.Column('display_order', sa.Integer(), nullable=True),
        sa.Column('section_config', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('tags', postgresql.ARRAY(sa.String()), server_default='{}', nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['trial_id'], ['my_trials.my_trials.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['module_id'], ['my_trials.my_trial_modules.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['deliverable_id'], ['my_trials.my_trial_deliverables.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

    # Section Permissions
    create_table_safely('my_trial_section_access',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trial_id', sa.BigInteger(), nullable=False),
        sa.Column('module_id', sa.BigInteger(), nullable=False),
        sa.Column('deliverable_id', sa.BigInteger(), nullable=False),
        sa.Column('section_id', sa.BigInteger(), nullable=False),
        sa.Column('org_id', sa.BigInteger(), nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('access_level', access_level, nullable=False, server_default='view'),
        sa.Column('role', sa.String(100), nullable=True),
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
        sa.UniqueConstraint('section_id', 'org_id', 'user_id', name='uq_my_trial_section_access'),
        sa.ForeignKeyConstraint(['trial_id'], ['my_trials.my_trials.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['module_id'], ['my_trials.my_trial_modules.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['deliverable_id'], ['my_trials.my_trial_deliverables.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['section_id'], ['my_trials.my_trial_sections.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['org_id'], ['users.organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['granted_by_user_id'], ['users.users.id'], ondelete='SET NULL'),
    ],
        schema='my_trials'
    )

    # Section Context
    create_table_safely('my_trial_section_context',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('section_id', sa.BigInteger(), nullable=False),
        sa.Column('info_type', sa.String(50), nullable=False),
        sa.Column('info_content', sa.Text(), nullable=True),
        sa.Column('info_metadata', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['section_id'], ['my_trials.my_trial_sections.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

    # =============================================================================
    # Level 5: Stage
    # =============================================================================
    
    create_table_safely('my_trial_stages',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trial_id', sa.BigInteger(), nullable=False),
        sa.Column('module_id', sa.BigInteger(), nullable=False),
        sa.Column('deliverable_id', sa.BigInteger(), nullable=False),
        sa.Column('section_id', sa.BigInteger(), nullable=False),
        sa.Column('stage_type', sa.String(100), nullable=False),
        sa.Column('stage_name', sa.String(255), nullable=False),
        sa.Column('stage_description', sa.Text(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('status', sa.String(50), nullable=True),
        sa.Column('display_order', sa.Integer(), nullable=True),
        sa.Column('stage_config', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('tags', postgresql.ARRAY(sa.String()), server_default='{}', nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['trial_id'], ['my_trials.my_trials.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['module_id'], ['my_trials.my_trial_modules.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['deliverable_id'], ['my_trials.my_trial_deliverables.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['section_id'], ['my_trials.my_trial_sections.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

    # Stage Permissions
    create_table_safely('my_trial_stage_access',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trial_id', sa.BigInteger(), nullable=False),
        sa.Column('module_id', sa.BigInteger(), nullable=False),
        sa.Column('deliverable_id', sa.BigInteger(), nullable=False),
        sa.Column('section_id', sa.BigInteger(), nullable=False),
        sa.Column('stage_id', sa.BigInteger(), nullable=False),
        sa.Column('org_id', sa.BigInteger(), nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('access_level', access_level, nullable=False, server_default='view'),
        sa.Column('role', sa.String(100), nullable=True),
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
        sa.UniqueConstraint('stage_id', 'org_id', 'user_id', name='uq_my_trial_stage_access'),
        sa.ForeignKeyConstraint(['trial_id'], ['my_trials.my_trials.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['module_id'], ['my_trials.my_trial_modules.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['deliverable_id'], ['my_trials.my_trial_deliverables.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['section_id'], ['my_trials.my_trial_sections.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['stage_id'], ['my_trials.my_trial_stages.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['org_id'], ['users.organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['granted_by_user_id'], ['users.users.id'], ondelete='SET NULL'),
    ],
        schema='my_trials'
    )

    # =============================================================================
    # Trial Data Hub (Documents)
    # =============================================================================
    
    create_table_safely('my_trial_data_hub',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('trial_id', sa.BigInteger(), nullable=False),
        sa.Column('source_id_hash', sa.String(255), nullable=False),
        sa.Column('s3_url', sa.Text(), nullable=False),
        sa.Column('source_content_hash', sa.String(64), nullable=False),
        sa.Column('content', sa.Text(), nullable=True),
        sa.Column('summary', sa.Text(), nullable=True),
        sa.Column('title', sa.String(512), nullable=True),
        sa.Column('file_name', sa.String(512), nullable=True),
        sa.Column('file_type', sa.String(50), nullable=True),
        sa.Column('file_size_bytes', sa.BigInteger(), nullable=True),
        sa.Column('category', sa.String(255), nullable=True),
        sa.Column('source', sa.String(255), nullable=True),
        sa.Column('tags', postgresql.ARRAY(sa.String()), server_default='{}', nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('additional_metadata', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('trial_id', 'source_content_hash', name='uq_my_trial_data_hub_content_hash'),
        sa.ForeignKeyConstraint(['trial_id'], ['my_trials.my_trials.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

    create_table_safely('my_trial_data_hub_embeddings',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('data_hub_id', sa.BigInteger(), nullable=False),
        sa.Column('embedding_type', sa.String(50), nullable=False, server_default='summary'),
        sa.Column('chunk_index', sa.Integer(), nullable=True),
        sa.Column('text_content', sa.Text(), nullable=False),
        sa.Column('content_token_length', sa.Integer(), nullable=True),
        sa.Column('embedding', Vector(1536), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['data_hub_id'], ['my_trials.my_trial_data_hub.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

    create_table_safely('my_trial_data_hub_deliverables',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('data_hub_id', sa.BigInteger(), nullable=False),
        sa.Column('deliverable_id', sa.BigInteger(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('data_hub_id', 'deliverable_id', name='uq_data_hub_deliverable'),
        sa.ForeignKeyConstraint(['data_hub_id'], ['my_trials.my_trial_data_hub.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['deliverable_id'], ['my_trials.my_trial_deliverables.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

    # =============================================================================
    # Workflow and Approval Tables
    # =============================================================================
    
    create_table_safely('workflow_stage_instances',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('deliverable_id', sa.BigInteger(), nullable=False),
        sa.Column('section_id', sa.BigInteger(), nullable=True),
        sa.Column('workflow_stage_id', sa.BigInteger(), nullable=False),
        sa.Column('member_ids', postgresql.ARRAY(sa.BigInteger()), nullable=False),
        sa.Column('status', workflow_status, nullable=False, server_default='not_started'),
        sa.Column('is_current', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('is_editable', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('additional_metadata', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['deliverable_id'], ['my_trials.my_trial_deliverables.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['section_id'], ['my_trials.my_trial_sections.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['workflow_stage_id'], ['my_trials.workflow_stages.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

    create_table_safely('section_content_versions',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('section_id', sa.BigInteger(), nullable=True),
        sa.Column('version_number', sa.Float(), nullable=False),
        sa.Column('version_name', sa.String(100), nullable=True),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('is_current', sa.Boolean(), nullable=True, server_default='false'),
        sa.Column('status', content_version_status, nullable=False),
        sa.Column('is_locked', sa.Boolean(), nullable=True, server_default='false'),
        sa.Column('locked_by', sa.BigInteger(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['section_id'], ['my_trials.my_trial_sections.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['locked_by'], ['users.users.id'], ondelete='SET NULL'),
    ],
        schema='my_trials'
    )

    create_table_safely('section_content_comments',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('parent_comment_id', sa.BigInteger(), nullable=True),
        sa.Column('root_comment_id', sa.BigInteger(), nullable=True),
        sa.Column('depth_level', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('comment_type', comment_type, nullable=False),
        sa.Column('commenter_id', sa.BigInteger(), nullable=False),
        sa.Column('comment_text', sa.Text(), nullable=False),
        sa.Column('thread_position', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('reply_count', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('is_resolved', sa.Boolean(), nullable=True, server_default='false'),
        sa.Column('resolution_note', sa.Text(), nullable=True),
        sa.Column('resolved_by', sa.BigInteger(), nullable=True),
        sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('is_edited', sa.Boolean(), nullable=True, server_default='false'),
        sa.Column('edited_by', sa.BigInteger(), nullable=True),
        sa.Column('edited_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('is_deleted', sa.Boolean(), nullable=True, server_default='false'),
        sa.Column('deleted_by', sa.BigInteger(), nullable=True),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('additional_metadata', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['parent_comment_id'], ['my_trials.section_content_comments.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['root_comment_id'], ['my_trials.section_content_comments.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['commenter_id'], ['users.users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['resolved_by'], ['users.users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['edited_by'], ['users.users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['deleted_by'], ['users.users.id'], ondelete='SET NULL'),
    ],
        schema='my_trials'
    )

    create_table_safely('section_comment_anchors',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('comment_id', sa.BigInteger(), nullable=False),
        sa.Column('content_version_id', sa.BigInteger(), nullable=False),
        sa.Column('absolute_start', sa.Integer(), nullable=True),
        sa.Column('absolute_end', sa.Integer(), nullable=True),
        sa.Column('highlighted_text', sa.Text(), nullable=True),
        sa.Column('content_reference', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('status', sa.String(20), nullable=True, server_default='active'),
        sa.Column('confidence_score', sa.Float(), nullable=True, server_default='1.0'),
        sa.Column('last_verified_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('position_history', postgresql.JSONB(), server_default='[]', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['comment_id'], ['my_trials.section_content_comments.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['content_version_id'], ['my_trials.section_content_versions.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

    create_table_safely('section_event_log',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('section_id', sa.BigInteger(), nullable=True),
        sa.Column('content_version_id', sa.BigInteger(), nullable=True),
        sa.Column('action', sa.String(200), nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=True),
        sa.Column('from_stage_id', sa.BigInteger(), nullable=True),
        sa.Column('to_stage_id', sa.BigInteger(), nullable=True),
        sa.Column('from_status', workflow_status, nullable=True),
        sa.Column('to_status', workflow_status, nullable=True),
        sa.Column('comments', sa.Text(), nullable=True),
        sa.Column('action_metadata', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['section_id'], ['my_trials.my_trial_sections.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['content_version_id'], ['my_trials.section_content_versions.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['from_stage_id'], ['my_trials.workflow_stages.id']),
        sa.ForeignKeyConstraint(['to_stage_id'], ['my_trials.workflow_stages.id']),
    ],
        schema='my_trials'
    )


def downgrade() -> None:
    # Drop tables in reverse dependency order
    op.drop_table('section_event_log', schema='my_trials')
    op.drop_table('section_comment_anchors', schema='my_trials')
    op.drop_table('section_content_comments', schema='my_trials')
    op.drop_table('section_content_versions', schema='my_trials')
    op.drop_table('workflow_stage_instances', schema='my_trials')
    op.drop_table('my_trial_data_hub_deliverables', schema='my_trials')
    op.drop_table('my_trial_data_hub_embeddings', schema='my_trials')
    op.drop_table('my_trial_data_hub', schema='my_trials')
    op.drop_table('my_trial_stage_access', schema='my_trials')
    op.drop_table('my_trial_stages', schema='my_trials')
    op.drop_table('my_trial_section_context', schema='my_trials')
    op.drop_table('my_trial_section_access', schema='my_trials')
    op.drop_table('my_trial_sections', schema='my_trials')
    op.drop_table('my_trial_deliverable_context', schema='my_trials')
    op.drop_table('my_trial_deliverable_access', schema='my_trials')
    op.drop_table('my_trial_deliverables', schema='my_trials')
    op.drop_table('workflow_stages', schema='my_trials')
    op.drop_table('workflow_definitions', schema='my_trials')
    op.drop_table('ref_sections', schema='my_trials')
    op.drop_table('ref_deliverables', schema='my_trials')
    op.drop_table('ref_modules', schema='my_trials')
    op.drop_table('my_trial_module_access', schema='my_trials')
    op.drop_table('my_trial_modules', schema='my_trials')
    op.drop_table('my_trial_access', schema='my_trials')
    op.drop_table('my_trials', schema='my_trials')
