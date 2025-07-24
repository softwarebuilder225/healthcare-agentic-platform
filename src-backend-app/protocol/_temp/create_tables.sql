-- Drop existing tables and enums (in reverse dependency order)
DROP TABLE IF EXISTS protocol.agent_states CASCADE;
DROP TABLE IF EXISTS protocol.agent_runs CASCADE;
DROP TABLE IF EXISTS protocol.conversation_summaries CASCADE;
DROP TABLE IF EXISTS protocol.conversation_messages CASCADE;
DROP TABLE IF EXISTS protocol.conversations CASCADE;
DROP TABLE IF EXISTS protocol.agent_model_list CASCADE;
DROP TABLE IF EXISTS protocol.protocol_sections_info CASCADE;
DROP TABLE IF EXISTS protocol.protocol_sections CASCADE;

-- Drop existing enums
DROP TYPE IF EXISTS protocol.sectiontype CASCADE;
DROP TYPE IF EXISTS protocol.conversationstatus CASCADE;
DROP TYPE IF EXISTS protocol.sectionstatus CASCADE;

-- Create schema if it doesn't exist
CREATE SCHEMA IF NOT EXISTS protocol;

-- Create custom types/enums
CREATE TYPE protocol.conversationstatus AS ENUM (
    'active',
    'draft_ready',
    'pending_approval',
    'approved',
    'rejected'
);

CREATE TYPE protocol.sectiontype AS ENUM (
    'objectives_endpoints',
    'study_design',
    'eligibility_criteria',
    'study_intervention',
    'schedule_activities',
    'statistical_considerations'
);

CREATE TYPE protocol.sectionstatus AS ENUM (
    'not_started',
    'draft',
    'in_review',
    'revision_requested',
    'approved',
    'locked'
);

-- Create conversations table
CREATE TABLE IF NOT EXISTS protocol.conversations (
    id BIGSERIAL PRIMARY KEY,
    protocol_id BIGINT NOT NULL,
    section_type protocol.sectiontype NOT NULL,
    title VARCHAR(255),
    status protocol.conversationstatus DEFAULT 'active',
    max_context_length INTEGER DEFAULT 100000,
    temperature FLOAT DEFAULT 0,
    message_count INTEGER DEFAULT 0,
    total_tokens INTEGER DEFAULT 0,
    last_summary_message_id BIGINT,
    chat_metadata JSONB DEFAULT '{}',

    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    created_by BIGINT,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_by BIGINT
    
    -- -- Foreign key constraint (assuming protocols table exists)
    -- CONSTRAINT fk_conversations_protocol_id 
    --     FOREIGN KEY (protocol_id) REFERENCES protocols(id)
);

-- Create conversation_messages table
CREATE TABLE IF NOT EXISTS protocol.conversation_messages (
    id BIGSERIAL PRIMARY KEY,
    conversation_id BIGINT NOT NULL REFERENCES protocol.conversations(id) ON DELETE CASCADE,
    role VARCHAR(20) NOT NULL,
    content TEXT NOT NULL,
    token_count INTEGER,
    model_id BIGINT NOT NULL,
    parent_message_id BIGINT,
    is_current BOOLEAN DEFAULT TRUE,
    is_edited BOOLEAN DEFAULT FALSE,
    edit_history JSONB DEFAULT '[]',
    additional_metadata JSONB DEFAULT '{}',

    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    created_by BIGINT,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_by BIGINT
);

-- Create conversation_summaries table
CREATE TABLE IF NOT EXISTS protocol.conversation_summaries (
    id BIGSERIAL PRIMARY KEY,
    conversation_id BIGINT NOT NULL REFERENCES protocol.conversations(id) ON DELETE CASCADE,
    summary_type VARCHAR(50) NOT NULL,
    content TEXT NOT NULL,
    key_topics JSONB DEFAULT '[]',
    important_facts JSONB DEFAULT '[]',
    user_preferences JSONB DEFAULT '{}',
    start_message_id BIGINT NOT NULL REFERENCES protocol.conversation_messages(id),
    end_message_id BIGINT NOT NULL REFERENCES protocol.conversation_messages(id),
    message_count INTEGER NOT NULL,
    token_count INTEGER NOT NULL,
    version INTEGER DEFAULT 1,
    additional_metadata JSONB DEFAULT '{}',

    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    created_by BIGINT,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_by BIGINT
);

