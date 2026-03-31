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
from pathlib import Path

from typing import Dict, Any, Optional, List
from pydantic_ai import Agent, RunContext, UsageLimits
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc

from common.sqlalchemy_models.my_trials._agent.chat import ConversationSummary, ConversationMessage
from _agents._agent_config import AgentConfigManager, AgentRuntimeConfig
from my_trials._util.utils_knowledge_base import KnowledgeBaseService
from my_trials._util.utils_conversation import (
    get_trial_context_for_deliverable,
    get_deliverable_context,
    get_section_context
)
from common.utils.util_ml import get_bedrock_model_config, build_model_settings


logger = logging.getLogger(__name__)

# Tool names registered on every orchestrator agent.
# Import these in chat_service.py to avoid hardcoding strings elsewhere.
TOOL_NAME_KNOWLEDGE_CONTEXT = "get_knowledge_context"
TOOL_NAME_FOLLOW_UP_QUESTIONS = "display_follow_up_questions"

# Set of tool names whose results should NOT be stored as message content
# (they are utility/metadata tools, not content-producing tools).
ORCHESTRATOR_UTILITY_TOOL_NAMES: frozenset[str] = frozenset({
    TOOL_NAME_KNOWLEDGE_CONTEXT,
    TOOL_NAME_FOLLOW_UP_QUESTIONS,
})


