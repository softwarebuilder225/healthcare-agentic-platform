"""
Conversation Summary Utilities

Handles all conversation summarization logic:
- Checking if summary is needed
- Creating summaries using ConversationSummaryAgent
- Managing summary metadata
- Background task integration
"""
import logging
import asyncio
from typing import Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from pydantic_ai import UsageLimits

from common.sqlalchemy_models.my_trials._agent.chat import Conversation, ConversationSummary, ConversationMessage
from common.models.my_trials.chat_models import ConversationSummaryResponse
from common.utils.util_ml import estimate_appr_token_count

logger = logging.getLogger(__name__)


async def should_create_summary(db_session: AsyncSession, conversation_id: int) -> bool:
    """
    Check if conversation needs summarization
    
    Args:
        db_session: Database session
        conversation_id: Conversation ID
        
    Returns:
        True if summary should be created
    """
    try:
        from my_trials._util.cached_agent_service import cached_agent_service

        query = select(
            Conversation.message_count,
            Conversation.total_tokens,
            Conversation.agent_id,
        ).where(Conversation.id == conversation_id)

        result = await db_session.execute(query)
        stats = result.first()

        if not stats:
            logger.warning(f"No conversation found for {conversation_id}")
            return False

        # Get context window from cached agent config (zero extra DB queries on cache hit)
        if not stats.agent_id:
            raise ValueError(f"Conversation {conversation_id} has no agent_id — cannot determine context window")

        agent_config = await cached_agent_service.get_agent_config(stats.agent_id, db_session)
        if not agent_config.max_tokens:
            raise ValueError(f"Agent '{stats.agent_id}' has no max_tokens configured — update agent_model_list")
        max_context = agent_config.max_tokens

        # Create summary when tokens exceed 75% of context window
        should_summarize = stats.total_tokens > max_context * 0.75

        if should_summarize:
            logger.info(
                f"Summarization needed for conversation {conversation_id}: "
                f"{stats.total_tokens} tokens > {max_context * 0.75} (75% of {max_context})"
            )

        return should_summarize

    except Exception as e:
        logger.error(f"Error checking summary need: {e}", exc_info=True)
        return False