-- Create agent_runs table
CREATE TABLE IF NOT EXISTS protocol.agent_runs (
    id BIGSERIAL PRIMARY KEY,
    conversation_id BIGINT NOT NULL REFERENCES protocol.conversations(id) ON DELETE CASCADE,
    agent_type VARCHAR(100) NOT NULL,
    user_input TEXT NOT NULL,
    agent_response JSONB NOT NULL,
    tool_calls JSONB,
    knowledge_items_used JSONB,
    execution_time_ms INTEGER,

    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    created_by BIGINT,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_by BIGINT
);

-- Create agent_states table
CREATE TABLE IF NOT EXISTS protocol.agent_states (
    id BIGSERIAL PRIMARY KEY,
    conversation_id BIGINT NOT NULL REFERENCES protocol.conversations(id) ON DELETE CASCADE,
    section_type protocol.sectiontype NOT NULL,
    gathered_information JSONB,
    completeness_score INTEGER,
    missing_elements JSONB,
    ready_for_finalization BOOLEAN DEFAULT FALSE,

    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    created_by BIGINT,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_by BIGINT
);

-- Create protocol_sections table
CREATE TABLE IF NOT EXISTS protocol.protocol_sections (
    id BIGSERIAL PRIMARY KEY,
    protocol_id BIGINT NOT NULL REFERENCES protocol.my_protocols(id) ON DELETE CASCADE,
    section_type protocol.sectiontype NOT NULL,
    section_number VARCHAR(50) NOT NULL,
    title VARCHAR(255) NOT NULL,
    status protocol.sectionstatus NOT NULL DEFAULT 'not_started',
    tags TEXT[] DEFAULT '{}',
    notes TEXT,

    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    created_by BIGINT,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_by BIGINT,

    -- Add unique constraint
    CONSTRAINT uq_protocol_section UNIQUE (protocol_id, section_type, section_number)
    
    -- Foreign key constraint (uncomment when my_protocols table exists)
    -- CONSTRAINT fk_protocol_sections_protocol_id 
    --     FOREIGN KEY (protocol_id) REFERENCES protocol.my_protocols(id) ON DELETE CASCADE
);

-- Create protocol_sections_info table
CREATE TABLE IF NOT EXISTS protocol.protocol_sections_info (
    id BIGSERIAL PRIMARY KEY,
    protocol_id BIGINT NOT NULL REFERENCES protocol.my_protocols(id) ON DELETE CASCADE,
    section_id BIGINT NOT NULL REFERENCES protocol.protocol_sections(id) ON DELETE CASCADE,
    info_type VARCHAR(50) NOT NULL,
    info_content TEXT,
    info_metadata JSONB,

    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    created_by BIGINT,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_by BIGINT

    -- Foreign key constraints (uncomment when referenced tables exist)
    -- CONSTRAINT fk_protocol_sections_info_protocol_id 
    --     FOREIGN KEY (protocol_id) REFERENCES protocol.my_protocols(id),
    -- CONSTRAINT fk_protocol_sections_info_section_id 
    --     FOREIGN KEY (section_id) REFERENCES protocol.protocol_sections(id)
);

-- Add foreign key constraint for last_summary_message_id after conversation_summaries table is created
ALTER TABLE protocol.conversations 
ADD CONSTRAINT fk_conversations_last_summary_message_id 
FOREIGN KEY (last_summary_message_id) REFERENCES protocol.conversation_summaries(id);

-- Add foreign key constraint for parent_message_id (self-referencing)
ALTER TABLE protocol.conversation_messages 
ADD CONSTRAINT fk_conversation_messages_parent_message_id 
FOREIGN KEY (parent_message_id) REFERENCES protocol.conversation_messages(id);