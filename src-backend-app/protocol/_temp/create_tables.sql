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

-- Create conversations table
CREATE TABLE IF NOT EXISTS protocol.conversations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    protocol_id VARCHAR(16) NOT NULL,
    section_type protocol.sectiontype NOT NULL,
    title VARCHAR(255),
    status protocol.conversationstatus DEFAULT 'active',
    max_context_length INTEGER DEFAULT 100000,
    temperature FLOAT DEFAULT 0,
    message_count INTEGER DEFAULT 0,
    total_tokens INTEGER DEFAULT 0,
    last_summary_message_id UUID,
    summary_version INTEGER DEFAULT 0,
    chat_metadata JSONB DEFAULT '[]',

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
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL REFERENCES protocol.conversations(id) ON DELETE CASCADE,
    role VARCHAR(20) NOT NULL,
    content TEXT NOT NULL,
    token_count INTEGER,
    model_id UUID,
    parent_message_id UUID,
    is_current BOOLEAN DEFAULT TRUE,
    is_edited BOOLEAN DEFAULT FALSE,
    edit_history JSONB DEFAULT '[]',
    additional_metadata JSONB DEFAULT '[]',

    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    created_by BIGINT,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_by BIGINT

);

-- Create conversation_summaries table
CREATE TABLE IF NOT EXISTS protocol.conversation_summaries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL REFERENCES protocol.conversations(id) ON DELETE CASCADE,
    summary_type VARCHAR(50) NOT NULL,
    content TEXT NOT NULL,
    key_topics JSONB DEFAULT '[]',
    important_facts JSONB DEFAULT '[]',
    user_preferences JSONB DEFAULT '[]',
    start_message_id UUID NOT NULL,
    end_message_id UUID NOT NULL,
    message_count INTEGER NOT NULL,
    token_count INTEGER NOT NULL,
    version INTEGER DEFAULT 1,
    additional_metadata JSONB DEFAULT '[]',

    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    created_by BIGINT,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_by BIGINT
);


-- Create agent_runs table
CREATE TABLE IF NOT EXISTS protocol.agent_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL REFERENCES protocol.conversations(id) ON DELETE CASCADE,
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
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL REFERENCES protocol.conversations(id) ON DELETE CASCADE,
    section_type protocol.sectiontype NOT NULL,
    gathered_information JSONB,
    completeness_score INTEGER,
    missing_elements JSONB,
    last_updated TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    ready_for_finalization BOOLEAN DEFAULT FALSE,

    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    created_by BIGINT,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_by BIGINT
);