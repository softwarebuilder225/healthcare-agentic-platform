"""
Agent Registry — New Orchestrator + Tool Library architecture.

Chat dispatch is now handled by the orchestrator agent (one per deliverable),
configured via AgentMaster / DeliverableAgentAssignment.

This module exposes factory helpers for utility agents (conversation summary,
batch document generation) that are NOT part of the orchestrator pattern.
"""
from _agents._common.conversation_summary.agent_conversation_summary import ConversationSummaryAgent

# Generate pipeline agents (DB-driven batch generation, not chat-based)
from _agents._common.generate.generate_doc_agent import GenerateDocAgent, GenerateDocAgentDeps, make_doc_section_deps, GENERATE_DOC_AGENT_TYPE
from _agents._common.generate.generation_planner import (
    GenerateDocPlannerAgent,
    GenerationPlan,
    make_planner_deps,
    PLANNING_AGENT_TYPE,
)
from _agents._common.generate.generate_existing_doc_agent import (
    GenerateExistingDocAgent,
    ExistingDocPlan,
    make_existing_doc_planner_deps,
    EXISTING_DOC_PLANNER_AGENT_TYPE,
)


def create_conversation_summary_agent() -> ConversationSummaryAgent:
    """Create a conversation summary agent (internal, for token management)."""
    return ConversationSummaryAgent()


def create_generation_planner() -> GenerateDocPlannerAgent:
    """Create a new-document generation planner agent."""
    return GenerateDocPlannerAgent()


def create_existing_doc_planner() -> GenerateExistingDocAgent:
    """Create an existing-document surgical-replacement planner agent."""
    return GenerateExistingDocAgent()


def create_doc_section_agent(agent_type: str) -> GenerateDocAgent:
    """
    Create a DB-driven document section agent for the given agent_type string
    (must match an AgentMaster.agent_id row, e.g. 'protocol_orchestrator').
    """
    return GenerateDocAgent(agent_type=agent_type)
