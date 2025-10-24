"""
Base classes for section agents.

Core responsibilities:
- Initialize agents with model configuration
- Manage conversation context and history
- Register agent-specific tools
- Handle agent lifecycle

Retry Configuration:
- Agent-level: retries=N on Agent() - retries entire run on failures
- Tool-level: retries=N on @agent.tool() - retries individual tool calls
- Run-level: tool_calls_limit in UsageLimits - limits total tool calls per run
  Example: agent.run(prompt, usage_limits=UsageLimits(tool_calls_limit=1))
"""
import logging
import os
from typing import Dict, Any, Optional
from pydantic_ai import Agent, RunContext
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc

from common.sqlalchemy_models.protocol.chat import ConversationSummary
from protocol._agents._agent_config import AgentConfigManager, AgentRuntimeConfig
from protocol.utils.utils_knowledge_base import KnowledgeBaseService

logger = logging.getLogger(__name__)


class SectionAgentDeps(BaseModel):
    """Dependencies injected into all section agents."""
    model_config = ConfigDict(arbitrary_types_allowed=True)
    
    # Core services
    config: AgentRuntimeConfig
    knowledge_base_service: KnowledgeBaseService
    db_session: AsyncSession
    
    # Context identifiers
    protocol_id: int
    section_id: int
    
    # Conversation context
    conversation_id: Optional[int] = None
    conversation_history: Optional[str] = None


class AgentConfigurationError(Exception):
    """Raised when agent configuration is missing or invalid"""
    pass


