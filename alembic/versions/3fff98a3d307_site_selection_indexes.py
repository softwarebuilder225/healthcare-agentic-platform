"""Site Selection Indexes

Revision ID: 3fff98a3d307
Revises: 9ba8d6816373
Create Date: 2026-03-05 20:25:11.975333

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from common.utils.utils_alembic import (create_index_if_not_exists, get_unique_constraints_and_indexes, 
                                        create_indexes_for_unique_constraints, create_lower_index_if_not_exists)




# revision identifiers, used by Alembic.
revision: str = '3fff98a3d307'
down_revision: Union[str, None] = '9ba8d6816373'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""

    list_uq_idx = get_unique_constraints_and_indexes()

    # --------------------------------------------
    # my_site_team_members - site-scoped contact directory
    # --------------------------------------------

    create_index_if_not_exists('idx_ss_my_site_team_members_site_id', 'my_site_team_members', ['site_id'], 'site_selection')
    create_index_if_not_exists('idx_ss_my_site_team_members_role', 'my_site_team_members', ['role'], 'site_selection')
    create_index_if_not_exists('idx_ss_my_site_team_members_is_active', 'my_site_team_members', ['is_active'], 'site_selection')
    create_lower_index_if_not_exists('idx_ss_my_site_team_members_email_lower', 'my_site_team_members', 'email', 'site_selection')
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_ss_my_site_team_members_credentials_gin
        ON site_selection.my_site_team_members USING GIN (credentials)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_ss_my_site_team_members_tags_gin
        ON site_selection.my_site_team_members USING GIN (tags)
    """)

    # --------------------------------------------
    # my_site_team_member_associations - trial/module visibility of contacts
    # --------------------------------------------

    create_indexes_for_unique_constraints(list_uq_idx, 'my_site_team_member_associations', 'site_selection')
    create_index_if_not_exists('idx_ss_team_member_assoc_member_id', 'my_site_team_member_associations', ['my_site_team_member_id'], 'site_selection')
    create_index_if_not_exists('idx_ss_team_member_assoc_trial_id', 'my_site_team_member_associations', ['trial_id'], 'site_selection')
    create_index_if_not_exists('idx_ss_team_member_assoc_module_id', 'my_site_team_member_associations', ['module_id'], 'site_selection')
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_ss_team_member_assoc_tags_gin
        ON site_selection.my_site_team_member_associations USING GIN (tags)
    """)

    # --------------------------------------------
    # my_site_selection_sites
    # --------------------------------------------

    create_indexes_for_unique_constraints(list_uq_idx, 'my_site_selection_sites', 'site_selection')
    create_index_if_not_exists('idx_ss_sites_trial_id', 'my_site_selection_sites', ['trial_id'], 'site_selection')
    create_index_if_not_exists('idx_ss_sites_module_id', 'my_site_selection_sites', ['module_id'], 'site_selection')
    create_index_if_not_exists('idx_ss_sites_site_id', 'my_site_selection_sites', ['site_id'], 'site_selection')
    create_index_if_not_exists('idx_ss_sites_status', 'my_site_selection_sites', ['status'], 'site_selection')
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_ss_sites_tags_gin
        ON site_selection.my_site_selection_sites USING GIN (tags)
    """)

    # --------------------------------------------
    # site_selection_activities
    # --------------------------------------------

    create_index_if_not_exists('idx_ss_activities_site_id', 'site_selection_activities', ['site_selection_site_id'], 'site_selection')
    create_index_if_not_exists('idx_ss_activities_activity_type', 'site_selection_activities', ['activity_type'], 'site_selection')
    create_index_if_not_exists('idx_ss_activities_priority', 'site_selection_activities', ['priority'], 'site_selection')
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_ss_activities_activity_info_gin
        ON site_selection.site_selection_activities USING GIN (activity_info)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_ss_activities_tags_gin
        ON site_selection.site_selection_activities USING GIN (tags)
    """)

    # --------------------------------------------
    # site_selection_activity_documents
    # --------------------------------------------

    create_index_if_not_exists('idx_ss_activity_docs_activity_id', 'site_selection_activity_documents', ['activity_id'], 'site_selection')
    create_index_if_not_exists('idx_ss_activity_docs_document_type', 'site_selection_activity_documents', ['document_type'], 'site_selection')
    create_index_if_not_exists('idx_ss_activity_docs_mime_type', 'site_selection_activity_documents', ['mime_type'], 'site_selection')
    create_index_if_not_exists('idx_ss_activity_docs_file_name', 'site_selection_activity_documents', ['file_name'], 'site_selection')

    # --------------------------------------------
    # site_selection_documents
    # --------------------------------------------

    create_index_if_not_exists('idx_ss_documents_trial_id', 'site_selection_documents', ['trial_id'], 'site_selection')
    create_index_if_not_exists('idx_ss_documents_module_id', 'site_selection_documents', ['module_id'], 'site_selection')
    create_index_if_not_exists('idx_ss_documents_document_type', 'site_selection_documents', ['document_type'], 'site_selection')

    # --------------------------------------------
    # feasibility_form_question_bank
    # --------------------------------------------

    create_index_if_not_exists('idx_ss_ff_qbank_category', 'feasibility_form_question_bank', ['category'], 'site_selection')
    create_index_if_not_exists('idx_ss_ff_qbank_is_active', 'feasibility_form_question_bank', ['is_active'], 'site_selection')
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_ss_ff_qbank_tags_gin
        ON site_selection.feasibility_form_question_bank USING GIN (tags)
    """)

    # --------------------------------------------
    # feasibility_form_trial
    # --------------------------------------------

    create_indexes_for_unique_constraints(list_uq_idx, 'feasibility_form_trial', 'site_selection')
    create_index_if_not_exists('idx_ss_ff_trial_trial_id', 'feasibility_form_trial', ['trial_id'], 'site_selection')
    create_index_if_not_exists('idx_ss_ff_trial_module_id', 'feasibility_form_trial', ['module_id'], 'site_selection')
    create_index_if_not_exists('idx_ss_ff_trial_status', 'feasibility_form_trial', ['status'], 'site_selection')
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_ss_ff_trial_tags_gin
        ON site_selection.feasibility_form_trial USING GIN (tags)
    """)

    # --------------------------------------------
    # feasibility_forms_sent
    # --------------------------------------------

    create_indexes_for_unique_constraints(list_uq_idx, 'feasibility_forms_sent', 'site_selection')
    create_index_if_not_exists('idx_ss_ff_sent_form_uq_id', 'feasibility_forms_sent', ['form_uq_id'], 'site_selection')
    create_index_if_not_exists('idx_ss_ff_sent_trial_id', 'feasibility_forms_sent', ['trial_id'], 'site_selection')
    create_index_if_not_exists('idx_ss_ff_sent_module_id', 'feasibility_forms_sent', ['module_id'], 'site_selection')
    create_index_if_not_exists('idx_ss_ff_sent_response_org_id', 'feasibility_forms_sent', ['response_org_id'], 'site_selection')
    create_index_if_not_exists('idx_ss_ff_sent_site_selection_site_id', 'feasibility_forms_sent', ['site_selection_site_id'], 'site_selection')
    create_index_if_not_exists('idx_ss_ff_sent_status', 'feasibility_forms_sent', ['status'], 'site_selection')
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_ss_ff_sent_tags_gin
        ON site_selection.feasibility_forms_sent USING GIN (tags)
    """)

    # --------------------------------------------
    # feasibility_form_responses
    # --------------------------------------------

    create_indexes_for_unique_constraints(list_uq_idx, 'feasibility_form_responses', 'site_selection')
    create_index_if_not_exists('idx_ss_ff_responses_form_uq_id', 'feasibility_form_responses', ['form_uq_id'], 'site_selection')
    create_index_if_not_exists('idx_ss_ff_responses_trial_id', 'feasibility_form_responses', ['trial_id'], 'site_selection')
    create_index_if_not_exists('idx_ss_ff_responses_module_id', 'feasibility_form_responses', ['module_id'], 'site_selection')
    create_index_if_not_exists('idx_ss_ff_responses_response_org_id', 'feasibility_form_responses', ['response_org_id'], 'site_selection')
    create_index_if_not_exists('idx_ss_ff_responses_question_id', 'feasibility_form_responses', ['question_id'], 'site_selection')
    create_index_if_not_exists('idx_ss_ff_responses_responded_by', 'feasibility_form_responses', ['responded_by'], 'site_selection')


def downgrade() -> None:
    """Downgrade schema."""
    pass
