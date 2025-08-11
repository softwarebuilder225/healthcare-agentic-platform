-- Drop existing tables and enums (in reverse dependency order)
-- Drop tables first (in dependency order - child tables first)
DROP TABLE IF EXISTS protocol.protocol_team_members CASCADE;
DROP TABLE IF EXISTS protocol.section_event_logs CASCADE;
DROP TABLE IF EXISTS protocol.section_content_comments CASCADE;
DROP TABLE IF EXISTS protocol.section_content_versions CASCADE;
DROP TABLE IF EXISTS protocol.workflow_stage_instances CASCADE;
DROP TABLE IF EXISTS protocol.workflow_stages CASCADE;
DROP TABLE IF EXISTS protocol.workflow_definitions CASCADE;
DROP TABLE IF EXISTS protocol.agent_states CASCADE;
DROP TABLE IF EXISTS protocol.agent_runs CASCADE;
DROP TABLE IF EXISTS protocol.conversation_summaries CASCADE;
DROP TABLE IF EXISTS protocol.conversation_messages CASCADE;
DROP TABLE IF EXISTS protocol.conversations CASCADE;
DROP TABLE IF EXISTS protocol.agent_model_list CASCADE;
DROP TABLE IF EXISTS protocol.section_info CASCADE;
DROP TABLE IF EXISTS protocol.section_list CASCADE;

-- Drop existing enums
DROP TYPE IF EXISTS protocol.protocolrole CASCADE;
DROP TYPE IF EXISTS protocol.commenttype CASCADE;
DROP TYPE IF EXISTS protocol.contentlockstatus CASCADE;
DROP TYPE IF EXISTS protocol.workflowaction CASCADE;
DROP TYPE IF EXISTS protocol.workflowstatus CASCADE;
DROP TYPE IF EXISTS protocol.workflowstagetype CASCADE;
DROP TYPE IF EXISTS protocol.workflowtype CASCADE;
DROP TYPE IF EXISTS protocol.contentversionstatus CASCADE;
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
    user_id BIGINT NOT NULL,
    protocol_id BIGINT NOT NULL,
    section_id BIGINT NOT NULL,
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
    section_id BIGINT NOT NULL,
    gathered_information JSONB,
    completeness_score INTEGER,
    missing_elements JSONB,
    ready_for_finalization BOOLEAN DEFAULT FALSE,

    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    created_by BIGINT,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_by BIGINT
);

-- Create section_list table
CREATE TABLE IF NOT EXISTS protocol.section_list (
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
    -- CONSTRAINT fk_section_list_protocol_id 
    --     FOREIGN KEY (protocol_id) REFERENCES protocol.my_protocols(id) ON DELETE CASCADE
);

-- Create section_info table
CREATE TABLE IF NOT EXISTS protocol.section_info (
    id BIGSERIAL PRIMARY KEY,
    protocol_id BIGINT NOT NULL REFERENCES protocol.my_protocols(id) ON DELETE CASCADE,
    section_id BIGINT NOT NULL REFERENCES protocol.section_list(id) ON DELETE CASCADE,
    info_type VARCHAR(50) NOT NULL,
    info_content TEXT,
    info_metadata JSONB,

    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    created_by BIGINT,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_by BIGINT

    -- Foreign key constraints (uncomment when referenced tables exist)
    -- CONSTRAINT fk_section_info_protocol_id 
    --     FOREIGN KEY (protocol_id) REFERENCES protocol.my_protocols(id),
    -- CONSTRAINT fk_section_info_section_id 
    --     FOREIGN KEY (section_id) REFERENCES protocol.section_list(id)
);

-- Add foreign key constraint for last_summary_message_id after conversation_summaries table is created
ALTER TABLE protocol.conversations 
ADD CONSTRAINT fk_conversations_last_summary_message_id 
FOREIGN KEY (last_summary_message_id) REFERENCES protocol.conversation_summaries(id);

-- Add foreign key constraint for parent_message_id (self-referencing)
ALTER TABLE protocol.conversation_messages 
ADD CONSTRAINT fk_conversation_messages_parent_message_id 
FOREIGN KEY (parent_message_id) REFERENCES protocol.conversation_messages(id);




--------------------------------------
--Approval Workflow Tables
--------------------------------------
-- Create enum types based on the approval workflow system
CREATE TYPE protocol.contentversionstatus AS ENUM (
    'draft',
    'ai_generated',
    'submitted',
    'in_review',
    'approved',
    'rejected',
    'superseded'
);

CREATE TYPE protocol.workflowtype AS ENUM (
    'section_approval',
    'protocol_approval'
);

CREATE TYPE protocol.workflowstagetype AS ENUM (
    'initial_submit',
    'review',
    'approve'
);

CREATE TYPE protocol.workflowstatus AS ENUM (
    'not_started',
    'in_progress',
    'pending_review',
    'under_review',
    'pending_approval',
    'approved',
    'rejected',
    'completed'
);