async def create_conversation_summary(
    db_session: AsyncSession,
    deliverable_id: int,
    conversation_id: int,
    section_id: Optional[int]
) -> bool:
    """
    Create a summary for the conversation using ConversationSummaryAgent
    
    Args:
        db_session: Database session
        deliverable_id: Deliverable ID
        conversation_id: Conversation ID
        section_id: Section ID (None for research agent conversations)
        
    Returns:
        True if summary created successfully
    """
    from _agents._main import create_conversation_summary_agent
    from _agents._base import create_agent_with_config
    from _agents._runtime.conversation_summary.agent_conversation_summary import ConversationSummaryAgent
    from my_trials._util.utils_knowledge_base import KnowledgeBaseService
    
    try:
        logger.info(f"Creating summary for conversation {conversation_id}")
        
        # Create ConversationSummaryAgent directly (system tool, not user-facing)
        agent_class = create_conversation_summary_agent()
        
        kb_service = KnowledgeBaseService(db_session, deliverable_id=deliverable_id)
        
        # Get configured agent with conversation context
        agent, deps, summary_metadata = await create_agent_with_config(
            agent_instance=agent_class,
            db_session=db_session,
            deliverable_id=deliverable_id,
            section_id=section_id,
            conversation_id=conversation_id,
            knowledge_base_service=kb_service
        )
        
        # Run summarization
        result = await agent.run(
            "summarize the conversations", 
            deps=deps,
            usage_limits=UsageLimits(tool_calls_limit=1)
        )
        logger.info(f"Summarization completed for conversation {conversation_id}")
        
        # Parse response
        if not (hasattr(result, 'output') and isinstance(result.output, ConversationSummaryResponse)):
            logger.warning(f"Invalid summary response for conversation {conversation_id}")
            return False
        
        summary_response = result.output
        
        # Get actual token count from LLM usage (output tokens only - what goes into context)
        summary_token_count = None
        if hasattr(result, 'usage'):
            usage = result.usage()
            summary_token_count = usage.output_tokens
            logger.info(
                f"Summary token usage for conversation {conversation_id}: "
                f"output={usage.output_tokens}, input={usage.input_tokens}, total={usage.total_tokens}"
            )
        
        # Fallback to estimation if usage not available (shouldn't happen with Pydantic AI)
        if summary_token_count is None:
            logger.warning(f"No usage metadata available, estimating token count for conversation {conversation_id}")
            # Build the full context string as it will appear (matching _base.py format)
            context_parts = [summary_response.content]
            
            if summary_response.key_topics:
                topics_text = ", ".join(summary_response.key_topics) if isinstance(summary_response.key_topics, list) else str(summary_response.key_topics)
                context_parts.append(f"Key Topics Discussed:\n{topics_text}")
            
            if summary_response.important_facts:
                facts_text = "\n".join(f"  • {fact}" for fact in summary_response.important_facts) if isinstance(summary_response.important_facts, list) else str(summary_response.important_facts)
                context_parts.append(f"Important Facts & Decisions:\n{facts_text}")
            
            if summary_response.user_preferences:
                context_parts.append(f"User Preferences & Constraints:\n{str(summary_response.user_preferences)}")
            
            full_summary_text = "\n\n".join(context_parts)
            summary_token_count = estimate_appr_token_count(full_summary_text)
        
        logger.info(
            f"Summary token count for conversation {conversation_id}: {summary_token_count} tokens"
        )
        
        # Debug: Log the metadata
        logger.info(
            f"Summary metadata for conversation {conversation_id}: "
            f"start_msg={summary_metadata['start_message_index']}, "
            f"end_msg={summary_metadata['last_message_index']}, "
            f"count={summary_metadata['message_count']}, "
            f"version={summary_metadata['summary_version']}"
        )
        
        # Validate that we have valid message IDs (check for None, not falsy, as 0 could be valid)
        if summary_metadata["start_message_index"] is None or summary_metadata["last_message_index"] is None:
            logger.warning(f"Cannot create summary for conversation {conversation_id}: no messages to summarize")
            return False
        
        # Create summary record
        summary = ConversationSummary(
            conversation_id=conversation_id,
            content=summary_response.content,
            summary_type=summary_response.summary_type,
            key_topics=summary_response.key_topics,
            important_facts=summary_response.important_facts,
            user_preferences=summary_response.user_preferences,
            start_message_id=summary_metadata["start_message_index"],
            end_message_id=summary_metadata["last_message_index"],
            message_count=summary_metadata["message_count"],
            token_count=summary_token_count,
            version=summary_metadata["summary_version"] + 1
        )
        
        db_session.add(summary)
        await db_session.commit()
        await db_session.refresh(summary)
        
        # Update conversation with new token count (summary replaces all previous messages)
        update_query = update(Conversation).where(
            Conversation.id == conversation_id
        ).values(
            total_tokens=summary.token_count,
            last_summary_message_id=summary.id
        )
        await db_session.execute(update_query)
        await db_session.commit()
        
        logger.info(
            f"Summary created successfully for conversation {conversation_id}: "
            f"version {summary.version}, {summary.message_count} messages, {summary_token_count} tokens"
        )
        return True
        
    except Exception as e:
        logger.error(f"Error creating summary for conversation {conversation_id}: {e}", exc_info=True)
        return False


async def background_check_and_summarize(
    deliverable_id: int,
    conversation_id: int,
    section_id: Optional[int]
):
    """
    Background task to check if summary is needed and create it
    
    Creates its own database session to avoid concurrent session usage.
    
    Args:
        deliverable_id: Deliverable ID
        conversation_id: Conversation ID
        section_id: Section ID (None for research agent conversations)
    """
    from common.db.multi_db_session import get_multi_db_session
    
    try:
        logger.info(f"Background: Checking summarization for conversation {conversation_id}")
        # Create independent DB session for this background task (portal DB)
        async with get_multi_db_session("portal") as db_session:
            if await should_create_summary(db_session, conversation_id):
                await create_conversation_summary(
                    db_session, deliverable_id, conversation_id, section_id
                )
            else:
                logger.info(f"No summarization needed for conversation {conversation_id}")
            
    except Exception as e:
        logger.error(
            f"Background summarization task failed for conversation {conversation_id}: {e}",
            exc_info=True
        )


def trigger_background_summarization(
    deliverable_id: int,
    conversation_id: int,
    section_id: Optional[int]
):
    """
    Trigger background summarization task (non-blocking)
    
    Creates a background task that will use its own database session.
    
    Args:
        deliverable_id: Deliverable ID
        conversation_id: Conversation ID
        section_id: Section ID (None for research agent conversations)
    """
    asyncio.create_task(
        background_check_and_summarize(
            deliverable_id, conversation_id, section_id
        )
    )
    logger.debug(f"Triggered background summarization check for conversation {conversation_id}")
