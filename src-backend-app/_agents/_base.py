"""
Base classes for section agents.

Core responsibilities:
- BaseSectionAgent: base class for all section-specific agents
- SectionAgentDeps: dependency injection model for section agents
- create_agent_with_config(): factory for configured section agents

Orchestrator-related code lives in _orchestrator.py.
Constants live in _constants.py.
Context formatters live in _context.py.
"""
import logging
from pathlib import Path
from typing import Dict, Any, Optional

from pydantic_ai import Agent, RunContext, UsageLimits
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc

from common.sqlalchemy_models.my_trials._agent.chat import ConversationSummary, ConversationMessage
from _agents._agent_config import AgentConfigManager, AgentRuntimeConfig, AgentConfigurationError
from _agents._constants import (
    TOOL_NAME_KNOWLEDGE_CONTEXT,
    TOOL_NAME_FOLLOW_UP_QUESTIONS,
    MAX_MESSAGES_WITH_SUMMARY,
    MAX_MESSAGES_NO_SUMMARY,
    CONTEXT_MESSAGE_TYPES,
)
from _agents._context import fmt_trial_context, fmt_deliverable_context, fmt_section_context
from my_trials._util.utils_knowledge_base import KnowledgeBaseService
from my_trials._util.utils_conversation import (
    get_trial_context_for_deliverable,
    get_deliverable_context,
    get_section_context,
)
from common.utils.util_ml import get_bedrock_model_config


logger = logging.getLogger(__name__)