class BaseSectionAgent:
    """Base class for all section agents."""
    
    def __init__(self, agent_type: str, output_type: type):
        self.agent_type = agent_type
        self.output_type = output_type
        self._agent_instance: Optional[Agent] = None
        logger.info(f"Initialized {agent_type} agent")
    
    @property
    def agent_instance(self) -> Optional[Agent]:
        """Public accessor for the agent instance."""
        return self._agent_instance
    
    async def get_configured_agent(
        self,
        deps: SectionAgentDeps
    ) -> tuple[Agent, Dict[str, Any]]:
        """Get or create configured Pydantic AI agent instance."""
        if self._agent_instance is None:
            # Create agent with base system prompt only
            # Instructions will be added dynamically via decorators
            self._agent_instance = Agent(
                model=deps.config.model_path,
                system_prompt=deps.config.system_prompt,
                deps_type=SectionAgentDeps,
                output_type=self.output_type,
                retries=2,  # Retry failed runs up to 2 times (e.g., on validation errors)
            )
            
            # Register dynamic instructions
            self._register_dynamic_instructions()
            
            await self.register_tools()
            logger.info(f"Created {self.agent_type} agent with {deps.config.model_name}")
        
        summary_metadata = {
            "start_message_index": 0,
            "last_message_index": 0,
            "summary_version": 0,
            "message_count": 0,
            "has_summary": False
        }
        
        if deps.conversation_id:
            latest_summary = await self._get_latest_summary(deps.conversation_id, deps.db_session)
            if latest_summary:
                # Get message range from conversation history metadata
                _, history_metadata = await self.prepare_conversation_history_context(
                    deps.conversation_id, deps.db_session
                )
                summary_metadata = history_metadata
        
        return self._agent_instance, summary_metadata
    
    def _register_dynamic_instructions(self):
        """Register dynamic instructions following Pydantic AI's recommended pattern."""
        
        @self._agent_instance.instructions
        async def add_trial_background(ctx: RunContext[SectionAgentDeps]) -> str:
            """Add trial background information as instruction."""
            return await self._get_trial_background_context(ctx.deps.protocol_id, ctx.deps.db_session)
        
        @self._agent_instance.instructions
        async def add_section_info(ctx: RunContext[SectionAgentDeps]) -> str:
            """Add section-specific information as instruction."""
            return await self._get_section_info_context(ctx.deps.protocol_id, ctx.deps.section_id, ctx.deps.db_session)
        
        @self._agent_instance.instructions
        async def add_conversation_context(ctx: RunContext[SectionAgentDeps]) -> str:
            """Add conversation history as instruction."""
            if not ctx.deps.conversation_history or ctx.deps.conversation_history.strip() == "":
                return ""
            
            return f"""
=== CONVERSATION CONTEXT ===
{ctx.deps.conversation_history}

=== YOUR ROLE ===
Continue this conversation naturally. Build on what's been discussed.
Reference previous decisions when relevant. Maintain consistency with earlier suggestions.
"""
    
    async def register_tools(self):
        """Register agent-specific tools. Must be implemented by subclass."""
        raise NotImplementedError(f"{self.__class__.__name__} must implement register_tools()")
    
    async def prepare_conversation_history_context(
        self,
        conversation_id: int,
        db_session: AsyncSession
    ) -> tuple[str, Dict[str, Any]]:
        """Prepare conversation history as context string for agent."""
        from common.sqlalchemy_models.protocol.chat import ConversationMessage
        
        context_parts = []
        latest_summary = await self._get_latest_summary(conversation_id, db_session)
        summary_version = latest_summary.version if latest_summary else 0
        
        # Get messages after last summary OR all messages if no summary
        if latest_summary:
            # Get timestamp of last summarized message
            last_msg_stmt = select(ConversationMessage.created_at).where(
                ConversationMessage.id == latest_summary.end_message_id
            )
            result = await db_session.execute(last_msg_stmt)
            last_msg_timestamp = result.scalar()
            
            # Get messages after summary
            stmt = (
                select(ConversationMessage)
                .where(
                    ConversationMessage.conversation_id == conversation_id,
                    ConversationMessage.created_at > last_msg_timestamp
                )
                .order_by(desc(ConversationMessage.created_at))
            )
        else:
            # No summary - get all messages
            stmt = (
                select(ConversationMessage)
                .where(ConversationMessage.conversation_id == conversation_id)
                .order_by(desc(ConversationMessage.created_at))
            )
        
        result = await db_session.execute(stmt)
        messages = list(reversed(result.scalars().all()))
        
        # Calculate metadata for summary creation
        start_message_index = messages[0].id if messages else 0
        last_message_index = messages[-1].id if messages else 0
        metadata = {
            "start_message_index": start_message_index,
            "last_message_index": last_message_index,
            "summary_version": summary_version,
            "message_count": len(messages),
            "has_summary": latest_summary is not None
        }
        
        # Build context string
        if latest_summary and messages:
            context_parts.extend([
                "=== CONVERSATION SUMMARY ===",
                latest_summary.content,
                "",
                "=== RECENT MESSAGES SINCE SUMMARY ===",
            ])
        elif latest_summary:
            context_parts.extend([
                "=== CONVERSATION SUMMARY ===",
                latest_summary.content,
            ])
        else:
            context_parts.append("=== CONVERSATION HISTORY ===")
        
        # Add messages
        for msg in messages:
            role = "User" if msg.role == "user" else "Assistant"
            context_parts.append(f"\n{role}: {msg.content}")
        
        full_context = "\n".join(context_parts)
        logger.info(
            f"Prepared context: {metadata['message_count']} messages, "
            f"summary_v{summary_version}, has_summary={metadata['has_summary']}"
        )
        
        return full_context, metadata
    

    
    async def _get_latest_summary(self, conversation_id: int, db_session: AsyncSession) -> Optional[ConversationSummary]:
        """Get the most recent summary for a conversation."""
        stmt = (
            select(ConversationSummary)
            .where(ConversationSummary.conversation_id == conversation_id)
            .order_by(desc(ConversationSummary.created_at))
            .limit(1)
        )
        result = await db_session.execute(stmt)
        return result.scalar_one_or_none()
    
    async def _get_section_info_context(self, protocol_id: int, section_id: int, db_session: AsyncSession) -> str:
        """Get section-specific information from SectionInfo table."""
        from common.sqlalchemy_models.protocol.sections import SectionInfo
        
        stmt = select(SectionInfo).where(
            SectionInfo.protocol_id == protocol_id,
            SectionInfo.section_id == section_id
        )
        result = await db_session.execute(stmt)
        section_infos = result.scalars().all()
        
        if not section_infos:
            return ""
        
        context_parts = ["=== SECTION SPECIFIC INSTRUCTIONS ==="]
        for info in section_infos:
            context_parts.append(f"\n[{info.info_type.upper()}]")
            context_parts.append(info.info_content or "")
            if info.info_metadata:
                context_parts.append(f"Additional Info: {info.info_metadata}")
        
        return "\n".join(context_parts)
    
    async def _get_trial_background_context(self, protocol_id: int, db_session: AsyncSession) -> str:
        """Get general trial background information from ProtocolTrialInfo table."""
        from common.sqlalchemy_models.protocol.my_protocol import ProtocolTrialInfo
        
        stmt = select(ProtocolTrialInfo).where(
            ProtocolTrialInfo.protocol_id == protocol_id
        )
        result = await db_session.execute(stmt)
        trial_info = result.scalar_one_or_none()
        
        if not trial_info:
            return ""
        
        context_parts = ["=== TRIAL BACKGROUND INFORMATION ==="]
        
        if trial_info.trial_title:
            context_parts.append(f"\nTrial Title: {trial_info.trial_title}")
        
        if trial_info.conditions:
            context_parts.append(f"\nConditions: {', '.join(trial_info.conditions)}")
        
        if trial_info.primary_indication:
            context_parts.append(f"\nPrimary Indication: {trial_info.primary_indication}")
        
        if trial_info.study_phase:
            context_parts.append(f"\nStudy Phase: {trial_info.study_phase}")
        
        if trial_info.study_type:
            context_parts.append(f"\nStudy Type: {trial_info.study_type}")
        
        if trial_info.intervention_model:
            context_parts.append(f"\nIntervention Model: {trial_info.intervention_model}")
        
        if trial_info.primary_purpose:
            context_parts.append(f"\nPrimary Purpose: {trial_info.primary_purpose}")
        
        if trial_info.background_scientific:
            context_parts.append(f"\nScientific Background:\n{trial_info.background_scientific}")
        
        if trial_info.trial_rationale:
            context_parts.append(f"\nTrial Rationale:\n{trial_info.trial_rationale}")
        
        if trial_info.trial_constraints:
            context_parts.append(f"\nTrial Constraints:\n{trial_info.trial_constraints}")
        
        if trial_info.target_demographic:
            context_parts.append(f"\nTarget Demographic: {trial_info.target_demographic}")
        
        if trial_info.study_design:
            context_parts.append(f"\nStudy Design: {trial_info.study_design}")
        
        return "\n".join(context_parts)


