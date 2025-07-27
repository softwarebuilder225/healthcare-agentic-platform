"""
Conversation Summary Agent - Handles conversation summarization
"""
from typing import Dict, List, Any, Optional
from pydantic_ai import Agent, RunContext
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from common.models.protocol.chat_models import ConversationResponse, ConversationSummaryResponse
from common.models.protocol.section_models import GatheredInformation
from protocol.utils.utils_knowledge_base import KnowledgeBaseService
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent


# Global variable to hold agent (lazy initialization)
_conversation_summary_agent: Optional[Agent] = None

def get_conversation_summary_agent() -> Agent:
    """Get or create conversation summary agent"""
    global _conversation_summary_agent
    
    if _conversation_summary_agent is None:
        _conversation_summary_agent = Agent(
            "gpt-4o",
            deps_type=SectionAgentDeps,
            result_type=ConversationSummaryResponse,
            system_prompt="""You are a conversation summarization agent for clinical protocol development.

Your role is to:
1. Analyze the conversation history between users and protocol section agents
2. Extract key decisions and information gathered during the protocol development process
3. Provide clear, structured summaries that highlight important protocol elements

Focus on:
- Key protocol decisions made
- Information gathered for each section
- User preferences and requirements
- Outstanding questions or areas needing attention

Provide summaries that are useful for protocol review and decision tracking."""
        )
        
        # Register tools for this agent
        register_conversation_summary_tools(_conversation_summary_agent)
    
    return _conversation_summary_agent

def register_conversation_summary_tools(section_agent: Agent):
    """Register tools for conversation summary agent"""
    
    @section_agent.tool
    async def get_conversation_history(
        ctx: RunContext[SectionAgentDeps]
    ) -> Dict[str, Any]:
        """Get the full conversation history for summarization"""
        # This would fetch conversation history from the database
        # Implementation depends on your conversation storage schema
        return {
            "conversation_id": ctx.deps.conversation_id,
            "messages": [],  # Fetch from database
            "sections_discussed": [],
            "decisions_made": []
        }


class ConversationSummaryAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("conversation_summary", ConversationSummaryResponse)
    
    @property
    def section_agent(self) -> Agent:
        return get_conversation_summary_agent()
    
    async def generate_summary(
        self,
        ctx: RunContext[SectionAgentDeps]
    ) -> ConversationSummaryResponse:
        """Generate conversation summary"""
        return await self.section_agent.run(
            "Summarize the conversation and extract key protocol development insights.",
            deps=ctx.deps
        )