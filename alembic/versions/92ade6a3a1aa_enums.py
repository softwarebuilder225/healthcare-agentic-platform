"""Enums

Revision ID: 92ade6a3a1aa
Revises: 909c7a3463d8
Create Date: 2026-02-09 21:00:50.625739

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from common.utils.utils_alembic import create_enum_if_not_exists


# revision identifiers, used by Alembic.
revision: str = '92ade6a3a1aa'
down_revision: Union[str, None] = '909c7a3463d8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # -----------------
    # My Trials ENUMS
    # -----------------
    
    create_enum_if_not_exists('trialstatus', ['initialized', 'active', 'on_hold', 'completed', 'archived'], schema='my_trials')
    
    create_enum_if_not_exists('moduletype', ['kscribe', 'site_selection', 'pre_screening'], schema='my_trials')
    
    create_enum_if_not_exists('accesslevel', ['deny', 'none', 'view', 'member', 'admin'], schema='my_trials')
    
    create_enum_if_not_exists('sectiontype', [
        'objectives_endpoints', 'study_design', 'eligibility_criteria', 'study_intervention', 'schedule_activities', 'statistical_considerations',
        'csr_synopsis', 'csr_introduction', 'csr_study_objectives', 'csr_investigational_plan', 'csr_study_patients', 'csr_efficacy_evaluation', 'csr_safety_evaluation', 'csr_discussion_conclusions',
        'kb_research_agent', 'general', 'benchmarking', 'delta', 'regulatory', 'medical_writing'
    ], schema='my_trials')
    
    create_enum_if_not_exists('sectionstatus', ['not_started', 'in_progress', 'draft', 'ai_generated', 'in_review', 'revision_requested', 'approved', 'locked'], schema='my_trials')
    
    create_enum_if_not_exists('deliverabletype', [
        'reg_strategy_memo', 'tpp_profile', 'label_gap_assess', 'protocol_synopsis', 'full_protocol', 'elig_criteria_pkg',
        'investigator_brochure', 'informed_consent_form', 'stat_analysis_plan', 'preind_slide_deck', 'meeting_request_letter',
        'briefing_package', 'minutes_recon', 'eop_meeting_package', 'odd_designation', 'fasttrack_designation', 'bt_rmat_prime_pkg',
        'ipsp_plan', 'pip_plan', 'ind_readiness_map', 'cta_impd_package', 'ind_amendments', 'ind_annual_report',
        'clinical_study_report', 'clinical_overview_25', 'clinical_summaries_27', 'nonclinical_overview_24', 'nonclinical_summaries_26',
        'quality_overall_summary', 'labeling_pack', 'adcom_briefing_book'
    ], schema='my_trials')
    
    create_enum_if_not_exists('workflowtype', ['section_approval', 'protocol_approval'], schema='my_trials')
    
    create_enum_if_not_exists('workflowstagetype', ['author', 'review', 'approve'], schema='my_trials')
    
    create_enum_if_not_exists('contentversionstatus', ['draft', 'submitted', 'approved', 'rejected', 'archived'], schema='my_trials')
    
    create_enum_if_not_exists('workflowstatus', ['not_started', 'in_progress', 'completed', 'pending'], schema='my_trials')
    
    create_enum_if_not_exists('workflowaction', ['submit_for_review', 'submit_for_approval', 'request_changes', 'reject', 'approve'], schema='my_trials')
    
    create_enum_if_not_exists('commenttype', ['comment', 'feedback'], schema='my_trials')
    
    # -----------------
    # Agent ENUMS
    # -----------------
    
    create_enum_if_not_exists('conversationstatus', ['initializing', 'in_progress', 'active', 'closed', 'archived'], schema='my_trials')
    
    create_enum_if_not_exists('knowledgebasetype', ['research_agent', 'ctgov', 'data_hub'], schema='my_trials')
        
    create_enum_if_not_exists('agenttype', [
        'objectives_endpoints', 'study_design', 'eligibility_criteria', 'study_intervention', 'schedule_activities', 'statistical_considerations',
        'csr_synopsis', 'csr_introduction', 'csr_study_objectives', 'csr_investigational_plan', 'csr_study_patients', 'csr_efficacy_evaluation', 'csr_safety_evaluation', 'csr_discussion_conclusions',
        'kb_research_agent', 'generate_protocol', 'general_assistance', 'conversation_summary'
    ], schema='my_trials')
    
    create_enum_if_not_exists('agentsectiontype', ['section', 'kb_research_agent', 'general', 'benchmarking', 'delta', 'regulatory', 'medical_writing'], schema='my_trials')

    # -----------------
    # Agent Job ENUMS
    # -----------------

    create_enum_if_not_exists('agentjobtype', ['generate_new_doc', 'patch_existing_doc', 'section_generate'], schema='my_trials')

    create_enum_if_not_exists('agentjobstatus', ['pending', 'planning', 'in_progress', 'reviewing', 'awaiting_user', 'completed', 'failed', 'cancelled'], schema='my_trials')

    create_enum_if_not_exists('agentjobstepstatus', ['pending', 'in_progress', 'completed', 'failed', 'skipped'], schema='my_trials')

    create_enum_if_not_exists('agentjobstepstage', ['planning', 'section_generate', 'consistency_review', 'template_patch', 'finalize'], schema='my_trials')


def downgrade() -> None:
    # Drop Agent Job enums
    op.execute('DROP TYPE IF EXISTS my_trials.agentjobstepstage')
    op.execute('DROP TYPE IF EXISTS my_trials.agentjobstepstatus')
    op.execute('DROP TYPE IF EXISTS my_trials.agentjobstatus')
    op.execute('DROP TYPE IF EXISTS my_trials.agentjobtype')

    # Drop Agent enums
    op.execute('DROP TYPE IF EXISTS my_trials.agentsectiontype')
    op.execute('DROP TYPE IF EXISTS my_trials.agenttype')
    op.execute('DROP TYPE IF EXISTS my_trials.knowledgebasetype')
    op.execute('DROP TYPE IF EXISTS my_trials.conversationstatus')
    
    # Drop My Trials enums
    op.execute('DROP TYPE IF EXISTS my_trials.commenttype')
    op.execute('DROP TYPE IF EXISTS my_trials.workflowaction')
    op.execute('DROP TYPE IF EXISTS my_trials.workflowstatus')
    op.execute('DROP TYPE IF EXISTS my_trials.contentversionstatus')
    op.execute('DROP TYPE IF EXISTS my_trials.workflowstagetype')
    op.execute('DROP TYPE IF EXISTS my_trials.workflowtype')
    op.execute('DROP TYPE IF EXISTS my_trials.deliverabletype')
    op.execute('DROP TYPE IF EXISTS my_trials.sectionstatus')
    op.execute('DROP TYPE IF EXISTS my_trials.sectiontype')
    op.execute('DROP TYPE IF EXISTS my_trials.accesslevel')
    op.execute('DROP TYPE IF EXISTS my_trials.moduletype')
    op.execute('DROP TYPE IF EXISTS my_trials.trialstatus')