async def create_agent_with_config(
    agent_instance: BaseSectionAgent,
    db_session: AsyncSession,
    protocol_id: int,
    section_id: int,
    conversation_id: int = None,
    knowledge_base_service: KnowledgeBaseService = None
) -> tuple[Agent, SectionAgentDeps, Dict[str, Any]]:
    """Create a fully configured agent with all dependencies."""
    try:
        config_manager = AgentConfigManager(db_session)
        config = await config_manager.get_agent_config(
            protocol_id=protocol_id,
            agent_type=agent_instance.agent_type,
            section_id=section_id
        )
        
        if knowledge_base_service is None:
            knowledge_base_service = KnowledgeBaseService(
                db_session=db_session,
                protocol_id=protocol_id
            )
        
        conversation_history = None
        if conversation_id:
            conversation_history, _ = await agent_instance.prepare_conversation_history_context(
                conversation_id, db_session
            )
        
        deps = SectionAgentDeps(
            config=config,
            knowledge_base_service=knowledge_base_service,
            db_session=db_session,
            protocol_id=protocol_id,
            section_id=section_id,
            conversation_id=conversation_id,
            conversation_history=conversation_history
        )
        
        agent, summary_metadata = await agent_instance.get_configured_agent(deps)
        
        logger.info(f"Created {agent_instance.agent_type} agent for protocol {protocol_id}")
        return agent, deps, summary_metadata
        
    except Exception as e:
        logger.error(f"Failed to create agent: {e}", exc_info=True)
        raise AgentConfigurationError(f"Could not configure {agent_instance.agent_type} agent: {str(e)}")