CREATE TYPE protocol.workflowaction AS ENUM (
    'submit_for_review',
    'submit_for_approval',
    'request_changes',
    'reject',
    'approve'
);

CREATE TYPE protocol.contentlockstatus AS ENUM (
    'unlocked',
    'locked',
    'system_locked'
);

CREATE TYPE protocol.commenttype AS ENUM (
    'general',
    'suggestion',
    'required_change',
    'approval_note'
);

CREATE TYPE protocol.protocolrole AS ENUM (
    'admin',
    'editor',
    'viewer'
);

-- Master Workflow Definition Tables
CREATE TABLE IF NOT EXISTS protocol.workflow_definitions (
    id BIGSERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    description TEXT,
    workflow_type protocol.workflowtype NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    is_default BOOLEAN DEFAULT FALSE,
    stages_config JSONB,

    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    created_by BIGINT,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_by BIGINT
);

CREATE TABLE IF NOT EXISTS protocol.workflow_stages (
    id BIGSERIAL PRIMARY KEY,
    workflow_definition_id BIGINT NOT NULL REFERENCES protocol.workflow_definitions(id) ON DELETE CASCADE,
    stage_name VARCHAR(100) NOT NULL,
    stage_type protocol.workflowstagetype NOT NULL,
    stage_order INTEGER NOT NULL,
    description TEXT,
    is_required BOOLEAN DEFAULT TRUE,
    can_skip BOOLEAN DEFAULT FALSE,
    min_approvers INTEGER DEFAULT 1,
    max_approvers INTEGER DEFAULT 1,
   
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    created_by BIGINT,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_by BIGINT
);


CREATE TABLE IF NOT EXISTS protocol.workflow_stage_instances (
    id BIGSERIAL PRIMARY KEY,
    section_id BIGINT NOT NULL REFERENCES protocol.section_list(id) ON DELETE CASCADE,
    workflow_stage_id BIGINT NOT NULL REFERENCES protocol.workflow_stages(id),
    
    member_ids BIGINT[] NOT NULL,
    status protocol.workflowstatus,
    additional_metadata JSONB,

    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    created_by BIGINT,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_by BIGINT
);


-- Content Management with Versioning and Locking
CREATE TABLE IF NOT EXISTS protocol.section_content_versions (
    id BIGSERIAL PRIMARY KEY,
    section_id BIGINT NOT NULL REFERENCES protocol.section_list(id), -- References protocol.section_list.id (assumed external table)
    version_number INTEGER NOT NULL,
    version_name VARCHAR(100),
    content TEXT NOT NULL,
    is_current BOOLEAN DEFAULT FALSE,
    status protocol.contentversionstatus NOT NULL,
    lock_status protocol.contentlockstatus,
    locked_by BIGINT,
    
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    created_by BIGINT,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_by BIGINT
);

-- Comments and Feedback System
CREATE TABLE IF NOT EXISTS protocol.section_content_comments (
    id BIGSERIAL PRIMARY KEY,
    content_version_id BIGINT NOT NULL REFERENCES protocol.section_content_versions(id) ON DELETE CASCADE,
    parent_comment_id BIGINT REFERENCES protocol.section_content_comments(id) ON DELETE CASCADE,
    root_comment_id BIGINT REFERENCES protocol.section_content_comments(id) ON DELETE CASCADE,
    commenter_id BIGINT NOT NULL,
    comment_text TEXT NOT NULL,
    content_reference JSONB,
    depth_level INTEGER DEFAULT 0,
    thread_position INTEGER DEFAULT 0,
    reply_count INTEGER DEFAULT 0,
    is_resolved BOOLEAN DEFAULT FALSE,
    resolution_note TEXT,
    resolved_by BIGINT,
    resolved_at TIMESTAMPTZ,
    is_edited BOOLEAN DEFAULT FALSE,
    edited_by BIGINT,
    edited_at TIMESTAMPTZ,
    is_deleted BOOLEAN DEFAULT FALSE,
    deleted_by BIGINT,
    deleted_at TIMESTAMPTZ,
    additional_metadata JSONB,

    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    created_by BIGINT,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_by BIGINT
);


-- Audit History and Workflow Tracking
CREATE TABLE IF NOT EXISTS protocol.section_event_logs (
    id BIGSERIAL PRIMARY KEY,
    section_id BIGINT NOT NULL REFERENCES protocol.section_list(id) ON DELETE CASCADE,
    content_version_id BIGINT REFERENCES protocol.section_content_versions(id) ON DELETE CASCADE,

    action protocol.workflowaction NOT NULL,
    user_id BIGINT NOT NULL,

    from_stage_id BIGINT REFERENCES protocol.workflow_stages(id),
    to_stage_id BIGINT REFERENCES protocol.workflow_stages(id),

    from_status protocol.workflowstatus,
    to_status protocol.workflowstatus,

    comments TEXT,
    action_metadata JSONB,

    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    created_by BIGINT,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_by BIGINT
);