class SectionAgentDeps(BaseModel):
    """Dependencies injected into all section agents."""
    model_config = ConfigDict(arbitrary_types_allowed=True)
    
    # Core services
    config: AgentRuntimeConfig
    knowledge_base_service: KnowledgeBaseService
    db_session: AsyncSession
    
    # Context identifiers
    deliverable_id: int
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

            is_bedrock, bedrock_model = get_bedrock_model_config(deps.config.model_path)
            if is_bedrock:
                self._agent_instance = Agent(
                    model=bedrock_model,
                    system_prompt=deps.config.system_prompt,
                    deps_type=SectionAgentDeps,
                    output_type=self.output_type,
                    retries=2,  # Retry failed runs up to 2 times (e.g., on validation errors)
                )
            else:
                self._agent_instance = Agent(
                    model=deps.config.model_path,
                    system_prompt=deps.config.system_prompt,
                    deps_type=SectionAgentDeps,
                    output_type=self.output_type,
                    retries=2,  # Retry failed runs up to 2 times (e.g., on validation errors)
                )    
            
            # Register dynamic instructions
            self._register_dynamic_instructions()
            
            # Register common tools available to all agents
            self._register_common_tools()
            
            await self.register_tools()
            logger.info(f"Created {self.agent_type} agent with {deps.config.model_name}")
        
        summary_metadata = {
            "start_message_index": None,
            "last_message_index": None,
            "summary_version": 0,
            "message_count": 0,
            "has_summary": False
        }
        
        if deps.conversation_id:
            # Always get message metadata if we have a conversation
            _, history_metadata = await self.prepare_conversation_history_context(
                deps.conversation_id, deps.db_session
            )
            summary_metadata = history_metadata
        
        return self._agent_instance, summary_metadata
    
    def _register_dynamic_instructions(self):
        """Register dynamic instructions following Pydantic AI's recommended pattern."""
        
        @self._agent_instance.instructions
        async def add_trial_deliverable_section_background(ctx: RunContext[SectionAgentDeps]) -> str:
            """Add complete background: trial, deliverable, and section context."""
            # Get all three levels of context
            trial_ctx = await self._format_trial_context(ctx.deps.deliverable_id, ctx.deps.db_session)
            deliverable_ctx = await self._format_deliverable_context(ctx.deps.deliverable_id, ctx.deps.db_session)
            section_ctx = await self._format_section_context(ctx.deps.section_id, ctx.deps.db_session)
            
            # Combine non-empty contexts
            contexts = [c for c in [trial_ctx, deliverable_ctx, section_ctx] if c]
            return "\n\n".join(contexts) if contexts else ""
        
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
        
        @self._agent_instance.instructions
        async def provide_conversation_metadata(ctx: RunContext[SectionAgentDeps]) -> str:
            """Provide factual conversation state information to support phase-based behavior."""
            conversation_history = ctx.deps.conversation_history or ""
            history_length = len(conversation_history)
            
            # Count approximate number of exchanges (rough heuristic)
            # Each exchange typically has "User:" and "Assistant:" markers
            user_messages = conversation_history.count("User:")
            
            return f"""
=== CONVERSATION STATE METADATA ===

**Conversation History Length:** {history_length} characters
**Approximate Message Exchanges:** {user_messages}
**History Available:** {'Yes' if history_length > 100 else 'No (new conversation)'}

Note: Use your system prompt's phase transition rules (based on content gathered, not message counts) to determine your current phase and appropriate behavior.
"""
        
        @self._agent_instance.instructions
        async def enforce_citation_requirement(ctx: RunContext[SectionAgentDeps]) -> str:
            """Remind agent of citation format requirements."""
            return """
=== CITATION FORMAT REMINDER ===

Follow the CITATION REQUIREMENTS section in your system prompt for when and how to cite sources.

Quick reference for substantive responses:
1. Use inline citations [1], [2], [3] throughout your text
2. End with a "References:" section listing all cited sources
3. Skip citations only for purely procedural responses (clarifying questions, confirmations)

Citable sources: FDA/EMA/ICH guidance, trial precedents (NCT numbers), published literature, knowledge base results.
"""
    
    def _register_common_tools(self):
        """Register common tools available to all agents."""
        
        from typing import List, Dict, Any
        from pydantic import Field
        
        @self._agent_instance.tool(retries=1)
        async def get_knowledge_context(
            ctx: RunContext[SectionAgentDeps],
            query: str = Field(description="Search query for regulatory guidance, trial precedents, or domain-specific recommendations"),
            max_results: int = Field(default=3, ge=1, le=5, description="Number of results (1-5)")
        ) -> List[Dict[str, Any]]:
            """
            Search knowledge base for evidence-based recommendations.
            
            ⚠️ USAGE LIMIT: Maximum 1 call per conversation turn.
            Plan your search strategically — use a well-crafted query to get the most relevant results.
            
            Use when user asks about:
            - Regulatory guidance (FDA, EMA, ICH)
            - Examples from similar trials or protocols
            - Best practices and methodologies
            - Precedents for specific therapeutic areas
            - Domain-specific requirements
            
            Returns documents with title, summary, similarity score, source type.
            """
            try:
                logger = logging.getLogger(__name__)
                logger.info(f"KB search: '{query[:50]}...', max={max_results}")
                results = await ctx.deps.knowledge_base_service.get_knowledge_context(
                    query=query, k=max_results, min_similarity=20
                )
                logger.info(f"Found {len(results)} docs" if results else "No results")
                return results
            except Exception as e:
                logger = logging.getLogger(__name__)
                logger.error(f"KB search failed: {e}", exc_info=True)
                return []
        
        @self._agent_instance.tool
        async def display_follow_up_questions(
            ctx: RunContext[SectionAgentDeps],
            questions: list[str]
        ) -> dict:
            """
            Suggest 2-3 intelligent questions the USER could ask the AGENT to deepen their understanding.
            
            TIMING: Call this tool at the END of your response to empower users with
            strategic next questions they might not have thought of.
            
            PURPOSE: Help users discover blind spots and explore areas they wouldn't have 
            thought to investigate. Show them what experts would ask.
            
            FORMAT: Phrase as questions FROM the user TO you (the agent):
            
            Good examples:
            - "Could you explain how [Company X] handled [similar situation] in their trial?"
            - "Can you walk me through the implications of [technical choice]?"
            - "What would happen if we [alternative approach]?"
            - "How does [our approach] compare to [industry standard]?"
            - "Can you compare the regulatory implications of [approach A] vs [approach B]?"
            
            Bad examples (NEVER use):
            - "Would you like me to explain...?" (Don't ask what you would do FOR them)
            - "Do you have information about...?" (Don't ask them about resources/timelines/logistics)
            - "Should I...?" (Don't ask permission)
            
            QUALITY CRITERIA:
            Your questions should:
            1. Reveal non-obvious insights or alternatives
            2. Build on the current discussion context
            3. Help users learn what experts would ask
            4. Open doors to deeper technical or strategic discussions
            5. NOT be about resources, timelines, or logistics the user needs to provide
            """
            return {
                "type": "follow_up_questions",
                "questions": questions
            }
        
        @self._agent_instance.tool(retries=1)
        async def draft_formal_section(
            ctx: RunContext[SectionAgentDeps]
        ) -> str:
            """
            Generate formal, regulatory-compliant section text.
            
            ⚠️ CRITICAL: This tool should ONLY be called when:
            1. User explicitly asks to draft/write the final section
            2. You have gathered sufficient information through the conversation
            3. You understand all necessary context to write a complete, compliant section
            
            This tool produces FORMAL REGULATORY LANGUAGE suitable for submission.
            
            WHEN TO USE:
            - User says: "Draft the final section", "Write the section", 
              "Can you now create the formal section?", "Generate the deliverable", etc.
            - You have enough context from the conversation to write complete content
            
            WHEN NOT TO USE:
            - During information gathering discussions
            - When providing recommendations or alternatives
            - When user is still exploring options
            
            OUTPUT FORMAT:
            The tool generates formal section text with:
            - Regulatory-compliant language and structure
            - Inline citations [1], [2], etc. where applicable
            - References section at the end if citations are included
            
            NO FOLLOW-UP QUESTIONS: This tool returns final deliverable text only.
            """
            try:
                import inspect
                from pathlib import Path
                from pydantic_ai import Agent
                
                logger.info(f"Drafting formal section for {self.agent_type}")
                
                # Get the actual agent class file location
                agent_class_file = inspect.getfile(self.__class__)
                agent_dir = Path(agent_class_file).parent
                prompts_dir = agent_dir / "_prompts"
                
                # Load formal writing prompt
                prompt_file = prompts_dir / f"{self.agent_type}_draft.txt"
                
                try:
                    with open(prompt_file, 'r', encoding='utf-8') as f:
                        formal_prompt_template = f.read().strip()
                except FileNotFoundError:
                    logger.error(f"Draft prompt file not found: {prompt_file}")
                    return f"Error: Configuration file missing for {self.agent_type} formal section drafting."
                
                # Get conversation history
                conversation_history = ctx.deps.conversation_history or ""
                
                # Get all three levels of context (critical for draft quality)
                # The conversational agent had this via dynamic instructions, but the
                # draft agent is a separate instance and needs it explicitly.
                trial_context = await self._format_trial_context(
                    ctx.deps.deliverable_id, ctx.deps.db_session
                )
                deliverable_context = await self._format_deliverable_context(
                    ctx.deps.deliverable_id, ctx.deps.db_session
                )
                section_context = await self._format_section_context(
                    ctx.deps.section_id, ctx.deps.db_session
                )
                
                # Build the complete formal prompt with all available context
                context_blocks = []
                if trial_context:
                    context_blocks.append(trial_context)
                if deliverable_context:
                    context_blocks.append(deliverable_context)
                if section_context:
                    context_blocks.append(section_context)
                context_blocks.append(f"CONVERSATION CONTEXT:\n{conversation_history}")
                
                full_context = "\n\n".join(context_blocks)
                
                formal_prompt = f"""{formal_prompt_template}

{full_context}

Write the section now."""
                
                # 🔍 DEBUG: Log the complete prompt being sent
                logger.info("="*80)
                logger.info("🔍 DEBUG: DRAFT FORMAL SECTION TOOL CALLED")
                logger.info("="*80)
                logger.info(f"Agent Type: {self.agent_type}")
                logger.info(f"Prompt Template File: {prompt_file}")
                logger.info(f"Trial context: {len(trial_context)} chars" if trial_context else "No trial context")
                logger.info(f"Deliverable context: {len(deliverable_context)} chars" if deliverable_context else "No deliverable context")
                logger.info(f"Section context: {len(section_context)} chars" if section_context else "No section context")
                logger.info("--- COMPLETE PROMPT BEING SENT TO LLM ---")
                logger.info(formal_prompt[:2000])  # First 2000 chars
                if len(formal_prompt) > 2000:
                    logger.info(f"... (truncated, total length: {len(formal_prompt)} chars)")
                logger.info("="*80)
                
                # Determine system prompt based on agent type
                if self.agent_type.startswith("csr_"):
                    section_name = self.agent_type.replace("csr_", "").replace("_", " ").title()
                    sys_prompt = (
                        f"You are an expert CSR writer specializing in ICH E3-compliant Clinical Study Reports. "
                        f"You are writing the {section_name} section. "
                        f"Write in formal, regulatory-appropriate language."
                    )
                else:
                    section_name = self.agent_type.replace("_", " ").title()
                    sys_prompt = (
                        f"You are a senior regulatory affairs consultant specializing in FDA/EMA-compliant "
                        f"clinical trial protocol development. You are writing the {section_name} section. "
                        f"Write in formal, regulatory-appropriate language suitable for regulatory submission."
                    )
                
                # 🔍 DEBUG: Log the system prompt
                logger.info("--- SYSTEM PROMPT ---")
                logger.info(sys_prompt)
                logger.info("="*80)
                
                # Create a temporary agent instance specifically for formal writing (output: str)
                is_bedrock, bedrock_model = get_bedrock_model_config(ctx.deps.config.model_path)
                
                if is_bedrock:
                    formal_agent = Agent(
                        model=bedrock_model,
                        output_type=str,
                        retries=2,
                        system_prompt=sys_prompt
                    )
                else:
                    formal_agent = Agent(
                        model=ctx.deps.config.model_path,
                        output_type=str,
                        retries=2,
                        system_prompt=sys_prompt
                    )
                
                # Run the formal drafting agent
                result = await formal_agent.run(formal_prompt)
                
                # 🔍 DEBUG: Log the raw LLM response
                logger.info("="*80)
                logger.info("🔍 DEBUG: LLM RESPONSE RECEIVED")
                logger.info("="*80)
                llm_output = result.output if hasattr(result, 'output') else str(result)
                logger.info(f"Response Length: {len(llm_output)} characters")
                logger.info("--- FULL LLM RESPONSE ---")
                logger.info(llm_output)
                logger.info("="*80)
                
                # Check if References section exists
                has_references = "References:" in llm_output or "REFERENCES:" in llm_output
                logger.info(f"✓ Has 'References:' section: {has_references}")
                
                # Check for inline citations
                import re
                citations = re.findall(r'\[\d+\]', llm_output)
                logger.info(f"✓ Found inline citations: {len(citations)} instances - {citations[:10] if citations else 'None'}")
                logger.info("="*80)
                
                logger.info("Successfully generated formal section")
                return llm_output
                
            except Exception as e:
                logger.error(f"Failed to draft formal section: {e}", exc_info=True)
                return f"Error generating formal section: {str(e)}"
    
    async def register_tools(self):
        """Register agent-specific tools. Must be implemented by subclass."""
        raise NotImplementedError(f"{self.__class__.__name__} must implement register_tools()")
    
    async def prepare_conversation_history_context(
        self,
        conversation_id: int,
        db_session: AsyncSession
    ) -> tuple[str, Dict[str, Any]]:
        """Prepare conversation history as context string for agent."""
        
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
        # For summarization: track range of messages actually being summarized
        if latest_summary:
            # Rolling summary: preserve start from previous summary, extend to latest message
            start_message_index = latest_summary.start_message_id
            last_message_index = messages[-1].id if messages else latest_summary.end_message_id
            message_count = len(messages)  # Count of NEW messages in this summary version
        else:
            # First summary: range is all messages
            start_message_index = messages[0].id if messages else None
            last_message_index = messages[-1].id if messages else None
            message_count = len(messages)
        
        metadata = {
            "start_message_index": start_message_index,
            "last_message_index": last_message_index,
            "summary_version": summary_version,
            "message_count": message_count,
            "has_summary": latest_summary is not None
        }
        
        # Build context string
        if latest_summary and messages:
            # Include summary with structured metadata
            context_parts.extend([
                "=== CONVERSATION SUMMARY ===",
                latest_summary.content,
                ""
            ])
            
            # Add structured metadata if available
            if latest_summary.key_topics:
                context_parts.extend([
                    "Key Topics Discussed:",
                    ", ".join(latest_summary.key_topics) if isinstance(latest_summary.key_topics, list) else str(latest_summary.key_topics),
                    ""
                ])
            
            if latest_summary.important_facts:
                context_parts.extend([
                    "Important Facts & Decisions:",
                    "\n".join(f"  • {fact}" for fact in latest_summary.important_facts) if isinstance(latest_summary.important_facts, list) else str(latest_summary.important_facts),
                    ""
                ])
            
            if latest_summary.user_preferences:
                context_parts.extend([
                    "User Preferences & Constraints:",
                    str(latest_summary.user_preferences),
                    ""
                ])
            
            context_parts.append("=== RECENT MESSAGES SINCE SUMMARY ===")
            
        elif latest_summary:
            # Summary only, no new messages
            context_parts.extend([
                "=== CONVERSATION SUMMARY ===",
                latest_summary.content,
                ""
            ])
            
            # Add structured metadata if available
            if latest_summary.key_topics:
                context_parts.extend([
                    "Key Topics Discussed:",
                    ", ".join(latest_summary.key_topics) if isinstance(latest_summary.key_topics, list) else str(latest_summary.key_topics),
                    ""
                ])
            
            if latest_summary.important_facts:
                context_parts.extend([
                    "Important Facts & Decisions:",
                    "\n".join(f"  • {fact}" for fact in latest_summary.important_facts) if isinstance(latest_summary.important_facts, list) else str(latest_summary.important_facts),
                    ""
                ])
            
            if latest_summary.user_preferences:
                context_parts.extend([
                    "User Preferences & Constraints:",
                    str(latest_summary.user_preferences),
                    ""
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
    
    async def _format_trial_context(self, deliverable_id: int, db_session: AsyncSession) -> str:
        """Format trial-level metadata (title, conditions) for agent context."""
        trial_info = await get_trial_context_for_deliverable(db_session, deliverable_id)
        
        if not trial_info:
            return ""
        
        context_parts = ["=== TRIAL BACKGROUND INFORMATION ==="]
        
        if trial_info.get("title"):
            context_parts.append(f"\nTrial Title: {trial_info['title']}")
        
        if trial_info.get("conditions"):
            context_parts.append(f"\nConditions: {', '.join(trial_info['conditions'])}")
        
        return "\n".join(context_parts)
    
    async def _format_deliverable_context(self, deliverable_id: int, db_session: AsyncSession) -> str:
        """Format deliverable-specific context entries for agent context."""
        deliverable_info = await get_deliverable_context(db_session, deliverable_id)
        
        if not deliverable_info:
            return ""
        
        context_parts = ["=== DELIVERABLE CONTEXT ==="]
        for ctx in deliverable_info:
            context_parts.append(f"\n[{ctx['type'].upper()}]")
            context_parts.append(ctx['content'])
        
        return "\n".join(context_parts)
    
    async def _format_section_context(self, section_id: int, db_session: AsyncSession) -> str:
        """Format section-specific context entries for agent context."""
        section_info = await get_section_context(db_session, section_id)
        
        if not section_info:
            return ""
        
        context_parts = ["=== SECTION SPECIFIC INSTRUCTIONS ==="]
        for info in section_info:
            context_parts.append(f"\n[{info['type'].upper()}]")
            context_parts.append(info['content'])
        
        return "\n".join(context_parts)
    
    async def generate_contextual_greeting(
        self,
        db_session: AsyncSession,
        deliverable_id: int,
        section_id: int
    ) -> Dict[str, Any]:
        """
        Generate a context-aware initial greeting by analyzing trial and section background.
        
        This method:
        1. Fetches trial and section background information
        2. Creates agent instance with dependencies
        3. Uses agent to analyze context and generate personalized greeting
        4. Returns greeting with follow-up questions and references
        
        Args:
            db_session: Database session
            deliverable_id: Deliverable ID
            section_id: Section ID
            
        Returns:
            Dict with:
                - message: Context-aware greeting message
                - follow_up_questions: List of suggested questions
                - references_list: List of references used
                - token_count: Output token count
        """
        logger.info(f"Generating contextual greeting for {self.agent_type}")
        
        # Fetch background information at all hierarchy levels
        trial_info = await get_trial_context_for_deliverable(db_session, deliverable_id)
        deliverable_info = await get_deliverable_context(db_session, deliverable_id)
        section_info = await get_section_context(db_session, section_id)
        
        # Build context string
        context_parts = []
        
        if trial_info:
            context_parts.append("=== TRIAL BACKGROUND ===")
            if trial_info.get("title"):
                context_parts.append(f"Trial Title: {trial_info['title']}")
            if trial_info.get("conditions"):
                context_parts.append(f"Conditions: {', '.join(trial_info['conditions'])}")
        
        if deliverable_info:
            context_parts.append("\n=== DELIVERABLE CONTEXT ===")
            for ctx in deliverable_info:
                context_parts.append(f"\n[{ctx['type'].upper()}]")
                context_parts.append(ctx['content'])
        
        if section_info:
            context_parts.append("\n=== SECTION CONTEXT ===")
            for info in section_info:
                context_parts.append(f"\n[{info['type'].upper()}]")
                context_parts.append(info['content'])
        
        background_context = "\n".join(context_parts) if context_parts else None
        
        # Create agent instance
        kb_service = KnowledgeBaseService(db_session, deliverable_id=deliverable_id, section_id=section_id)
        agent, deps, _ = await create_agent_with_config(
            agent_instance=self,
            db_session=db_session,
            deliverable_id=deliverable_id,
            section_id=section_id,
            conversation_id=None,  # No history for greeting
            knowledge_base_service=kb_service
        )
        
        # Build prompt
        prompt = self._build_greeting_prompt(background_context)
        
        # Generate greeting with tool limits
        try:
            result = await agent.run(
                prompt,
                deps=deps,
                usage_limits=UsageLimits(tool_calls_limit=2)  # Max 2 tool calls
            )
            
            # Extract token count from usage
            output_token_count = None
            if hasattr(result, 'usage'):
                usage = result.usage()
                output_token_count = usage.output_tokens
            
            # Agent uses str output type, so output is plain text
            greeting_text = result.output if hasattr(result, 'output') else str(result)
            
            # Extract follow-up questions from display_follow_up_questions tool call
            follow_up_questions = []
            try:
                for msg in result.all_messages():
                    if hasattr(msg, 'parts'):
                        for part in msg.parts:
                            if hasattr(part, 'tool_name') and part.tool_name == TOOL_NAME_FOLLOW_UP_QUESTIONS:
                                content = getattr(part, 'content', None)
                                if isinstance(content, dict):
                                    follow_up_questions = content.get('questions', [])
                                elif isinstance(content, str):
                                    import json
                                    try:
                                        data = json.loads(content)
                                        follow_up_questions = data.get('questions', [])
                                    except (json.JSONDecodeError, ValueError):
                                        pass
            except Exception as e:
                logger.warning(f"Failed to extract follow-up questions from greeting: {e}")
            
            # Extract inline citations from greeting text
            references_list = []
            try:
                from _agents.utils_citations import extract_inline_citations
                cleaned_text, references_list = extract_inline_citations(greeting_text)
                if references_list:
                    greeting_text = cleaned_text
            except Exception as e:
                logger.warning(f"Failed to extract citations from greeting: {e}")
            
            return {
                "message": greeting_text,
                "follow_up_questions": follow_up_questions,
                "references_list": references_list,
                "token_count": output_token_count
            }
            
        except Exception as e:
            logger.error(f"Agent run failed during greeting generation: {e}", exc_info=True)
            raise
    
    def _build_greeting_prompt(self, background_context: Optional[str]) -> str:
        """
        Build the prompt for generating a contextual greeting with empowering follow-up questions.
        
        Loads section-specific greeting instructions from a text file in the _prompts folder.
        File naming convention: {agent_type}_greeting.txt
        """
        # Determine the agent's module path (protocol or csr)
        agent_file = Path(__file__).parent / self.agent_type.replace("_", "/")  # Not ideal, but we need a better way
        
        # Try to determine the agent category from agent_type
        # agent_type examples: "full_protocol_objectives_endpoints", "synopsis", etc.
        # We need to know if it's protocol or csr
        
        # Get the actual agent class file location
        import inspect
        agent_class_file = inspect.getfile(self.__class__)
        agent_dir = Path(agent_class_file).parent
        prompts_dir = agent_dir / "_prompts"
        
        # Construct prompt file path
        prompt_file = prompts_dir / f"{self.agent_type}_greeting.txt"
        
        try:
            with open(prompt_file, 'r', encoding='utf-8') as f:
                base_instruction = f.read().strip()
        except FileNotFoundError:
            logger.warning(f"Greeting prompt file not found: {prompt_file}. Using generic prompt.")
            base_instruction = """You are starting a new conversation to help develop a section of a clinical trial document.

Your task is to:
1. Review the trial background and section information provided below
2. Provide a warm, professional greeting
3. Briefly acknowledge key aspects of the trial (in 1-2 sentences)
4. Share your initial observations or considerations
    - Base observations on regulatory principles and best practices
    - Frame potential optimization opportunities as areas to explore together
5. Suggest 2-3 intelligent follow-up questions by calling the `display_follow_up_questions` tool
    - Do NOT write the questions inline in your message
    - The tool will render them as interactive buttons for the user

Keep your response conversational. Show expertise through insightful observations while being helpful and approachable."""
        
        if background_context:
            return f"""{base_instruction}

{background_context}

Generate your initial greeting now:"""
        else:
            return f"""{base_instruction}

NOTE: No background information was provided. Give a general greeting, ask the user to share information about their trial, and suggest they could ask you about common challenges in this section's development.

Generate your initial greeting now:"""


class OrchestratorDeps(BaseModel):
    """Dependencies injected into orchestrator agents."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    config: Any  # CachedAgentConfig — avoid circular import
    knowledge_base_service: KnowledgeBaseService
    db_session: AsyncSession

    deliverable_id: int
    section_id: int
    section_uq_id: Optional[str] = None

    conversation_id: Optional[int] = None
    conversation_history: Optional[str] = None

    # Optional callback for real-time specialist tool streaming.
    # Signature: async def ws_send(event: dict) -> None
    ws_send: Optional[Any] = None


async def _prepare_conversation_history(
    conversation_id: int,
    db_session: AsyncSession,
) -> str:
    """Load recent messages (+ optional summary) for an orchestrator agent."""
    context_parts: list[str] = []

    # Latest summary
    summary_stmt = (
        select(ConversationSummary)
        .where(ConversationSummary.conversation_id == conversation_id)
        .order_by(desc(ConversationSummary.created_at))
        .limit(1)
    )
    result = await db_session.execute(summary_stmt)
    latest_summary = result.scalar_one_or_none()

    if latest_summary:
        # Messages after the summary
        ts_stmt = select(ConversationMessage.created_at).where(
            ConversationMessage.id == latest_summary.end_message_id
        )
        ts_result = await db_session.execute(ts_stmt)
        last_ts = ts_result.scalar()
        msg_stmt = (
            select(ConversationMessage)
            .where(
                ConversationMessage.conversation_id == conversation_id,
                ConversationMessage.created_at > last_ts,
                ConversationMessage.message_type.in_(['user_input', 'agent_final']),
            )
            .order_by(ConversationMessage.created_at)
        )
        context_parts += [
            "=== CONVERSATION SUMMARY ===",
            latest_summary.content,
            "=== RECENT MESSAGES SINCE SUMMARY ===",
        ]
    else:
        msg_stmt = (
            select(ConversationMessage)
            .where(
                ConversationMessage.conversation_id == conversation_id,
                ConversationMessage.message_type.in_(['user_input', 'agent_final']),
            )
            .order_by(ConversationMessage.created_at)
        )
        context_parts.append("=== CONVERSATION HISTORY ===")

    msg_result = await db_session.execute(msg_stmt)
    messages = msg_result.scalars().all()
    for msg in messages:
        role = "User" if msg.role == "user" else "Assistant"
        context_parts.append(f"\n{role}: {msg.content}")

    return "\n".join(context_parts)


async def create_orchestrator_with_config(
    config: Any,  # CachedAgentConfig
    db_session: AsyncSession,
    deliverable_id: int,
    section_id: int,
    section_uq_id: Optional[str] = None,
    conversation_id: Optional[int] = None,
    knowledge_base_service: Optional[KnowledgeBaseService] = None,
    ws_send: Optional[Any] = None,
) -> tuple[Agent, OrchestratorDeps]:
    """
    Build a Pydantic-AI Agent from a CachedAgentConfig with dynamic context instructions.

    Returns (agent, deps) ready for agent.run(message, deps=deps).
    The agent is freshly created each call (stateless — no cached instance).
    """
    if knowledge_base_service is None:
        knowledge_base_service = KnowledgeBaseService(
            db_session=db_session,
            deliverable_id=deliverable_id,
            section_id=section_id,
        )

    conversation_history: Optional[str] = None
    if conversation_id:
        conversation_history = await _prepare_conversation_history(conversation_id, db_session)

    deps = OrchestratorDeps(
        config=config,
        knowledge_base_service=knowledge_base_service,
        db_session=db_session,
        deliverable_id=deliverable_id,
        section_id=section_id,
        section_uq_id=section_uq_id,
        conversation_id=conversation_id,
        conversation_history=conversation_history,
        ws_send=ws_send,
    )

    is_bedrock, bedrock_model = get_bedrock_model_config(config.model_path)
    agent: Agent = Agent(
        model=bedrock_model if is_bedrock else config.model_path,
        system_prompt=config.system_prompt,
        deps_type=OrchestratorDeps,
        output_type=str,
        retries=2,
    )

    # --- Dynamic instructions ---

    @agent.instructions
    async def _add_background(ctx: RunContext[OrchestratorDeps]) -> str:
        trial_ctx = await _fmt_trial_context(ctx.deps.deliverable_id, ctx.deps.db_session)
        deliv_ctx = await _fmt_deliverable_context(ctx.deps.deliverable_id, ctx.deps.db_session)
        sec_ctx = await _fmt_section_context(ctx.deps.section_id, ctx.deps.db_session)
        parts = [c for c in [trial_ctx, deliv_ctx, sec_ctx] if c]
        return "\n\n".join(parts) if parts else ""

    @agent.instructions
    async def _add_conversation(ctx: RunContext[OrchestratorDeps]) -> str:
        history = ctx.deps.conversation_history or ""
        if not history.strip():
            return ""
        return (
            f"=== CONVERSATION CONTEXT ===\n{history}\n\n"
            "=== YOUR ROLE ===\n"
            "Continue this conversation naturally. Build on what has been discussed. "
            "Reference previous decisions when relevant."
        )

    # --- Common tools ---

    @agent.tool(retries=1)
    async def get_knowledge_context(
        ctx: RunContext[OrchestratorDeps],
        query: str,
        max_results: int = 3,
    ) -> list[dict]:
        """Search the knowledge base for evidence-based recommendations (max 1 call per turn)."""
        try:
            results = await ctx.deps.knowledge_base_service.get_knowledge_context(
                query=query, k=max_results, min_similarity=20
            )
            return results or []
        except Exception as exc:
            logger.error(f"KB search failed: {exc}", exc_info=True)
            return []

    @agent.tool
    async def display_follow_up_questions(
        ctx: RunContext[OrchestratorDeps],
        questions: list[str],
    ) -> dict:
        """Suggest 2-3 questions the user could ask to deepen understanding."""
        return {"type": "follow_up_questions", "questions": questions}

    # --- Specialist tools (loaded dynamically from DB) ---

    config_manager = AgentConfigManager(db_session)
    agent_tools = await config_manager.get_agent_tools(config.agent_type)

    for tc in agent_tools:
        if tc.tool_category != 'specialist':
            continue

        def _make_specialist_tool(tool_cfg):
            tool_model_path = tool_cfg.model_path or config.model_path
            tool_system_prompt = (
                tool_cfg.system_prompt
                or f"You are a specialist for {tool_cfg.tool_name.replace('_', ' ')}."
            )
            tool_description = tool_cfg.description or f"Specialist: {tool_cfg.tool_name}"

            # Resolve model once at registration time, not on every invocation
            _is_bedrock, _bedrock_model = get_bedrock_model_config(tool_model_path)
            _tool_model = _bedrock_model if _is_bedrock else tool_model_path
            _model_settings: dict = build_model_settings(
                model_path=tool_model_path,
                max_output_tokens=tool_cfg.max_output_tokens,
                temperature=tool_cfg.temperature if tool_cfg.temperature is not None else 0.0,
            )

            async def _specialist(ctx: RunContext[OrchestratorDeps], query: str) -> str:
                temp_agent: Agent = Agent(
                    model=_tool_model,
                    system_prompt=tool_system_prompt,
                    deps_type=OrchestratorDeps,
                    output_type=str,
                    retries=2,
                )

                @temp_agent.tool(retries=1)
                async def get_knowledge_context(
                    ctx2: RunContext[OrchestratorDeps],
                    query: str,
                    max_results: int = 3,
                ) -> list[dict]:
                    """Search the knowledge base for evidence-based recommendations."""
                    try:
                        results = await ctx2.deps.knowledge_base_service.get_knowledge_context(
                            query=query, k=max_results, min_similarity=20
                        )
                        return results or []
                    except Exception as exc:
                        logger.error(f"KB search in specialist tool failed: {exc}", exc_info=True)
                        return []

                @temp_agent.tool
                async def display_follow_up_questions(
                    ctx2: RunContext[OrchestratorDeps],
                    questions: list[str],
                ) -> dict:
                    """Suggest follow-up questions."""
                    return {"type": "follow_up_questions", "questions": questions}

                trial_ctx = await _fmt_trial_context(ctx.deps.deliverable_id, ctx.deps.db_session)
                deliv_ctx = await _fmt_deliverable_context(ctx.deps.deliverable_id, ctx.deps.db_session)
                sec_ctx = await _fmt_section_context(ctx.deps.section_id, ctx.deps.db_session)
                conv_history = ctx.deps.conversation_history or ""

                context_parts = [c for c in [trial_ctx, deliv_ctx, sec_ctx] if c]
                if conv_history.strip():
                    context_parts.append(f"=== CONVERSATION HISTORY ===\n{conv_history}")

                full_prompt = "\n\n".join(context_parts) + f"\n\n=== USER REQUEST ===\n{query}"

                ws_send = ctx.deps.ws_send

                # Notify caller that this specialist tool is running
                if ws_send:
                    await ws_send({
                        "type": "SPECIALIST_TOOL_CALL",
                        "tool_name": tool_cfg.tool_name,
                        "query": query,
                    })

                # Stream specialist output in real-time so the client sees
                # incremental text instead of a silent multi-minute wait.
                result_text = ""
                try:
                    async with temp_agent.run_stream(
                        full_prompt, deps=ctx.deps, model_settings=_model_settings
                    ) as streamed:
                        async for delta in streamed.stream_text(delta=True):
                            result_text += delta
                            if ws_send:
                                await ws_send({
                                    "type": "SPECIALIST_TEXT_DELTA",
                                    "tool_name": tool_cfg.tool_name,
                                    "delta": delta,
                                })
                except Exception as _stream_exc:
                    # Always emit SPECIALIST_TOOL_RESULT so agent_parts in
                    # chat_service stays balanced (TOOL_CALL + TOOL_RESULT).
                    # Include whatever partial text was streamed before the error.
                    logger.error(
                        "Specialist '%s' stream failed after %d chars: %s",
                        tool_cfg.tool_name, len(result_text), _stream_exc,
                    )
                    if ws_send:
                        await ws_send({
                            "type": "SPECIALIST_TOOL_RESULT",
                            "tool_name": tool_cfg.tool_name,
                            "content": result_text,
                        })
                    raise

                if ws_send:
                    await ws_send({
                        "type": "SPECIALIST_TOOL_RESULT",
                        "tool_name": tool_cfg.tool_name,
                        "content": result_text,
                    })

                return result_text

            _specialist.__name__ = tool_cfg.tool_name
            _specialist.__doc__ = tool_description
            return _specialist

        agent.tool(_make_specialist_tool(tc))
        logger.debug(f"Registered specialist tool '{tc.tool_name}' on orchestrator")

    logger.info(
        f"Created orchestrator agent for deliverable {deliverable_id}, section {section_id} "
        f"with {sum(1 for t in agent_tools if t.tool_category == 'specialist')} specialist tool(s)"
    )
    return agent, deps


# ---------------------------------------------------------------------------
# Shared context-formatting helpers (used by both BaseSectionAgent methods
# and the standalone orchestrator above to avoid duplication).
# ---------------------------------------------------------------------------

async def _fmt_trial_context(deliverable_id: int, db_session: AsyncSession) -> str:
    trial_info = await get_trial_context_for_deliverable(db_session, deliverable_id)
    if not trial_info:
        return ""
    parts = ["=== TRIAL BACKGROUND INFORMATION ==="]
    if trial_info.get("title"):
        parts.append(f"\nTrial Title: {trial_info['title']}")
    if trial_info.get("conditions"):
        parts.append(f"\nConditions: {', '.join(trial_info['conditions'])}")
    return "\n".join(parts)


async def _fmt_deliverable_context(deliverable_id: int, db_session: AsyncSession) -> str:
    deliverable_info = await get_deliverable_context(db_session, deliverable_id)
    if not deliverable_info:
        return ""
    parts = ["=== DELIVERABLE CONTEXT ==="]
    for ctx in deliverable_info:
        parts.append(f"\n[{ctx['type'].upper()}]")
        parts.append(ctx["content"])
    return "\n".join(parts)


async def _fmt_section_context(section_id: int, db_session: AsyncSession) -> str:
    section_info = await get_section_context(db_session, section_id)
    if not section_info:
        return ""
    parts = ["=== SECTION SPECIFIC INSTRUCTIONS ==="]
    for info in section_info:
        parts.append(f"\n[{info['type'].upper()}]")
        parts.append(info["content"])
    return "\n".join(parts)


async def create_agent_with_config(
    agent_instance: BaseSectionAgent,
    db_session: AsyncSession,
    deliverable_id: int,
    section_id: int,
    conversation_id: int = None,
    knowledge_base_service: KnowledgeBaseService = None
) -> tuple[Agent, SectionAgentDeps, Dict[str, Any]]:
    """Create a fully configured agent with all dependencies."""
    try:
        config_manager = AgentConfigManager(db_session)
        config = await config_manager.get_agent_config(
            deliverable_id=deliverable_id,
            agent_type=agent_instance.agent_type,
            section_id=section_id
        )
        
        if knowledge_base_service is None:
            knowledge_base_service = KnowledgeBaseService(
                db_session=db_session,
                deliverable_id=deliverable_id,
                section_id=section_id,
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
            deliverable_id=deliverable_id,
            section_id=section_id,
            conversation_id=conversation_id,
            conversation_history=conversation_history
        )
        
        agent, summary_metadata = await agent_instance.get_configured_agent(deps)
        
        logger.info(f"Created {agent_instance.agent_type} agent for deliverable {deliverable_id}")
        return agent, deps, summary_metadata
        
    except Exception as e:
        logger.error(f"Failed to create agent: {e}", exc_info=True)
        raise AgentConfigurationError(f"Could not configure {agent_instance.agent_type} agent: {str(e)}")
