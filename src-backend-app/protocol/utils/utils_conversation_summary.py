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

from common.sqlalchemy_models.protocol.chat import Conversation, ConversationSummary, ConversationMessage
from common.models.protocol.chat_models import ConversationSummaryResponse
from protocol.utils.utils_protocol import estimate_appr_token_count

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
        query = select(
            Conversation.message_count,
            Conversation.total_tokens,
            Conversation.max_context_length
        ).where(Conversation.id == conversation_id)
        
        result = await db_session.execute(query)
        stats = result.first()
        
        if not stats:
            logger.warning(f"No conversation found for {conversation_id}")
            return False
        
        # Create summary when tokens exceed 80% of context window
        should_summarize = stats.total_tokens > stats.max_context_length * 0.8
        
        if should_summarize:
            logger.info(
                f"Summarization needed for conversation {conversation_id}: "
                f"{stats.total_tokens} tokens > {stats.max_context_length * 0.8} (80% threshold)"
            )
        
        return should_summarize
        
    except Exception as e:
        logger.error(f"Error checking summary need: {e}", exc_info=True)
        return False


async def create_conversation_summary(
    db_session: AsyncSession,
    protocol_id: int,
    conversation_id: int,
    section_id: Optional[int]
) -> bool:
    """
    Create a summary for the conversation using ConversationSummaryAgent
    
    Args:
        db_session: Database session
        protocol_id: Protocol ID
        conversation_id: Conversation ID
        section_id: Section ID (None for research agent conversations)
        
    Returns:
        True if summary created successfully
    """
    from protocol._agents._main import SectionAgentFactory
    from protocol._agents._base import create_agent_with_config
    from protocol.utils.utils_knowledge_base import KnowledgeBaseService
    
    try:
        logger.info(f"Creating summary for conversation {conversation_id}")
        
        # Create ConversationSummaryAgent
        factory = SectionAgentFactory()
        agent_class = factory.get_agent_class("conversation_summary")
        
        kb_service = KnowledgeBaseService(db_session, protocol_id=protocol_id)
        
        # Get configured agent with conversation context
        agent, deps, summary_metadata = await create_agent_with_config(
            agent_instance=agent_class,
            db_session=db_session,
            protocol_id=protocol_id,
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
        summary_token_count = estimate_appr_token_count(summary_response.content)
        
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
    db_session: AsyncSession,
    protocol_id: int,
    conversation_id: int,
    section_id: Optional[int]
):
    """
    Background task to check if summary is needed and create it
    
    Args:
        db_session: Database session
        protocol_id: Protocol ID
        conversation_id: Conversation ID
        section_id: Section ID (None for research agent conversations)
    """
    try:
        logger.info(f"Background: Checking summarization for conversation {conversation_id}")
        
        if await should_create_summary(db_session, conversation_id):
            await create_conversation_summary(
                db_session, protocol_id, conversation_id, section_id
            )
        else:
            logger.info(f"No summarization needed for conversation {conversation_id}")
            
    except Exception as e:
        logger.error(
            f"Background summarization task failed for conversation {conversation_id}: {e}",
            exc_info=True
        )


def trigger_background_summarization(
    db_session: AsyncSession,
    protocol_id: int,
    conversation_id: int,
    section_id: Optional[int]
):
    """
    Trigger background summarization task (non-blocking)
    
    Args:
        db_session: Database session
        protocol_id: Protocol ID
        conversation_id: Conversation ID
        section_id: Section ID (None for research agent conversations)
    """
    asyncio.create_task(
        background_check_and_summarize(
            db_session, protocol_id, conversation_id, section_id
        )
    )
    logger.debug(f"Triggered background summarization check for conversation {conversation_id}")