CREATE TABLE IF NOT EXISTS protocol.protocol_team_members (
    id BIGSERIAL PRIMARY KEY,
    protocol_id BIGINT NOT NULL REFERENCES protocol.section_content_versions(id) ON DELETE CASCADE,
    user_id BIGINT NOT NULL,
    role protocol.protocolrole NOT NULL,

    can_edit BOOLEAN NOT NULL DEFAULT FALSE,
    can_review BOOLEAN NOT NULL DEFAULT FALSE,
    can_approve BOOLEAN NOT NULL DEFAULT FALSE,
    can_manage_team BOOLEAN NOT NULL DEFAULT FALSE,

    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    created_by BIGINT,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL,
    updated_by BIGINT
);


-- add workflow definition and stage data entries
-- Insert the workflow definition for section approval
INSERT INTO protocol.workflow_definitions (
    name,
    description,
    workflow_type,
    is_active,
    is_default,
    stages_config
) VALUES (
    'Section Approval Workflow',
    'Standard three-stage approval workflow for protocol sections',
    'section_approval',
    true,
    true,
    '{"stages": 3, "requires_sequential": true}'::jsonb
);

-- Insert the three workflow stages
-- Stage 1: Initial Submit
INSERT INTO protocol.workflow_stages (
    workflow_definition_id,
    stage_name,
    stage_type,
    stage_order,
    description,
    is_required,
    can_skip,
    min_approvers,
    max_approvers
) VALUES (
    (SELECT id FROM protocol.workflow_definitions WHERE workflow_type = 'section_approval' AND is_default = true),
    'Initial Submit',
    'initial_submit',
    1,
    'Initial submission stage where content is prepared and submitted for review',
    true,
    false,
    1,
    1
);

-- Stage 2: Review
INSERT INTO protocol.workflow_stages (
    workflow_definition_id,
    stage_name,
    stage_type,
    stage_order,
    description,
    is_required,
    can_skip,
    min_approvers,
    max_approvers
) VALUES (
    (SELECT id FROM protocol.workflow_definitions WHERE workflow_type = 'section_approval' AND is_default = true),
    'Review',
    'review',
    2,
    'Review stage where content is evaluated and feedback is provided',
    true,
    false,
    1,
    3
);

-- Stage 3: Approve
INSERT INTO protocol.workflow_stages (
    workflow_definition_id,
    stage_name,
    stage_type,
    stage_order,
    description,
    is_required,
    can_skip,
    min_approvers,
    max_approvers
) VALUES (
    (SELECT id FROM protocol.workflow_definitions WHERE workflow_type = 'section_approval' AND is_default = true),
    'Approve',
    'approve',
    3,
    'Final approval stage where content is approved or rejected',
    true,
    false,
    1,
    1
);



--- Insert workflow stage instances for a protocol section

-- Instance for Initial Submit stage
INSERT INTO protocol.workflow_stage_instances (
    section_id,
    workflow_stage_id,
    member_ids,
    status,
    additional_metadata
) VALUES (
    8,
    (SELECT id FROM protocol.workflow_stages 
     WHERE stage_type = 'initial_submit' 
     AND workflow_definition_id = (SELECT id FROM protocol.workflow_definitions WHERE workflow_type = 'section_approval' AND is_default = true)),
    ARRAY[8],
    'not_started',
    '{"stage_description": "Initial content submission", "priority": "normal"}'::jsonb
);

-- Instance for Review stage
INSERT INTO protocol.workflow_stage_instances (
    section_id,
    workflow_stage_id,
    member_ids,
    status,
    additional_metadata
) VALUES (
    8,
    (SELECT id FROM protocol.workflow_stages 
     WHERE stage_type = 'review' 
     AND workflow_definition_id = (SELECT id FROM protocol.workflow_definitions WHERE workflow_type = 'section_approval' AND is_default = true)),
    ARRAY[9, 10, 11],
    'not_started',
    '{"stage_description": "Content review and feedback", "review_type": "technical", "estimated_days": 3}'::jsonb
);


-- Instance for Approve stage
INSERT INTO protocol.workflow_stage_instances (
    section_id,
    workflow_stage_id,
    member_ids,
    status,
    additional_metadata
) VALUES (
    8,
    (SELECT id FROM protocol.workflow_stages 
     WHERE stage_type = 'approve' 
     AND workflow_definition_id = (SELECT id FROM protocol.workflow_definitions WHERE workflow_type = 'section_approval' AND is_default = true)),
    ARRAY[12],
    'not_started',
    '{"stage_description": "Final approval decision", "approval_level": "senior", "requires_signature": true}'::jsonb
);