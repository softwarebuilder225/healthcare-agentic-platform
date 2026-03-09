"""My Trial Agents

Revision ID: f2baacb99586
Revises: abbfeaadfb67
Create Date: 2026-02-10 11:26:25.348711

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import ENUM
from common.utils.utils_alembic import create_table_safely, create_foreign_key_safely
from pgvector.sqlalchemy import Vector


# revision identifiers, used by Alembic.
revision: str = 'f2baacb99586'
down_revision: Union[str, None] = 'abbfeaadfb67'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create ENUM references for use in tables (enums already exist from schema file)
    conversation_status = ENUM('initializing', 'in_progress', 'active', 'closed', 'archived',
                               name='conversationstatus', schema='my_trials', create_type=False)
    knowledge_base_type = ENUM('research_agent', 'ctgov', 'data_hub',
                               name='knowledgebasetype', schema='my_trials', create_type=False)
    agent_type = ENUM('objectives_endpoints', 'study_design', 'eligibility_criteria', 'study_intervention', 
                      'schedule_activities', 'statistical_considerations',
                      'csr_synopsis', 'csr_introduction', 'csr_study_objectives', 'csr_investigational_plan', 
                      'csr_study_patients', 'csr_efficacy_evaluation', 'csr_safety_evaluation', 'csr_discussion_conclusions',
                      'knowledge_base', 'generate_protocol', 'general_assistance', 'conversation_summary',
                      name='agenttype', schema='my_trials', create_type=False)
    agent_job_type = ENUM('generate_new_doc', 'patch_existing_doc', 'section_generate',
                          name='agentjobtype', schema='my_trials', create_type=False)
    agent_job_status = ENUM('pending', 'planning', 'in_progress', 'reviewing', 'awaiting_user', 'completed', 'failed', 'cancelled',
                            name='agentjobstatus', schema='my_trials', create_type=False)
    agent_job_step_status = ENUM('pending', 'in_progress', 'completed', 'failed', 'skipped',
                                 name='agentjobstepstatus', schema='my_trials', create_type=False)
    agent_job_step_stage = ENUM('planning', 'section_generate', 'consistency_review', 'template_patch', 'finalize',
                                name='agentjobstepstage', schema='my_trials', create_type=False)

    # =============================================================================
    # Agent Models
    # =============================================================================
    
    create_table_safely('agent_model_list',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('model_name', sa.String(255), nullable=False),
        sa.Column('model_provider', sa.String(255), nullable=False),
        sa.Column('model_path', sa.String(512), nullable=False),
        sa.Column('max_tokens', sa.Integer(), nullable=True),
        sa.Column('max_output_tokens', sa.Integer(), nullable=True),
        sa.Column('supports_tools', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('supports_streaming', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('cost_per_input_token', sa.Float(), nullable=True),
        sa.Column('cost_per_output_token', sa.Float(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('config', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('model_name', 'model_provider', name='uq_agent_model_name_provider'),
    ],
        schema='my_trials'
    )

    create_table_safely('agent_master',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('agent_type', agent_type, nullable=False),
        sa.Column('agent_name', sa.String(255), nullable=False),
        sa.Column('agent_description', sa.Text(), nullable=True),
        sa.Column('default_system_prompt', sa.Text(), nullable=True),
        sa.Column('default_model_id', sa.BigInteger(), nullable=True),
        sa.Column('default_temperature', sa.Float(), nullable=True, server_default='0'),
        sa.Column('default_max_tokens', sa.Integer(), nullable=True, server_default='100000'),
        sa.Column('is_active', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('agent_config', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('agent_name', name='uq_agent_master'),
        sa.UniqueConstraint('agent_type', name='uq_agent_master_type'),
        sa.ForeignKeyConstraint(['default_model_id'], ['my_trials.agent_model_list.id'], ondelete='SET NULL'),
    ],
        schema='my_trials'
    )

    create_table_safely('section_agent_settings',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('deliverable_id', sa.BigInteger(), nullable=False),
        sa.Column('section_id', sa.BigInteger(), nullable=True),
        sa.Column('agent_master_id', sa.BigInteger(), nullable=False),
        sa.Column('instance_description', sa.Text(), nullable=True),
        sa.Column('system_prompt', sa.Text(), nullable=True),
        sa.Column('model_id', sa.BigInteger(), nullable=True),
        sa.Column('max_tokens', sa.Integer(), nullable=True),
        sa.Column('max_output_tokens', sa.Integer(), nullable=True),
        sa.Column('temperature', sa.Float(), nullable=True),
        sa.Column('instance_config', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('deliverable_id', 'section_id', name='uq_section_agent_settings'),
        sa.ForeignKeyConstraint(['deliverable_id'], ['my_trials.my_trial_deliverables.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['section_id'], ['my_trials.my_trial_sections.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['agent_master_id'], ['my_trials.agent_master.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['model_id'], ['my_trials.agent_model_list.id'], ondelete='SET NULL'),
    ],
        schema='my_trials'
    )

    # =============================================================================
    # Conversations
    # =============================================================================
    
    create_table_safely('conversations',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('deliverable_id', sa.BigInteger(), nullable=False),
        sa.Column('section_id', sa.BigInteger(), nullable=True),
        sa.Column('agent_settings_id', sa.BigInteger(), nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('title', sa.String(255), nullable=True),
        sa.Column('status', conversation_status, nullable=True, server_default='active'),
        sa.Column('max_context_length', sa.Integer(), nullable=True, server_default='100000'),
        sa.Column('temperature', sa.Float(), nullable=True, server_default='0'),
        sa.Column('message_count', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('total_tokens', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('last_summary_message_id', sa.BigInteger(), nullable=True),
        sa.Column('chat_metadata', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['deliverable_id'], ['my_trials.my_trial_deliverables.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['section_id'], ['my_trials.my_trial_sections.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['agent_settings_id'], ['my_trials.section_agent_settings.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.users.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

    create_table_safely('conversation_messages',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('conversation_id', sa.BigInteger(), nullable=False),
        sa.Column('role', sa.String(20), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('token_count', sa.Integer(), nullable=True),
        sa.Column('model_id', sa.BigInteger(), nullable=False),
        sa.Column('parent_message_id', sa.BigInteger(), nullable=True),
        sa.Column('is_current', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('is_edited', sa.Boolean(), nullable=True, server_default='false'),
        sa.Column('edit_history', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('additional_metadata', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['conversation_id'], ['my_trials.conversations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['model_id'], ['my_trials.agent_model_list.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['parent_message_id'], ['my_trials.conversation_messages.id'], ondelete='SET NULL'),
    ],
        schema='my_trials'
    )

    create_table_safely('conversation_summaries',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('conversation_id', sa.BigInteger(), nullable=False),
        sa.Column('summary_type', sa.String(50), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('key_topics', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('important_facts', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('user_preferences', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('start_message_id', sa.BigInteger(), nullable=False),
        sa.Column('end_message_id', sa.BigInteger(), nullable=False),
        sa.Column('message_count', sa.Integer(), nullable=False),
        sa.Column('token_count', sa.Integer(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=True, server_default='1'),
        sa.Column('additional_metadata', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['conversation_id'], ['my_trials.conversations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['start_message_id'], ['my_trials.conversation_messages.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['end_message_id'], ['my_trials.conversation_messages.id'], ondelete='SET NULL'),
    ],
        schema='my_trials'
    )

    # Add FK to conversations for last_summary_message_id (circular dependency handled after table creation)
    create_foreign_key_safely(
        'fk_conversations_last_summary_message_id',
        'conversations', 'conversation_summaries',
        ['last_summary_message_id'], ['id'],
        ondelete='SET NULL',
        source_schema='my_trials',
        referent_schema='my_trials'
    )

    create_table_safely('agent_states',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('section_id', sa.BigInteger(), nullable=True),
        sa.Column('conversation_id', sa.BigInteger(), nullable=True),
        sa.Column('gathered_information', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('completeness_score', sa.Integer(), nullable=True),
        sa.Column('missing_elements', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('conversation_summary', sa.Text(), nullable=True),
        sa.Column('ready_for_finalization', sa.Boolean(), nullable=True, server_default='false'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('section_id', 'conversation_id', name='uq_agent_state'),
        sa.ForeignKeyConstraint(['section_id'], ['my_trials.my_trial_sections.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['conversation_id'], ['my_trials.conversations.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

    # =============================================================================
    # Shared Conversations
    # =============================================================================
    
    create_table_safely('shared_conversations',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('deliverable_id', sa.BigInteger(), nullable=False),
        sa.Column('section_id', sa.BigInteger(), nullable=True),
        sa.Column('agent_settings_id', sa.BigInteger(), nullable=True),
        sa.Column('title', sa.String(255), nullable=True),
        sa.Column('status', conversation_status, nullable=True, server_default='active'),
        sa.Column('is_public', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('share_token', sa.String(255), nullable=True),
        sa.Column('max_context_length', sa.Integer(), nullable=True, server_default='100000'),
        sa.Column('temperature', sa.Float(), nullable=True, server_default='0'),
        sa.Column('message_count', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('total_tokens', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('last_summary_message_id', sa.BigInteger(), nullable=True),
        sa.Column('chat_metadata', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('share_token', name='uq_shared_conversation_share_token'),
        sa.ForeignKeyConstraint(['deliverable_id'], ['my_trials.my_trial_deliverables.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['section_id'], ['my_trials.my_trial_sections.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['agent_settings_id'], ['my_trials.section_agent_settings.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

    create_table_safely('shared_conversation_messages',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('conversation_id', sa.BigInteger(), nullable=False),
        sa.Column('role', sa.String(20), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('token_count', sa.Integer(), nullable=True),
        sa.Column('model_id', sa.BigInteger(), nullable=False),
        sa.Column('parent_message_id', sa.BigInteger(), nullable=True),
        sa.Column('is_current', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('is_edited', sa.Boolean(), nullable=True, server_default='false'),
        sa.Column('edit_history', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('additional_metadata', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['conversation_id'], ['my_trials.shared_conversations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['model_id'], ['my_trials.agent_model_list.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['parent_message_id'], ['my_trials.shared_conversation_messages.id'], ondelete='SET NULL'),
    ],
        schema='my_trials'
    )

    create_table_safely('shared_conversation_summaries',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('conversation_id', sa.BigInteger(), nullable=False),
        sa.Column('summary_type', sa.String(50), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('key_topics', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('important_facts', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('user_preferences', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('start_message_id', sa.BigInteger(), nullable=False),
        sa.Column('end_message_id', sa.BigInteger(), nullable=False),
        sa.Column('message_count', sa.Integer(), nullable=False),
        sa.Column('token_count', sa.Integer(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=True, server_default='1'),
        sa.Column('additional_metadata', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['conversation_id'], ['my_trials.shared_conversations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['start_message_id'], ['my_trials.shared_conversation_messages.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['end_message_id'], ['my_trials.shared_conversation_messages.id'], ondelete='SET NULL'),
    ],
        schema='my_trials'
    )

    # Add FK to shared_conversations for last_summary_message_id (circular dependency handled after table creation)
    create_foreign_key_safely(
        'fk_shared_conversations_last_summary_message_id',
        'shared_conversations', 'shared_conversation_summaries',
        ['last_summary_message_id'], ['id'],
        ondelete='SET NULL',
        source_schema='my_trials',
        referent_schema='my_trials'
    )

    # =============================================================================
    # Knowledge Base
    # =============================================================================
    
    # CTGov Content Tables
    # TODO: Add FK to ctgov.studies.nct_id once ctgov schema is migrated to portal DB
    create_table_safely('ctgov_content',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('nct_id', sa.String(50), nullable=False),
        sa.Column('source_content_hash', sa.String(64), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('summary', sa.Text(), nullable=True),
        sa.Column('title', sa.String(512), nullable=True),
        sa.Column('trial_title', sa.String(1024), nullable=True),
        sa.Column('additional_metadata', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('nct_id', name='uq_ctgov_content_nct_id'),
        sa.UniqueConstraint('source_content_hash', name='uq_ctgov_content_hash'),
    ],
        schema='my_trials'
    )

    create_table_safely('ctgov_content_embeddings',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('ctgov_content_id', sa.BigInteger(), nullable=False),
        sa.Column('embedding_type', sa.String(50), nullable=False, server_default='summary'),
        sa.Column('chunk_index', sa.Integer(), nullable=True),
        sa.Column('text_content', sa.Text(), nullable=False),
        sa.Column('content_token_length', sa.Integer(), nullable=True),
        sa.Column('embedding', Vector(1024), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['ctgov_content_id'], ['my_trials.ctgov_content.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

    create_table_safely('kb_research_agent',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('source_id_hash', sa.String(255), nullable=False),
        sa.Column('source_url', sa.Text(), nullable=False),
        sa.Column('source_content_hash', sa.String(64), nullable=False),
        sa.Column('content', sa.Text(), nullable=True),
        sa.Column('summary', sa.Text(), nullable=True),
        sa.Column('title', sa.String(512), nullable=True),
        sa.Column('s3_key', sa.Text(), nullable=True),
        sa.Column('additional_metadata', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('source_content_hash', name='uq_kb_research_agent_hash'),
    ],
        schema='my_trials'
    )

    create_table_safely('kb_research_agent_embeddings',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('kb_research_agent_id', sa.BigInteger(), nullable=False),
        sa.Column('embedding_type', sa.String(50), nullable=False, server_default='summary'),
        sa.Column('chunk_index', sa.Integer(), nullable=True),
        sa.Column('text_content', sa.Text(), nullable=False),
        sa.Column('content_token_length', sa.Integer(), nullable=True),
        sa.Column('embedding', Vector(1024), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['kb_research_agent_id'], ['my_trials.kb_research_agent.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

    # Main Knowledge Base table - stores deduplicated content
    create_table_safely('knowledge_base',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('content_hash', sa.String(64), nullable=False),
        sa.Column('content', sa.Text(), nullable=True),
        sa.Column('summary', sa.Text(), nullable=True),
        sa.Column('title', sa.String(512), nullable=False),
        sa.Column('url', sa.Text(), nullable=True),
        sa.Column('nct_id', sa.String(50), nullable=True),
        sa.Column('file_name', sa.String(512), nullable=True),
        sa.Column('additional_metadata', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('content_hash', name='uq_kb_content_hash'),
    ],
        schema='my_trials'
    )

    # Knowledge Base embeddings
    create_table_safely('knowledge_base_embeddings',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('knowledge_base_id', sa.BigInteger(), nullable=False),
        sa.Column('embedding_type', sa.String(50), nullable=False, server_default='summary'),
        sa.Column('chunk_index', sa.Integer(), nullable=True),
        sa.Column('text_content', sa.Text(), nullable=False),
        sa.Column('content_token_length', sa.Integer(), nullable=True),
        sa.Column('embedding', Vector(1024), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['knowledge_base_id'], ['my_trials.knowledge_base.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

    # Knowledge Base source tracking
    create_table_safely('knowledge_base_sources',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('knowledge_base_id', sa.BigInteger(), nullable=False),
        sa.Column('source_type', knowledge_base_type, nullable=False),
        sa.Column('source_data_hub_id', sa.BigInteger(), nullable=True),
        sa.Column('source_ctgov_content_id', sa.BigInteger(), nullable=True),
        sa.Column('source_research_agent_id', sa.BigInteger(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('knowledge_base_id', 'source_type', 'source_data_hub_id', 'source_ctgov_content_id', 'source_research_agent_id', name='uq_kb_source'),
        sa.ForeignKeyConstraint(['knowledge_base_id'], ['my_trials.knowledge_base.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['source_data_hub_id'], ['my_trials.my_trial_data_hub.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['source_ctgov_content_id'], ['my_trials.ctgov_content.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['source_research_agent_id'], ['my_trials.kb_research_agent.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

    # Knowledge Base associations - junction table for hierarchy associations
    create_table_safely('knowledge_base_associations',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('knowledge_base_id', sa.BigInteger(), nullable=False),
        sa.Column('trial_id', sa.BigInteger(), nullable=False),
        sa.Column('module_id', sa.BigInteger(), nullable=True),
        sa.Column('deliverable_id', sa.BigInteger(), nullable=True),
        sa.Column('section_id', sa.BigInteger(), nullable=True),
        sa.Column('tags', postgresql.ARRAY(sa.String()), server_default='{}', nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('knowledge_base_id', 'trial_id', 'module_id', 'deliverable_id', 'section_id', name='uq_kb_assoc_hierarchy'),
        sa.ForeignKeyConstraint(['knowledge_base_id'], ['my_trials.knowledge_base.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['trial_id'], ['my_trials.my_trials.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['module_id'], ['my_trials.my_trial_modules.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['deliverable_id'], ['my_trials.my_trial_deliverables.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['section_id'], ['my_trials.my_trial_sections.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

    # Research agent results tracking
    create_table_safely('kb_research_agent_results',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('conversation_id', sa.BigInteger(), nullable=False),
        sa.Column('title', sa.String(512), nullable=False),
        sa.Column('url', sa.Text(), nullable=False),
        sa.Column('snippet', sa.Text(), nullable=True),
        sa.Column('date', sa.String(50), nullable=True),
        sa.Column('in_kb', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('kb_research_agent_id', sa.BigInteger(), nullable=True),
        sa.Column('knowledge_base_id', sa.BigInteger(), nullable=True),
        sa.Column('search_query', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('conversation_id', 'url', name='uq_kb_research_agent_results'),
        sa.ForeignKeyConstraint(['conversation_id'], ['my_trials.conversations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['kb_research_agent_id'], ['my_trials.kb_research_agent.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['knowledge_base_id'], ['my_trials.knowledge_base.id'], ondelete='SET NULL'),
    ],
        schema='my_trials'
    )

    # =============================================================================
    # Agent Jobs (generic platform tables for all generation workflows)
    # =============================================================================

    create_table_safely('agent_jobs',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('deliverable_id', sa.BigInteger(), nullable=False),
        sa.Column('conversation_id', sa.BigInteger(), nullable=True),
        sa.Column('job_type', agent_job_type, nullable=False),
        sa.Column('status', agent_job_status, nullable=False, server_default='pending'),
        sa.Column('current_stage', agent_job_step_stage, nullable=True),
        sa.Column('total_steps', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('completed_steps', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('plan', postgresql.JSONB(), server_default='[]', nullable=True),
        sa.Column('result', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('checkpoint_data', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['deliverable_id'], ['my_trials.my_trial_deliverables.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['conversation_id'], ['my_trials.conversations.id'], ondelete='SET NULL'),
    ],
        schema='my_trials'
    )

    create_table_safely('agent_job_steps',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('job_id', sa.BigInteger(), nullable=False),
        sa.Column('stage', agent_job_step_stage, nullable=False),
        sa.Column('step_name', sa.String(255), nullable=False),
        sa.Column('step_index', sa.Integer(), nullable=False),
        sa.Column('status', agent_job_step_status, nullable=False, server_default='pending'),
        sa.Column('input_data', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('output_data', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('thinking_steps', postgresql.JSONB(), server_default='[]', nullable=True),
        sa.Column('tool_calls', postgresql.JSONB(), server_default='[]', nullable=True),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['job_id'], ['my_trials.agent_jobs.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

    # Add thinking_steps to conversation_messages
    op.add_column(
        'conversation_messages',
        sa.Column('thinking_steps', postgresql.JSONB(), server_default='[]', nullable=True),
        schema='my_trials'
    )



def downgrade() -> None:
    # Drop tables in reverse dependency order
    op.drop_table('agent_job_steps', schema='my_trials')
    op.drop_table('agent_jobs', schema='my_trials')
    op.drop_column('conversation_messages', 'thinking_steps', schema='my_trials')
    op.drop_table('kb_research_agent_results', schema='my_trials')
    op.drop_table('knowledge_base', schema='my_trials')
    op.drop_table('kb_research_agent_embeddings', schema='my_trials')
    op.drop_table('kb_research_agent', schema='my_trials')
    op.drop_table('ctgov_content_embeddings', schema='my_trials')
    op.drop_table('ctgov_content', schema='my_trials')
    
    # Drop FK constraint before dropping tables (circular dependency)
    op.execute('ALTER TABLE my_trials.shared_conversations DROP CONSTRAINT IF EXISTS fk_shared_conversations_last_summary_message_id')
    op.drop_table('shared_conversation_summaries', schema='my_trials')
    op.drop_table('shared_conversation_messages', schema='my_trials')
    op.drop_table('shared_conversations', schema='my_trials')
    
    op.drop_table('agent_states', schema='my_trials')
    
    # Drop FK constraint before dropping tables (circular dependency)
    op.execute('ALTER TABLE my_trials.conversations DROP CONSTRAINT IF EXISTS fk_conversations_last_summary_message_id')
    op.drop_table('conversation_summaries', schema='my_trials')
    op.drop_table('conversation_messages', schema='my_trials')
    op.drop_table('conversations', schema='my_trials')
    
    op.drop_table('section_agent_settings', schema='my_trials')
    op.drop_table('agent_master', schema='my_trials')
    op.drop_table('agent_model_list', schema='my_trials')
