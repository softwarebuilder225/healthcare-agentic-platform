"""My Trial Indexes

Revision ID: c804f644f5c5
Revises: ab500bdb2700
Create Date: 2026-02-10 11:26:36.667902

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from common.utils.utils_alembic import (create_index_if_not_exists, get_unique_constraints_and_indexes, 
                                        create_indexes_for_unique_constraints, create_lower_index_if_not_exists)


# revision identifiers, used by Alembic.
revision: str = 'c804f644f5c5'
down_revision: Union[str, None] = 'ab500bdb2700'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    
    list_uq_idx = get_unique_constraints_and_indexes()

    # --------------------------------------------
    # Indexes for My Trials Schema - Core Tables
    # --------------------------------------------

    # my_trials table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'my_trials', 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trials_status', 'my_trials', ['status'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trials_created_by', 'my_trials', ['created_by'], 'my_trials')
    
    # GIN indexes for array fields
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_my_trials_tags_gin 
        ON my_trials.my_trials USING GIN (tags)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_my_trials_trial_identifiers_gin 
        ON my_trials.my_trials USING GIN (trial_identifiers)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_my_trials_conditions_gin 
        ON my_trials.my_trials USING GIN (conditions)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_my_trials_interventions_gin 
        ON my_trials.my_trials USING GIN (interventions)
    """)
    
    # my_trial_user_trial_access table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'my_trial_user_trial_access', 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_user_trial_access_trial_id', 'my_trial_user_trial_access', ['trial_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_user_trial_access_org_id', 'my_trial_user_trial_access', ['org_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_user_trial_access_user_id', 'my_trial_user_trial_access', ['user_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_user_trial_access_access_level', 'my_trial_user_trial_access', ['access_level'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_user_trial_access_user_trial', 'my_trial_user_trial_access', ['user_id', 'trial_id'], 'my_trials')

    # my_trial_users table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'my_trial_users', 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_users_trial_id', 'my_trial_users', ['trial_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_users_user_id', 'my_trial_users', ['user_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_users_is_active', 'my_trial_users', ['is_active'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_users_trial_active', 'my_trial_users', ['trial_id', 'is_active'], 'my_trials')

    # my_trial_modules table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'my_trial_modules', 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_modules_trial_id', 'my_trial_modules', ['trial_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_modules_module_type', 'my_trial_modules', ['module_type'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_modules_sequence_order', 'my_trial_modules', ['sequence_order'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_modules_is_active', 'my_trial_modules', ['is_active'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_modules_status', 'my_trial_modules', ['status'], 'my_trials')
    
    # GIN indexes for JSONB and array fields
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_my_trial_modules_module_config_gin 
        ON my_trials.my_trial_modules USING GIN (module_config)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_my_trial_modules_tags_gin 
        ON my_trials.my_trial_modules USING GIN (tags)
    """)
    
    # my_trial_user_module_access table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'my_trial_user_module_access', 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_user_module_access_module_id', 'my_trial_user_module_access', ['module_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_user_module_access_user_id', 'my_trial_user_module_access', ['user_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_user_module_access_access_level', 'my_trial_user_module_access', ['access_level'], 'my_trials')

    # my_trial_deliverables table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'my_trial_deliverables', 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_deliverables_module_id', 'my_trial_deliverables', ['module_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_deliverables_deliverable_type', 'my_trial_deliverables', ['deliverable_type'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_deliverables_status', 'my_trial_deliverables', ['status'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_deliverables_sequence_order', 'my_trial_deliverables', ['sequence_order'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_deliverables_is_active', 'my_trial_deliverables', ['is_active'], 'my_trials')
    
    # GIN indexes for JSONB and array fields
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_my_trial_deliverables_deliverable_config_gin 
        ON my_trials.my_trial_deliverables USING GIN (deliverable_config)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_my_trial_deliverables_tags_gin 
        ON my_trials.my_trial_deliverables USING GIN (tags)
    """)

    # my_trial_user_deliverable_access table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'my_trial_user_deliverable_access', 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_user_deliverable_access_deliverable_id', 'my_trial_user_deliverable_access', ['deliverable_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_user_deliverable_access_user_id', 'my_trial_user_deliverable_access', ['user_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_user_deliverable_access_access_level', 'my_trial_user_deliverable_access', ['access_level'], 'my_trials')

    # my_trial_deliverable_context table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'my_trial_deliverable_context', 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_deliverable_context_deliverable_id', 'my_trial_deliverable_context', ['deliverable_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_deliverable_context_info_type', 'my_trial_deliverable_context', ['info_type'], 'my_trials')
    
    # GIN indexes for JSONB and array fields
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_my_trial_deliverable_context_info_metadata_gin 
        ON my_trials.my_trial_deliverable_context USING GIN (info_metadata)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_my_trial_deliverable_context_tags_gin 
        ON my_trials.my_trial_deliverable_context USING GIN (tags)
    """)

    # my_trial_sections table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'my_trial_sections', 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_sections_deliverable_id', 'my_trial_sections', ['deliverable_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_sections_section_type', 'my_trial_sections', ['section_type'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_sections_status', 'my_trial_sections', ['status'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_sections_sequence_order', 'my_trial_sections', ['sequence_order'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_sections_is_active', 'my_trial_sections', ['is_active'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_sections_workflow_id', 'my_trial_sections', ['workflow_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_sections_workflow_type', 'my_trial_sections', ['workflow_type'], 'my_trials')
    
    # GIN indexes for JSONB and array fields
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_my_trial_sections_section_config_gin 
        ON my_trials.my_trial_sections USING GIN (section_config)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_my_trial_sections_tags_gin 
        ON my_trials.my_trial_sections USING GIN (tags)
    """)

    # my_trial_user_section_access table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'my_trial_user_section_access', 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_user_section_access_section_id', 'my_trial_user_section_access', ['section_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_user_section_access_user_id', 'my_trial_user_section_access', ['user_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_user_section_access_access_level', 'my_trial_user_section_access', ['access_level'], 'my_trials')

    # my_trial_section_context table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'my_trial_section_context', 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_section_context_section_id', 'my_trial_section_context', ['section_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_section_context_info_type', 'my_trial_section_context', ['info_type'], 'my_trials')
    
    # GIN index for info_metadata JSONB
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_my_trial_section_context_info_metadata_gin 
        ON my_trials.my_trial_section_context USING GIN (info_metadata)
    """)

    # my_trial_stages table indexes
    create_index_if_not_exists('idx_my_trials_my_trial_stages_section_id', 'my_trial_stages', ['section_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_stages_workflow_id', 'my_trial_stages', ['workflow_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_stages_stage_type', 'my_trial_stages', ['stage_type'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_stages_workflow_id_stage_type', 'my_trial_stages', ['workflow_id', 'stage_type'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_stages_sequence_order', 'my_trial_stages', ['sequence_order'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_stages_is_active', 'my_trial_stages', ['is_active'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_stages_is_current', 'my_trial_stages', ['is_current'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_stages_status', 'my_trial_stages', ['status'], 'my_trials')
    
    # GIN indexes for JSONB and array fields
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_my_trial_stages_workflow_actions_gin 
        ON my_trials.my_trial_stages USING GIN (workflow_actions)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_my_trial_stages_tags_gin 
        ON my_trials.my_trial_stages USING GIN (tags)
    """)

    # my_trial_user_stage_access table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'my_trial_user_stage_access', 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_user_stage_access_stage_id', 'my_trial_user_stage_access', ['stage_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_user_stage_access_user_id', 'my_trial_user_stage_access', ['user_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_user_stage_access_access_level', 'my_trial_user_stage_access', ['access_level'], 'my_trials')

    # ref_modules table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'ref_modules', 'my_trials')
    create_index_if_not_exists('idx_my_trials_ref_modules_sequence_order', 'ref_modules', ['sequence_order'], 'my_trials')

    # ref_deliverables table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'ref_deliverables', 'my_trials')
    create_index_if_not_exists('idx_my_trials_ref_deliverables_module_uq_id', 'ref_deliverables', ['module_uq_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_ref_deliverables_sequence_order', 'ref_deliverables', ['sequence_order'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_ref_deliverables_category', 'ref_deliverables', ['category'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_ref_deliverables_stage', 'ref_deliverables', ['stage'], 'my_trials')

    # ref_sections table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'ref_sections', 'my_trials')
    create_index_if_not_exists('idx_my_trials_ref_sections_module_uq_id', 'ref_sections', ['module_uq_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_ref_sections_deliverable_uq_id', 'ref_sections', ['deliverable_uq_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_ref_sections_section_type', 'ref_sections', ['section_type'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_ref_sections_sequence_order', 'ref_sections', ['sequence_order'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_ref_sections_is_virtual', 'ref_sections', ['is_virtual'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_ref_sections_auto_initialize', 'ref_sections', ['auto_initialize'], 'my_trials')

    # --------------------------------------------
    # Indexes for My Trials Schema - Data Hub Tables
    # --------------------------------------------

    # my_trial_data_hub table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'my_trial_data_hub', 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_data_hub_trial_id', 'my_trial_data_hub', ['trial_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_data_hub_source_id_hash', 'my_trial_data_hub', ['source_id_hash'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_data_hub_file_type', 'my_trial_data_hub', ['file_type'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_data_hub_category', 'my_trial_data_hub', ['category'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_data_hub_source', 'my_trial_data_hub', ['source'], 'my_trials')
    
    # GIN indexes for array and JSONB fields
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_my_trial_data_hub_tags_gin 
        ON my_trials.my_trial_data_hub USING GIN (tags)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_my_trial_data_hub_additional_metadata_gin 
        ON my_trials.my_trial_data_hub USING GIN (additional_metadata)
    """)
    
    # Text search indexes
    create_lower_index_if_not_exists('idx_my_trials_my_trial_data_hub_title_lower', 'my_trial_data_hub', 'title', 'my_trials')
    create_lower_index_if_not_exists('idx_my_trials_my_trial_data_hub_file_name_lower', 'my_trial_data_hub', 'file_name', 'my_trials')

    # my_trial_data_hub_embeddings table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'my_trial_data_hub_embeddings', 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_data_hub_embeddings_data_hub_id', 'my_trial_data_hub_embeddings', ['data_hub_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_data_hub_embeddings_embedding_type', 'my_trial_data_hub_embeddings', ['embedding_type'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_data_hub_embeddings_chunk_index', 'my_trial_data_hub_embeddings', ['chunk_index'], 'my_trials')
    
    # HNSW vector index for fast similarity search
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_my_trial_data_hub_embeddings_embedding_hnsw 
        ON my_trials.my_trial_data_hub_embeddings 
        USING hnsw (embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
    """)

    # my_trial_data_hub_associations table indexes (junction table)
    create_indexes_for_unique_constraints(list_uq_idx, 'my_trial_data_hub_associations', 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_data_hub_associations_data_hub_id', 'my_trial_data_hub_associations', ['data_hub_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_data_hub_associations_trial_id', 'my_trial_data_hub_associations', ['trial_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_data_hub_associations_module_id', 'my_trial_data_hub_associations', ['module_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_data_hub_associations_deliverable_id', 'my_trial_data_hub_associations', ['deliverable_id'], 'my_trials')

    # --------------------------------------------
    # Indexes for My Trials Schema - Workflow Tables
    # --------------------------------------------

    # ref_stages table indexes
    create_index_if_not_exists('idx_my_trials_ref_stages_workflow_id', 'ref_stages', ['workflow_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_ref_stages_stage_type', 'ref_stages', ['stage_type'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_ref_stages_sequence_order', 'ref_stages', ['sequence_order'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_ref_stages_workflow_type', 'ref_stages', ['workflow_type'], 'my_trials')
    
    # GIN index for workflow_actions JSONB
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_ref_stages_workflow_actions_gin 
        ON my_trials.ref_stages USING GIN (workflow_actions)
    """)

    # --------------------------------------------
    # Indexes for My Trials Schema - Content Tables
    # --------------------------------------------

    # stage_content table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'stage_content', 'my_trials')
    create_index_if_not_exists('idx_my_trials_stage_content_section_id', 'stage_content', ['section_id'], 'my_trials')

    # stage_content_associations table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'stage_content_associations', 'my_trials')
    create_index_if_not_exists('idx_my_trials_stage_content_associations_section_id', 'stage_content_associations', ['section_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_stage_content_associations_stage_id', 'stage_content_associations', ['stage_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_stage_content_associations_content_id', 'stage_content_associations', ['content_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_stage_content_associations_action', 'stage_content_associations', ['action'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_stage_content_associations_user_id', 'stage_content_associations', ['user_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_stage_content_associations_is_current', 'stage_content_associations', ['is_current'], 'my_trials')

    # stage_content_comments table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'stage_content_comments', 'my_trials')
    create_index_if_not_exists('idx_my_trials_stage_content_comments_association_id', 'stage_content_comments', ['association_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_stage_content_comments_is_resolved', 'stage_content_comments', ['is_resolved'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_stage_content_comments_parent_comment_id', 'stage_content_comments', ['parent_comment_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_stage_content_comments_root_comment_id', 'stage_content_comments', ['root_comment_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_stage_content_comments_comment_type', 'stage_content_comments', ['comment_type'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_stage_content_comments_is_deleted', 'stage_content_comments', ['is_deleted'], 'my_trials')

    # stage_content_comment_anchors table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'stage_content_comment_anchors', 'my_trials')
    create_index_if_not_exists('idx_my_trials_stage_content_comment_anchors_comment_id', 'stage_content_comment_anchors', ['comment_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_stage_content_comment_anchors_content_id', 'stage_content_comment_anchors', ['content_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_stage_content_comment_anchors_status', 'stage_content_comment_anchors', ['status'], 'my_trials')

    # GIN indexes for JSONB fields
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_stage_content_comment_anchors_content_reference_gin 
        ON my_trials.stage_content_comment_anchors USING GIN (content_reference)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_stage_content_comment_anchors_position_history_gin 
        ON my_trials.stage_content_comment_anchors USING GIN (position_history)
    """)

    # GIN index for action_metadata JSONB
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_stage_content_associations_action_metadata_gin 
        ON my_trials.stage_content_associations USING GIN (action_metadata)
    """)

    # --------------------------------------------
    # Indexes for My Trials Schema - Agent Tables
    # --------------------------------------------

    # agent_model_list table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'agent_model_list', 'my_trials')
    create_index_if_not_exists('idx_my_trials_agent_model_list_model_provider', 'agent_model_list', ['model_provider'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_agent_model_list_is_active', 'agent_model_list', ['is_active'], 'my_trials')
    
    # GIN index for config JSONB
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_agent_model_list_config_gin 
        ON my_trials.agent_model_list USING GIN (config)
    """)

    # agent_master table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'agent_master', 'my_trials')
    create_index_if_not_exists('idx_my_trials_agent_master_agent_type', 'agent_master', ['agent_type'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_agent_master_default_model_id', 'agent_master', ['default_model_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_agent_master_is_active', 'agent_master', ['is_active'], 'my_trials')
    
    # GIN index for agent_config JSONB
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_agent_master_agent_config_gin 
        ON my_trials.agent_master USING GIN (agent_config)
    """)

    # section_agent_settings table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'section_agent_settings', 'my_trials')
    create_index_if_not_exists('idx_my_trials_section_agent_settings_deliverable_id', 'section_agent_settings', ['deliverable_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_section_agent_settings_section_id', 'section_agent_settings', ['section_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_section_agent_settings_agent_master_id', 'section_agent_settings', ['agent_master_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_section_agent_settings_model_id', 'section_agent_settings', ['model_id'], 'my_trials')
    
    # GIN index for instance_config JSONB
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_section_agent_settings_instance_config_gin 
        ON my_trials.section_agent_settings USING GIN (instance_config)
    """)

    # conversations table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'conversations', 'my_trials')
    create_index_if_not_exists('idx_my_trials_conversations_deliverable_id', 'conversations', ['deliverable_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_conversations_section_id', 'conversations', ['section_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_conversations_agent_settings_id', 'conversations', ['agent_settings_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_conversations_user_id', 'conversations', ['user_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_conversations_status', 'conversations', ['status'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_conversations_last_summary_message_id', 'conversations', ['last_summary_message_id'], 'my_trials')
    
    # Composite indexes for common query patterns
    create_index_if_not_exists('idx_my_trials_conversations_user_deliverable', 'conversations', ['user_id', 'deliverable_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_conversations_user_section', 'conversations', ['user_id', 'section_id'], 'my_trials')
    
    # GIN index for chat_metadata JSONB
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_conversations_chat_metadata_gin 
        ON my_trials.conversations USING GIN (chat_metadata)
    """)

    # conversation_messages table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'conversation_messages', 'my_trials')
    create_index_if_not_exists('idx_my_trials_conversation_messages_conversation_id', 'conversation_messages', ['conversation_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_conversation_messages_role', 'conversation_messages', ['role'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_conversation_messages_model_id', 'conversation_messages', ['model_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_conversation_messages_parent_message_id', 'conversation_messages', ['parent_message_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_conversation_messages_is_current', 'conversation_messages', ['is_current'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_conversation_messages_is_edited', 'conversation_messages', ['is_edited'], 'my_trials')
    
    # GIN indexes for JSONB fields
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_conversation_messages_edit_history_gin 
        ON my_trials.conversation_messages USING GIN (edit_history)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_conversation_messages_additional_metadata_gin 
        ON my_trials.conversation_messages USING GIN (additional_metadata)
    """)

    # conversation_summaries table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'conversation_summaries', 'my_trials')
    create_index_if_not_exists('idx_my_trials_conversation_summaries_conversation_id', 'conversation_summaries', ['conversation_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_conversation_summaries_summary_type', 'conversation_summaries', ['summary_type'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_conversation_summaries_start_message_id', 'conversation_summaries', ['start_message_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_conversation_summaries_end_message_id', 'conversation_summaries', ['end_message_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_conversation_summaries_version', 'conversation_summaries', ['version'], 'my_trials')
    
    # GIN indexes for JSONB fields
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_conversation_summaries_key_topics_gin 
        ON my_trials.conversation_summaries USING GIN (key_topics)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_conversation_summaries_important_facts_gin 
        ON my_trials.conversation_summaries USING GIN (important_facts)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_conversation_summaries_user_preferences_gin 
        ON my_trials.conversation_summaries USING GIN (user_preferences)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_conversation_summaries_additional_metadata_gin 
        ON my_trials.conversation_summaries USING GIN (additional_metadata)
    """)

    # shared_conversations table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'shared_conversations', 'my_trials')
    create_index_if_not_exists('idx_my_trials_shared_conversations_deliverable_id', 'shared_conversations', ['deliverable_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_shared_conversations_section_id', 'shared_conversations', ['section_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_shared_conversations_agent_settings_id', 'shared_conversations', ['agent_settings_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_shared_conversations_status', 'shared_conversations', ['status'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_shared_conversations_is_public', 'shared_conversations', ['is_public'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_shared_conversations_last_summary_message_id', 'shared_conversations', ['last_summary_message_id'], 'my_trials')
    
    # GIN index for chat_metadata JSONB
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_shared_conversations_chat_metadata_gin 
        ON my_trials.shared_conversations USING GIN (chat_metadata)
    """)

    # shared_conversation_messages table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'shared_conversation_messages', 'my_trials')
    create_index_if_not_exists('idx_my_trials_shared_conversation_messages_conversation_id', 'shared_conversation_messages', ['conversation_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_shared_conversation_messages_role', 'shared_conversation_messages', ['role'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_shared_conversation_messages_model_id', 'shared_conversation_messages', ['model_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_shared_conversation_messages_parent_message_id', 'shared_conversation_messages', ['parent_message_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_shared_conversation_messages_is_current', 'shared_conversation_messages', ['is_current'], 'my_trials')
    
    # GIN indexes for JSONB fields
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_shared_conversation_messages_edit_history_gin 
        ON my_trials.shared_conversation_messages USING GIN (edit_history)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_shared_conversation_messages_additional_metadata_gin 
        ON my_trials.shared_conversation_messages USING GIN (additional_metadata)
    """)

    # shared_conversation_summaries table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'shared_conversation_summaries', 'my_trials')
    create_index_if_not_exists('idx_my_trials_shared_conversation_summaries_conversation_id', 'shared_conversation_summaries', ['conversation_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_shared_conversation_summaries_summary_type', 'shared_conversation_summaries', ['summary_type'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_shared_conversation_summaries_start_message_id', 'shared_conversation_summaries', ['start_message_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_shared_conversation_summaries_end_message_id', 'shared_conversation_summaries', ['end_message_id'], 'my_trials')
    
    # GIN indexes for JSONB fields
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_shared_conversation_summaries_key_topics_gin 
        ON my_trials.shared_conversation_summaries USING GIN (key_topics)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_shared_conversation_summaries_important_facts_gin 
        ON my_trials.shared_conversation_summaries USING GIN (important_facts)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_shared_conversation_summaries_user_preferences_gin 
        ON my_trials.shared_conversation_summaries USING GIN (user_preferences)
    """)

    # agent_states table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'agent_states', 'my_trials')
    create_index_if_not_exists('idx_my_trials_agent_states_section_id', 'agent_states', ['section_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_agent_states_conversation_id', 'agent_states', ['conversation_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_agent_states_ready_for_finalization', 'agent_states', ['ready_for_finalization'], 'my_trials')
    
    # GIN indexes for JSONB fields
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_agent_states_gathered_information_gin 
        ON my_trials.agent_states USING GIN (gathered_information)
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_agent_states_missing_elements_gin 
        ON my_trials.agent_states USING GIN (missing_elements)
    """)

    # --------------------------------------------
    # Indexes for Knowledge Base Tables
    # --------------------------------------------

    # ctgov_content table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'ctgov_content', 'my_trials')
    create_lower_index_if_not_exists('idx_my_trials_ctgov_content_title_lower', 'ctgov_content', 'title', 'my_trials')
    
    # GIN index for additional_metadata JSONB
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_ctgov_content_additional_metadata_gin 
        ON my_trials.ctgov_content USING GIN (additional_metadata)
    """)

    # ctgov_content_embeddings table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'ctgov_content_embeddings', 'my_trials')
    create_index_if_not_exists('idx_my_trials_ctgov_content_embeddings_ctgov_content_id', 'ctgov_content_embeddings', ['ctgov_content_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_ctgov_content_embeddings_embedding_type', 'ctgov_content_embeddings', ['embedding_type'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_ctgov_content_embeddings_chunk_index', 'ctgov_content_embeddings', ['chunk_index'], 'my_trials')
    
    # HNSW vector index for fast similarity search
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_ctgov_content_embeddings_embedding_hnsw 
        ON my_trials.ctgov_content_embeddings 
        USING hnsw (embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
    """)

    # kb_research_agent table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'kb_research_agent', 'my_trials')
    create_index_if_not_exists('idx_my_trials_kb_research_agent_source_id_hash', 'kb_research_agent', ['source_id_hash'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_kb_research_agent_s3_key', 'kb_research_agent', ['s3_key'], 'my_trials')
    create_lower_index_if_not_exists('idx_my_trials_kb_research_agent_title_lower', 'kb_research_agent', 'title', 'my_trials')
    
    # GIN index for additional_metadata JSONB
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_kb_research_agent_additional_metadata_gin 
        ON my_trials.kb_research_agent USING GIN (additional_metadata)
    """)

    # kb_research_agent_embeddings table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'kb_research_agent_embeddings', 'my_trials')
    create_index_if_not_exists('idx_my_trials_kb_research_agent_embeddings_kb_id', 'kb_research_agent_embeddings', ['kb_research_agent_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_kb_research_agent_embeddings_embedding_type', 'kb_research_agent_embeddings', ['embedding_type'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_kb_research_agent_embeddings_chunk_index', 'kb_research_agent_embeddings', ['chunk_index'], 'my_trials')
    
    # HNSW vector index for fast similarity search
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_kb_research_agent_embeddings_embedding_hnsw 
        ON my_trials.kb_research_agent_embeddings 
        USING hnsw (embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
    """)

    # knowledge_base table indexes (main content table)
    create_indexes_for_unique_constraints(list_uq_idx, 'knowledge_base', 'my_trials')
    create_index_if_not_exists('idx_my_trials_knowledge_base_content_hash', 'knowledge_base', ['content_hash'], 'my_trials')
    create_lower_index_if_not_exists('idx_my_trials_knowledge_base_title_lower', 'knowledge_base', 'title', 'my_trials')
    create_index_if_not_exists('idx_my_trials_knowledge_base_nct_id', 'knowledge_base', ['nct_id'], 'my_trials')
    create_lower_index_if_not_exists('idx_my_trials_knowledge_base_file_name_lower', 'knowledge_base', 'file_name', 'my_trials')
    
    # GIN index for additional_metadata JSONB
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_knowledge_base_additional_metadata_gin 
        ON my_trials.knowledge_base USING GIN (additional_metadata)
    """)

    # knowledge_base_embeddings table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'knowledge_base_embeddings', 'my_trials')
    create_index_if_not_exists('idx_my_trials_knowledge_base_embeddings_kb_id', 'knowledge_base_embeddings', ['knowledge_base_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_knowledge_base_embeddings_embedding_type', 'knowledge_base_embeddings', ['embedding_type'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_knowledge_base_embeddings_chunk_index', 'knowledge_base_embeddings', ['chunk_index'], 'my_trials')
    
    # HNSW vector index for fast similarity search
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_knowledge_base_embeddings_embedding_hnsw 
        ON my_trials.knowledge_base_embeddings 
        USING hnsw (embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
    """)

    # knowledge_base_sources table indexes (source tracking)
    # Partial unique indexes replace the broken multi-column UniqueConstraint: PostgreSQL
    # NULL != NULL semantics mean nullable FK columns cannot enforce uniqueness that way.
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_kb_source_ctgov
            ON my_trials.knowledge_base_sources (knowledge_base_id, source_ctgov_content_id)
            WHERE source_type = 'ctgov'
    """)
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_kb_source_data_hub
            ON my_trials.knowledge_base_sources (knowledge_base_id, source_data_hub_id)
            WHERE source_type = 'data_hub'
    """)
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_kb_source_research_agent
            ON my_trials.knowledge_base_sources (knowledge_base_id, source_research_agent_id)
            WHERE source_type = 'research_agent'
    """)
    create_index_if_not_exists('idx_my_trials_knowledge_base_sources_kb_id', 'knowledge_base_sources', ['knowledge_base_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_knowledge_base_sources_source_type', 'knowledge_base_sources', ['source_type'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_knowledge_base_sources_data_hub_id', 'knowledge_base_sources', ['source_data_hub_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_knowledge_base_sources_ctgov_id', 'knowledge_base_sources', ['source_ctgov_content_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_knowledge_base_sources_research_agent_id', 'knowledge_base_sources', ['source_research_agent_id'], 'my_trials')

    # knowledge_base_associations table indexes (junction table for hierarchy)
    # COALESCE replaces NULLs with 0 so the functional index can enforce uniqueness.
    # A plain UniqueConstraint on nullable columns fails because NULL != NULL in PostgreSQL.
    op.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_kb_assoc_hierarchy
            ON my_trials.knowledge_base_associations (
                knowledge_base_id,
                trial_id,
                COALESCE(module_id, 0),
                COALESCE(deliverable_id, 0),
                COALESCE(section_id, 0)
            )
    """)
    create_index_if_not_exists('idx_my_trials_knowledge_base_associations_kb_id', 'knowledge_base_associations', ['knowledge_base_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_knowledge_base_associations_trial_id', 'knowledge_base_associations', ['trial_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_knowledge_base_associations_module_id', 'knowledge_base_associations', ['module_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_knowledge_base_associations_deliverable_id', 'knowledge_base_associations', ['deliverable_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_knowledge_base_associations_section_id', 'knowledge_base_associations', ['section_id'], 'my_trials')
    
    # GIN index for tags array
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_knowledge_base_associations_tags_gin 
        ON my_trials.knowledge_base_associations USING GIN (tags)
    """)

    # kb_research_agent_results table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'kb_research_agent_results', 'my_trials')
    create_index_if_not_exists('idx_my_trials_kb_research_agent_results_conversation_id', 'kb_research_agent_results', ['conversation_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_kb_research_agent_results_in_kb', 'kb_research_agent_results', ['in_kb'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_kb_research_agent_results_kb_research_agent_id', 'kb_research_agent_results', ['kb_research_agent_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_kb_research_agent_results_knowledge_base_id', 'kb_research_agent_results', ['knowledge_base_id'], 'my_trials')

    # --------------------------------------------
    # Indexes for My Trials Schema - Team Tables
    # --------------------------------------------

    # my_trial_teams table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'my_trial_teams', 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_teams_trial_id', 'my_trial_teams', ['trial_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_teams_is_active', 'my_trial_teams', ['is_active'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_teams_trial_active', 'my_trial_teams', ['trial_id', 'is_active'], 'my_trials')

    # my_trial_team_members table indexes
    create_indexes_for_unique_constraints(list_uq_idx, 'my_trial_team_members', 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_team_members_team_id', 'my_trial_team_members', ['team_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_team_members_user_id', 'my_trial_team_members', ['user_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_team_members_org_id', 'my_trial_team_members', ['org_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_team_members_is_active', 'my_trial_team_members', ['is_active'], 'my_trials')
    # Composite: active members of a team — WHERE team_id=X AND is_active=True
    create_index_if_not_exists('idx_my_trials_my_trial_team_members_team_active', 'my_trial_team_members', ['team_id', 'is_active'], 'my_trials')
    # Composite: membership check — WHERE team_id=X AND user_id=Y AND org_id=Z AND is_active=True
    create_index_if_not_exists('idx_my_trials_my_trial_team_members_team_user_org_active', 'my_trial_team_members', ['team_id', 'user_id', 'org_id', 'is_active'], 'my_trials')

    # --------------------------------------------
    # Indexes for My Trials Schema - Team Permission Tables
    # --------------------------------------------

    # my_trial_team_trial_access table indexes (TRIAL level)
    # UQ is (trial_id, team_id) — covers: WHERE trial_id=X AND team_id=Y
    create_indexes_for_unique_constraints(list_uq_idx, 'my_trial_team_trial_access', 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_team_trial_access_team_id', 'my_trial_team_trial_access', ['team_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_team_trial_access_trial_id', 'my_trial_team_trial_access', ['trial_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_team_trial_access_is_active', 'my_trial_team_trial_access', ['is_active'], 'my_trials')

    # my_trial_team_module_access table indexes (MODULE level)
    # UQ is (module_id, team_id) — but queries filter: WHERE team_id=X AND module_id IN(...)
    # Add team_id-leading composite for that access pattern
    create_indexes_for_unique_constraints(list_uq_idx, 'my_trial_team_module_access', 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_team_module_access_team_id', 'my_trial_team_module_access', ['team_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_team_module_access_module_id', 'my_trial_team_module_access', ['module_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_team_module_access_is_active', 'my_trial_team_module_access', ['is_active'], 'my_trials')
    # Composite: WHERE team_id=X AND module_id IN(...) AND is_active=True
    create_index_if_not_exists('idx_my_trials_my_trial_team_module_access_team_module', 'my_trial_team_module_access', ['team_id', 'module_id', 'is_active'], 'my_trials')

    # my_trial_team_deliverable_access table indexes (DELIVERABLE level)
    # UQ is (deliverable_id, team_id) — queries filter: WHERE team_id=X AND deliverable_id IN(...)
    create_indexes_for_unique_constraints(list_uq_idx, 'my_trial_team_deliverable_access', 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_team_deliverable_access_team_id', 'my_trial_team_deliverable_access', ['team_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_team_deliverable_access_deliverable_id', 'my_trial_team_deliverable_access', ['deliverable_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_team_deliverable_access_is_active', 'my_trial_team_deliverable_access', ['is_active'], 'my_trials')
    # Composite: WHERE team_id=X AND deliverable_id IN(...) AND is_active=True
    create_index_if_not_exists('idx_my_trials_my_trial_team_deliverable_access_team_deliv', 'my_trial_team_deliverable_access', ['team_id', 'deliverable_id', 'is_active'], 'my_trials')

    # my_trial_team_section_access table indexes (SECTION level)
    # UQ is (section_id, team_id) — queries filter: WHERE team_id=X AND section_id IN(...)
    create_indexes_for_unique_constraints(list_uq_idx, 'my_trial_team_section_access', 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_team_section_access_team_id', 'my_trial_team_section_access', ['team_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_team_section_access_section_id', 'my_trial_team_section_access', ['section_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_my_trial_team_section_access_is_active', 'my_trial_team_section_access', ['is_active'], 'my_trials')
    # Composite: WHERE team_id=X AND section_id IN(...) AND is_active=True
    create_index_if_not_exists('idx_my_trials_my_trial_team_section_access_team_section', 'my_trial_team_section_access', ['team_id', 'section_id', 'is_active'], 'my_trials')

    # --------------------------------------------
    # Indexes for My Trials Schema - Direct Content Tables
    # --------------------------------------------

    # direct_content_blocks table indexes
    create_index_if_not_exists('idx_my_trials_direct_content_blocks_section_id', 'direct_content_blocks', ['section_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_direct_content_blocks_section_current', 'direct_content_blocks', ['section_id', 'is_current', 'sequence_order'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_direct_content_blocks_is_current', 'direct_content_blocks', ['is_current'], 'my_trials')

    # GIN index for block_metadata JSONB
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_direct_content_blocks_block_metadata_gin 
        ON my_trials.direct_content_blocks USING GIN (block_metadata)
    """)

    # direct_content_activity table indexes
    create_index_if_not_exists('idx_my_trials_direct_content_activity_block_id', 'direct_content_activity', ['block_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_direct_content_activity_section_id', 'direct_content_activity', ['section_id'], 'my_trials')
    create_index_if_not_exists('idx_my_trials_direct_content_activity_user_id', 'direct_content_activity', ['user_id'], 'my_trials')

    # GIN index for action_metadata JSONB
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_my_trials_direct_content_activity_action_metadata_gin 
        ON my_trials.direct_content_activity USING GIN (action_metadata)
    """)


def downgrade() -> None:
    pass
