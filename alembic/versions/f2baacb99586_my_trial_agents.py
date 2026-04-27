"""My Trial Agents — Orchestrator + Tool Library Architecture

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
    # ENUM references (already created in 92ade6a3a1aa_enums.py)
    conversation_status = ENUM('initializing', 'in_progress', 'active', 'closed', 'archived',
                               name='conversationstatus', schema='my_trials', create_type=False)
    knowledge_base_type = ENUM('research_agent', 'ctgov', 'data_hub',
                               name='knowledgebasetype', schema='my_trials', create_type=False)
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
        sa.Column('model_id', sa.String(100), nullable=False),          # PK — stable ref key e.g. 'claude_sonnet_4_6_aws'
        sa.Column('model_name', sa.String(255), nullable=False),
        sa.Column('model_provider', sa.String(255), nullable=False),
        sa.Column('model_path', sa.String(512), nullable=False),
        sa.Column('max_tokens', sa.Integer(), nullable=True),
        sa.Column('max_output_tokens', sa.Integer(), nullable=True),
        sa.Column('supports_tools', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('supports_streaming', sa.Boolean(), nullable=True, server_default='true'),
        sa.Column('cost_per_input_token', sa.Float(), nullable=True),
        sa.Column('cost_per_output_token', sa.Float(), nullable=True),
        sa.Column('config', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('model_id'),
    ],
        schema='my_trials'
    )

    # agent_master: String PK (agent_type), no surrogate BigInteger id, no Postgres Enum.
    # Add new agent types with a single INSERT — zero migrations required.
    create_table_safely('agent_master',
    [
        sa.Column('agent_id', sa.String(100), nullable=False),          # PK e.g. 'protocol_orchestrator'
        sa.Column('agent_name', sa.String(255), nullable=False),
        sa.Column('agent_description', sa.Text(), nullable=True),
        sa.Column('agent_category', sa.String(50), nullable=False),      # 'orchestrator' | 'utility'
        sa.Column('default_system_prompt', sa.Text(), nullable=True),
        sa.Column('default_model_id', sa.String(100), nullable=True),
        sa.Column('default_temperature', sa.Float(), nullable=True, server_default='0'),
        sa.Column('default_max_tokens', sa.Integer(), nullable=True, server_default='100000'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('agent_id'),
        sa.UniqueConstraint('agent_name', name='uq_agent_master_name'),
        sa.ForeignKeyConstraint(['default_model_id'], ['my_trials.agent_model_list.model_id'], ondelete='SET NULL'),
    ],
        schema='my_trials'
    )

    # agent_master_tool: all tools and specialists — String PK, no surrogate id.
    # Specialists have system_prompt set; function tools have system_prompt=null.
    create_table_safely('agent_master_tool',
    [
        sa.Column('tool_id', sa.String(100), nullable=False),           # PK e.g. 'objectives_specialist', 'kb_search'
        sa.Column('display_name', sa.String(255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('tool_category', sa.String(50), nullable=False),       # 'specialist' | 'function'
        sa.Column('tool_scope', sa.String(50), nullable=False),          # 'common' | 'protocol' | 'csr' | 'site_selection'
        sa.Column('system_prompt', sa.Text(), nullable=True),            # populated for specialists only
        sa.Column('model_id', sa.String(100), nullable=True),
        sa.Column('temperature', sa.Float(), nullable=True, server_default='0'),
        sa.Column('tool_config', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('sequence_order', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('tool_id'),
        sa.ForeignKeyConstraint(['model_id'], ['my_trials.agent_model_list.model_id'], ondelete='SET NULL'),
    ],
        schema='my_trials'
    )

    # agent_available_tools: universal capability association (agent→tool AND agent→agent).
    # target_type discriminates: 'tool' → tool_id set, 'agent' → target_agent_id set.
    # Surrogate PK (id) since the composite key varies by target_type.
    create_table_safely('agent_available_tools',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('agent_id', sa.String(100), nullable=False),
        sa.Column('target_type', sa.String(20), nullable=False, server_default='tool'),  # 'tool' | 'agent'
        sa.Column('tool_id', sa.String(100), nullable=True),
        sa.Column('target_agent_id', sa.String(100), nullable=True),
        sa.Column('sequence_order', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('delegation_config', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['agent_id'], ['my_trials.agent_master.agent_id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['tool_id'], ['my_trials.agent_master_tool.tool_id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['target_agent_id'], ['my_trials.agent_master.agent_id'], ondelete='CASCADE'),
        sa.CheckConstraint(
            "(target_type = 'tool' AND tool_id IS NOT NULL AND target_agent_id IS NULL) OR "
            "(target_type = 'agent' AND target_agent_id IS NOT NULL AND tool_id IS NULL)",
            name='chk_agent_available_tools_target_type',
        ),
        sa.UniqueConstraint('agent_id', 'tool_id', name='uix_agent_tool'),
        sa.UniqueConstraint('agent_id', 'target_agent_id', name='uix_agent_agent'),
    ],
        schema='my_trials'
    )

    # agent_scratchpad: shared working memory for agents within a conversation or job.
    # Write-through: Redis (fast reads, 4h TTL) + DB (durability).
    create_table_safely('agent_scratchpad',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('scope_type', sa.String(20), nullable=False),             # 'conversation' | 'job'
        sa.Column('scope_id', sa.BigInteger(), nullable=False),
        sa.Column('key', sa.String(255), nullable=False),
        sa.Column('value', postgresql.JSONB(), nullable=False),
        sa.Column('written_by', sa.String(100), nullable=False),            # agent_id that wrote this
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('scope_type', 'scope_id', 'key', name='uq_scratchpad_entry'),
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
        sa.Column('agent_id', sa.String(100), nullable=True),            # FK to agent_master; denormalized at creation
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('title', sa.String(255), nullable=True),
        sa.Column('status', conversation_status, nullable=True, server_default='active'),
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
        sa.ForeignKeyConstraint(['agent_id'], ['my_trials.agent_master.agent_id'], ondelete='SET NULL'),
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
        sa.Column('model_id', sa.String(100), nullable=False),
        sa.Column('message_type', sa.String(50), nullable=False, server_default='agent_final'),
        sa.Column('sequence_order', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('turn_group_id', sa.String(36), nullable=True),
        sa.Column('tool_name', sa.String(100), nullable=True),
        sa.Column('additional_metadata', postgresql.JSONB(), server_default='{}', nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['conversation_id'], ['my_trials.conversations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['model_id'], ['my_trials.agent_model_list.model_id'], ondelete='SET NULL'),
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

    # =============================================================================
    # Knowledge Base
    # =============================================================================

    create_table_safely('ctgov_content',
    [
        sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column('nct_id', sa.String(50), nullable=False),
        sa.Column('source_content_hash', sa.String(64), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('summary', sa.Text(), nullable=True),
        sa.Column('title', sa.String(512), nullable=True),
        sa.Column('trial_title', sa.String(1024), nullable=True),
        sa.Column('completion_year', sa.Integer(), nullable=True),
        sa.Column('overall_status', sa.String(50), nullable=True),
        sa.Column('study_type', sa.String(50), nullable=True),
        sa.Column('phase_normalized', sa.String(50), nullable=True),
        sa.Column('has_results', sa.Boolean(), nullable=True, server_default='false'),
        sa.Column('primary_purpose', sa.String(50), nullable=True),
        sa.Column('mesh_conditions', postgresql.ARRAY(sa.String()), nullable=True),
        sa.Column('intervention_types', postgresql.ARRAY(sa.String()), nullable=True),
        sa.Column('sponsor_name', sa.String(255), nullable=True),
        sa.Column('sponsor_class', sa.String(50), nullable=True),
        sa.Column('countries', postgresql.ARRAY(sa.String()), nullable=True),
        sa.Column('is_pivotal', sa.Boolean(), nullable=True, server_default='false'),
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
        sa.Column('chunk_type', sa.String(50), nullable=False),
        sa.Column('chunk_index', sa.Integer(), nullable=True),
        sa.Column('text_content', sa.Text(), nullable=False),
        sa.Column('content_hash', sa.String(64), nullable=True),
        sa.Column('content_token_length', sa.Integer(), nullable=True),
        sa.Column('embedding_model', sa.String(100), nullable=True),
        sa.Column('embedding_dim', sa.Integer(), nullable=True),
        sa.Column('embedding', Vector(1536), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_by', sa.BigInteger(), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_by', sa.BigInteger(), nullable=True),
    ],
    [
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('ctgov_content_id', 'chunk_type', name='uq_ctgov_content_embeddings_chunk'),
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
        sa.ForeignKeyConstraint(['knowledge_base_id'], ['my_trials.knowledge_base.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['source_data_hub_id'], ['my_trials.my_trial_data_hub.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['source_ctgov_content_id'], ['my_trials.ctgov_content.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['source_research_agent_id'], ['my_trials.kb_research_agent.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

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
        sa.ForeignKeyConstraint(['knowledge_base_id'], ['my_trials.knowledge_base.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['trial_id'], ['my_trials.my_trials.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['module_id'], ['my_trials.my_trial_modules.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['deliverable_id'], ['my_trials.my_trial_deliverables.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['section_id'], ['my_trials.my_trial_sections.id'], ondelete='CASCADE'),
    ],
        schema='my_trials'
    )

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
    # Agent Jobs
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
        sa.Column('plan', postgresql.JSONB(), server_default='{}', nullable=True),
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


def downgrade() -> None:
    op.drop_table('agent_job_steps', schema='my_trials')
    op.drop_table('agent_jobs', schema='my_trials')
    op.drop_table('kb_research_agent_results', schema='my_trials')
    op.drop_table('knowledge_base_associations', schema='my_trials')
    op.drop_table('knowledge_base_sources', schema='my_trials')
    op.drop_table('knowledge_base_embeddings', schema='my_trials')
    op.drop_table('knowledge_base', schema='my_trials')
    op.drop_table('kb_research_agent_embeddings', schema='my_trials')
    op.drop_table('kb_research_agent', schema='my_trials')
    op.drop_table('ctgov_content_embeddings', schema='my_trials')
    op.drop_table('ctgov_content', schema='my_trials')
    op.execute('ALTER TABLE my_trials.conversations DROP CONSTRAINT IF EXISTS fk_conversations_last_summary_message_id')
    op.drop_table('conversation_summaries', schema='my_trials')
    op.drop_table('conversation_messages', schema='my_trials')
    op.drop_table('conversations', schema='my_trials')
    op.drop_table('agent_available_tools', schema='my_trials')
    op.drop_table('agent_master_tool', schema='my_trials')
    op.drop_table('agent_master', schema='my_trials')
    op.drop_table('agent_model_list', schema='my_trials')
