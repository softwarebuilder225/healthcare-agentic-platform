"""
Constants for the agent framework.

Central configuration for tool names, model roles, conversation tuning,
and output budgets. All agent modules import from here — single source of truth.
"""

# ---------------------------------------------------------------------------
# Tool names
# ---------------------------------------------------------------------------

TOOL_NAME_KNOWLEDGE_CONTEXT = "get_knowledge_context"
TOOL_NAME_FOLLOW_UP_QUESTIONS = "display_follow_up_questions"

# Tool names whose results should NOT be stored as message content
# (they are utility/metadata tools, not content-producing tools).
# Uses raw tool names — must be resolved to display names before comparing
# against tool_call_id_to_name lookups (which store display names).
ORCHESTRATOR_UTILITY_TOOL_NAMES: frozenset[str] = frozenset({
    TOOL_NAME_KNOWLEDGE_CONTEXT,
    TOOL_NAME_FOLLOW_UP_QUESTIONS,
    "read_scratchpad",
    "write_scratchpad",
    "update_trial_parameter",
    "check_parameter_consistency",
    "plan_response",
    "search_attached_file",
})

# Display names for code-registered tools (not in DB).
# These are merged into tool_display_names in chat_service so the frontend
# sees friendly labels for all tools, not just DB-registered ones.
COMMON_TOOL_DISPLAY_NAMES: dict[str, str] = {
    "get_knowledge_context": "Search Knowledge Base",
    "display_follow_up_questions": "Follow-up Questions",
    "read_scratchpad": "Read Working Memory",
    "write_scratchpad": "Save to Working Memory",
    "update_trial_parameter": "Update Trial Parameter",
    "check_parameter_consistency": "Check Parameter Consistency",
    "plan_response": "Planning Response",
    "search_attached_file": "Search Attached File",
}

# ---------------------------------------------------------------------------
# Model Role Registry
# ---------------------------------------------------------------------------
# Maps logical roles to (model_id, model_path) from agent_model_list.
# When a better model becomes available, update one line here —
# all consumers pick it up instantly. No code changes elsewhere.
#
# model_id  = stable key matching agent_model_list PK
# model_path = provider-specific identifier for pydantic-ai
#
# Roles are intentionally separate even when they point to the same model
# today, so they can be upgraded independently.

MODEL_PRIMARY_ID = "claude_sonnet_4_6_aws"
MODEL_PRIMARY_PATH = "bedrock:us.anthropic.claude-sonnet-4-6"

MODEL_LIGHTWEIGHT_ID = "claude_haiku_4_5_aws"
MODEL_LIGHTWEIGHT_PATH = "bedrock:us.anthropic.claude-haiku-4-5-20251001-v1:0"

MODEL_GENERATION_ID = "claude_sonnet_4_6_aws"
MODEL_GENERATION_PATH = "bedrock:us.anthropic.claude-sonnet-4-6"

MODEL_PLANNING_ID = "claude_sonnet_4_6_aws"
MODEL_PLANNING_PATH = "bedrock:us.anthropic.claude-sonnet-4-6"

MODEL_CLASSIFICATION_ID = "claude_haiku_4_5_aws"
MODEL_CLASSIFICATION_PATH = "bedrock:us.anthropic.claude-haiku-4-5-20251001-v1:0"

MODEL_INSIGHTS_ID = "claude_haiku_4_5_aws"
MODEL_INSIGHTS_PATH = "bedrock:us.anthropic.claude-haiku-4-5-20251001-v1:0"

MODEL_SUMMARY_ID = "claude_haiku_4_5_aws"
MODEL_SUMMARY_PATH = "bedrock:us.anthropic.claude-haiku-4-5-20251001-v1:0"

# ---------------------------------------------------------------------------
# Conversation history windowing
# ---------------------------------------------------------------------------
# Controls how many recent messages are loaded into agent context each turn.
# The summary already covers older exchanges, so only the most recent N
# messages are needed. This prevents token waste on long conversations.

MAX_MESSAGES_WITH_SUMMARY = 10
MAX_MESSAGES_NO_SUMMARY = 20

# ---------------------------------------------------------------------------
# Conversation message type filtering
# ---------------------------------------------------------------------------
# Only these message types are loaded into agent conversation context.
# Excludes tool calls, thinking blocks, intermediate states, etc.

CONTEXT_MESSAGE_TYPES: frozenset[str] = frozenset({
    'user_input',
    'agent_final',
})

# ---------------------------------------------------------------------------
# Output token budgeting
# ---------------------------------------------------------------------------
# Dynamic output limits based on query complexity.
# Specialist drafting uses the model's full max_output_tokens (not capped here).

OUTPUT_BUDGET_SHORT = 2000     # confirmations, simple Q&A
OUTPUT_BUDGET_MEDIUM = 4000    # research, explanations
OUTPUT_BUDGET_LONG = 6000      # complex multi-part questions

# ---------------------------------------------------------------------------
# Auto-insights
# ---------------------------------------------------------------------------

AUTO_INSIGHTS_ENABLED = True