class SectionAgentDeps(BaseModel):
    """Dependencies injected into all section agents."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    config: AgentRuntimeConfig
    knowledge_base_service: KnowledgeBaseService
    db_session: AsyncSession

    deliverable_id: int
    section_id: int

    conversation_id: Optional[int] = None
    conversation_history: Optional[str] = None


class BaseSectionAgent:
    """
    Base class for all section agents (conversation summary, doc generation, etc.).

    Subclasses implement register_tools() to add agent-specific tools.
    """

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
        deps: SectionAgentDeps,
    ) -> tuple[Agent, Dict[str, Any]]:
        """Get or create configured pydantic-ai agent instance."""
        if self._agent_instance is None:
            is_bedrock, bedrock_model = get_bedrock_model_config(deps.config.model_path)
            if is_bedrock:
                self._agent_instance = Agent(
                    model=bedrock_model,
                    system_prompt=deps.config.system_prompt,
                    deps_type=SectionAgentDeps,
                    output_type=self.output_type,
                    retries=2,
                )
            else:
                self._agent_instance = Agent(
                    model=deps.config.model_path,
                    system_prompt=deps.config.system_prompt,
                    deps_type=SectionAgentDeps,
                    output_type=self.output_type,
                    retries=2,
                )

            self._register_dynamic_instructions()
            self._register_common_tools()
            await self.register_tools()
            logger.info(f"Created {self.agent_type} agent with {deps.config.model_name}")

        summary_metadata = {
            "start_message_index": None,
            "last_message_index": None,
            "summary_version": 0,
            "message_count": 0,
            "has_summary": False,
        }

        if deps.conversation_id:
            _, history_metadata = await self.prepare_conversation_history_context(
                deps.conversation_id, deps.db_session
            )
            summary_metadata = history_metadata

        return self._agent_instance, summary_metadata

    def _register_dynamic_instructions(self):
        """Register dynamic instructions following pydantic-ai's recommended pattern."""

        @self._agent_instance.instructions
        async def add_trial_deliverable_section_background(ctx: RunContext[SectionAgentDeps]) -> str:
            """Add complete background: trial, deliverable, and section context."""
            trial_ctx = await self._format_trial_context(ctx.deps.deliverable_id, ctx.deps.db_session)
            deliverable_ctx = await self._format_deliverable_context(ctx.deps.deliverable_id, ctx.deps.db_session)
            section_ctx = await self._format_section_context(ctx.deps.section_id, ctx.deps.db_session)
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
            """Provide factual conversation state information."""
            conversation_history = ctx.deps.conversation_history or ""
            history_length = len(conversation_history)
            user_messages = conversation_history.count("User:")
            return f"""
=== CONVERSATION STATE METADATA ===

**Conversation History Length:** {history_length} characters
**Approximate Message Exchanges:** {user_messages}
**History Available:** {'Yes' if history_length > 100 else 'No (new conversation)'}

Note: Use your system prompt's phase transition rules (based on content gathered, not message counts) to determine your current phase and appropriate behavior.
"""

    def _register_common_tools(self):
        """Register common tools available to all agents."""
        from pydantic import Field

        @self._agent_instance.tool(retries=1)
        async def get_knowledge_context(
            ctx: RunContext[SectionAgentDeps],
            query: str = Field(description="Search query for regulatory guidance, trial precedents, or domain-specific recommendations"),
            max_results: int = Field(default=3, ge=1, le=5, description="Number of results (1-5)"),
        ) -> list[dict]:
            """
            Search knowledge base for evidence-based recommendations.

            Use when user asks about regulatory guidance (FDA, EMA, ICH),
            examples from similar trials, best practices, or domain-specific requirements.
            Returns documents with title, summary, similarity score, source type.
            """
            try:
                logger.info(f"KB search: '{query[:50]}...', max={max_results}")
                results = await ctx.deps.knowledge_base_service.get_knowledge_context(
                    query=query, k=max_results, min_similarity=20
                )
                logger.info(f"Found {len(results)} docs" if results else "No results")
                return results
            except Exception as e:
                logger.error(f"KB search failed: {e}", exc_info=True)
                return []

        @self._agent_instance.tool
        async def display_follow_up_questions(
            ctx: RunContext[SectionAgentDeps],
            questions: list[str],
        ) -> dict:
            """
            Suggest 2-3 intelligent questions the USER could ask the AGENT.

            Call at the END of your response. Phrase questions FROM the user TO you.
            """
            return {"type": "follow_up_questions", "questions": questions}

        # NOTE: draft_formal_section was removed. Section drafting is handled by
        # specialist tools on the orchestrator (DB-driven, loaded dynamically).
        # BaseSectionAgent subclasses (conversation_summary, doc generation) don't
        # need a drafting tool — they have their own structured output types.

    async def register_tools(self):
        """Register agent-specific tools. Must be implemented by subclass."""
        raise NotImplementedError(f"{self.__class__.__name__} must implement register_tools()")

    async def prepare_conversation_history_context(
        self,
        conversation_id: int,
        db_session: AsyncSession,
    ) -> tuple[str, Dict[str, Any]]:
        """Prepare conversation history as context string for agent."""
        context_parts = []
        latest_summary = await self._get_latest_summary(conversation_id, db_session)
        summary_version = latest_summary.version if latest_summary else 0

        if latest_summary:
            last_msg_stmt = select(ConversationMessage.created_at).where(
                ConversationMessage.id == latest_summary.end_message_id
            )
            result = await db_session.execute(last_msg_stmt)
            last_msg_timestamp = result.scalar()

            stmt = (
                select(ConversationMessage)
                .where(
                    ConversationMessage.conversation_id == conversation_id,
                    ConversationMessage.created_at > last_msg_timestamp,
                    ConversationMessage.message_type.in_(CONTEXT_MESSAGE_TYPES),
                )
                .order_by(desc(ConversationMessage.created_at))
                .limit(MAX_MESSAGES_WITH_SUMMARY)
            )
        else:
            stmt = (
                select(ConversationMessage)
                .where(
                    ConversationMessage.conversation_id == conversation_id,
                    ConversationMessage.message_type.in_(CONTEXT_MESSAGE_TYPES),
                )
                .order_by(desc(ConversationMessage.created_at))
                .limit(MAX_MESSAGES_NO_SUMMARY)
            )

        result = await db_session.execute(stmt)
        messages = list(reversed(result.scalars().all()))

        if latest_summary:
            start_message_index = latest_summary.start_message_id
            last_message_index = messages[-1].id if messages else latest_summary.end_message_id
            message_count = len(messages)
        else:
            start_message_index = messages[0].id if messages else None
            last_message_index = messages[-1].id if messages else None
            message_count = len(messages)

        metadata = {
            "start_message_index": start_message_index,
            "last_message_index": last_message_index,
            "summary_version": summary_version,
            "message_count": message_count,
            "has_summary": latest_summary is not None,
        }

        if latest_summary and messages:
            context_parts.extend([
                "=== CONVERSATION SUMMARY ===",
                latest_summary.content,
                "",
            ])
            if latest_summary.key_topics:
                context_parts.extend([
                    "Key Topics Discussed:",
                    ", ".join(latest_summary.key_topics) if isinstance(latest_summary.key_topics, list) else str(latest_summary.key_topics),
                    "",
                ])
            if latest_summary.important_facts:
                context_parts.extend([
                    "Important Facts & Decisions:",
                    "\n".join(f"  - {fact}" for fact in latest_summary.important_facts) if isinstance(latest_summary.important_facts, list) else str(latest_summary.important_facts),
                    "",
                ])
            if latest_summary.user_preferences:
                context_parts.extend([
                    "User Preferences & Constraints:",
                    str(latest_summary.user_preferences),
                    "",
                ])
            context_parts.append("=== RECENT MESSAGES SINCE SUMMARY ===")
        elif latest_summary:
            context_parts.extend([
                "=== CONVERSATION SUMMARY ===",
                latest_summary.content,
                "",
            ])
            if latest_summary.key_topics:
                context_parts.extend([
                    "Key Topics Discussed:",
                    ", ".join(latest_summary.key_topics) if isinstance(latest_summary.key_topics, list) else str(latest_summary.key_topics),
                    "",
                ])
            if latest_summary.important_facts:
                context_parts.extend([
                    "Important Facts & Decisions:",
                    "\n".join(f"  - {fact}" for fact in latest_summary.important_facts) if isinstance(latest_summary.important_facts, list) else str(latest_summary.important_facts),
                    "",
                ])
            if latest_summary.user_preferences:
                context_parts.extend([
                    "User Preferences & Constraints:",
                    str(latest_summary.user_preferences),
                    "",
                ])
        else:
            context_parts.append("=== CONVERSATION HISTORY ===")

        for msg in messages:
            role = "User" if msg.role == "user" else "Assistant"
            context_parts.append(f"\n{role}: {msg.content}")

        full_context = "\n".join(context_parts)
        logger.info(
            f"Prepared context: {metadata['message_count']} messages, "
            f"summary_v{summary_version}, has_summary={metadata['has_summary']}"
        )
        return full_context, metadata

    async def _get_latest_summary(
        self, conversation_id: int, db_session: AsyncSession
    ) -> Optional[ConversationSummary]:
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
        return await fmt_trial_context(deliverable_id, db_session)

    async def _format_deliverable_context(self, deliverable_id: int, db_session: AsyncSession) -> str:
        return await fmt_deliverable_context(deliverable_id, db_session)

    async def _format_section_context(self, section_id: int, db_session: AsyncSession) -> str:
        return await fmt_section_context(section_id, db_session)

    async def generate_contextual_greeting(
        self,
        db_session: AsyncSession,
        deliverable_id: int,
        section_id: int,
    ) -> Dict[str, Any]:
        """
        Generate a context-aware initial greeting by analyzing trial and section background.

        Returns dict with: message, follow_up_questions, references_list, token_count.
        """
        logger.info(f"Generating contextual greeting for {self.agent_type}")

        trial_info = await get_trial_context_for_deliverable(db_session, deliverable_id)
        deliverable_info = await get_deliverable_context(db_session, deliverable_id)
        section_info = await get_section_context(db_session, section_id)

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

        kb_service = KnowledgeBaseService(db_session, deliverable_id=deliverable_id, section_id=section_id)
        agent, deps, _ = await create_agent_with_config(
            agent_instance=self,
            db_session=db_session,
            deliverable_id=deliverable_id,
            section_id=section_id,
            conversation_id=None,
            knowledge_base_service=kb_service,
        )

        prompt = self._build_greeting_prompt(background_context)

        try:
            result = await agent.run(
                prompt,
                deps=deps,
                usage_limits=UsageLimits(tool_calls_limit=2),
            )

            output_token_count = None
            if hasattr(result, 'usage'):
                usage = result.usage()
                output_token_count = usage.output_tokens

            greeting_text = result.output if hasattr(result, 'output') else str(result)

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
                "token_count": output_token_count,
            }

        except Exception as e:
            logger.error(f"Agent run failed during greeting generation: {e}", exc_info=True)
            raise

    def _build_greeting_prompt(self, background_context: Optional[str]) -> str:
        """Build the prompt for generating a contextual greeting."""
        import inspect

        agent_class_file = inspect.getfile(self.__class__)
        agent_dir = Path(agent_class_file).parent
        prompts_dir = agent_dir / "_prompts"
        prompt_file = prompts_dir / f"{self.agent_type}_greeting.txt"

        try:
            with open(prompt_file, 'r', encoding='utf-8') as f:
                base_instruction = f.read().strip()
        except FileNotFoundError:
            logger.warning(f"Greeting prompt file not found: {prompt_file}. Using generic prompt.")
            base_instruction = (
                "You are starting a new conversation to help develop a section of a clinical trial document.\n\n"
                "Your task is to:\n"
                "1. Review the trial background and section information provided below\n"
                "2. Provide a warm, professional greeting\n"
                "3. Briefly acknowledge key aspects of the trial (in 1-2 sentences)\n"
                "4. Share your initial observations or considerations\n"
                "5. Suggest 2-3 intelligent follow-up questions by calling the `display_follow_up_questions` tool\n\n"
                "Keep your response conversational. Show expertise through insightful observations."
            )

        if background_context:
            return f"{base_instruction}\n\n{background_context}\n\nGenerate your initial greeting now:"
        else:
            return (
                f"{base_instruction}\n\n"
                "NOTE: No background information was provided. Give a general greeting, "
                "ask the user to share information about their trial.\n\n"
                "Generate your initial greeting now:"
            )


async def create_agent_with_config(
    agent_instance: BaseSectionAgent,
    db_session: AsyncSession,
    deliverable_id: int,
    section_id: int,
    conversation_id: int = None,
    knowledge_base_service: KnowledgeBaseService = None,
) -> tuple[Agent, SectionAgentDeps, Dict[str, Any]]:
    """Create a fully configured section agent with all dependencies."""
    try:
        config_manager = AgentConfigManager(db_session)
        config = await config_manager.get_agent_config(
            deliverable_id=deliverable_id,
            agent_type=agent_instance.agent_type,
            section_id=section_id,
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
            conversation_history=conversation_history,
        )

        agent, summary_metadata = await agent_instance.get_configured_agent(deps)
        logger.info(f"Created {agent_instance.agent_type} agent for deliverable {deliverable_id}")
        return agent, deps, summary_metadata

    except Exception as e:
        logger.error(f"Failed to create agent: {e}", exc_info=True)
        raise AgentConfigurationError(f"Could not configure {agent_instance.agent_type} agent: {str(e)}")
