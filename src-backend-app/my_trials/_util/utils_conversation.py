"""
Conversation utility functions - Simple helper functions for conversation operations
Similar to utils_section_agents.py - focused utility functions only
"""
from typing import Optional, Dict, Any
from datetime import datetime
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, func, delete
from sqlalchemy.orm import selectinload
from fastapi import HTTPException

from common.sqlalchemy_models.my_trials._general.chat import Conversation, ConversationMessage, ConversationSummary
from common.sqlalchemy_models.my_trials._general.agent import AgentState


async def get_conversation_by_id(
    db_session: AsyncSession,
    conversation_id: int
) -> Optional[Conversation]:
    """Get conversation by ID with eagerly loaded agent and section relationships"""
    stmt = (
        select(Conversation)
        .where(Conversation.id == conversation_id)
        .options(
            selectinload(Conversation.agent),  # Eagerly load agent to avoid lazy loading issues
            selectinload(Conversation.section)  # Eagerly load section to avoid lazy loading issues
        )
    )
    result = await db_session.execute(stmt)
    return result.scalar_one_or_none()


async def get_latest_conversation_for_agent(
    db_session: AsyncSession,
    deliverable_id: int,
    user_id: int,
    agent_id: int
) -> Optional[Conversation]:
    """Get the most recent conversation for a specific agent with eagerly loaded agent and section"""
    stmt = (
        select(Conversation)
        .where(
            Conversation.deliverable_id == deliverable_id,
            Conversation.user_id == user_id,
            Conversation.agent_settings_id == agent_id
        )
        .options(
            selectinload(Conversation.agent),  # Eagerly load agent
            selectinload(Conversation.section)  # Eagerly load section
        )
        .order_by(desc(Conversation.updated_at))
        .limit(1)
    )
    result = await db_session.execute(stmt)
    return result.scalar_one_or_none()


async def create_conversation(
    db_session: AsyncSession,
    user_id: int,
    deliverable_id: int,
    section_id: int,
    agent_settings_id: int,
    title: str,
    status: str = 'active'  # Default to 'active', but allow 'initializing' during creation
) -> Conversation:
    """Create a new conversation"""
    conversation = Conversation(
        user_id=user_id,
        deliverable_id=deliverable_id,
        section_id=section_id,
        agent_settings_id=agent_settings_id,
        title=title,
        status=status
    )
    db_session.add(conversation)
    await db_session.flush()  # Get ID without committing
    return conversation


async def get_latest_research_conversation(
    db_session: AsyncSession,
    deliverable_id: int,
    user_id: int
) -> Optional[Conversation]:
    """Get the most recent research/KB conversation (knowledge_base section)"""
    from common.sqlalchemy_models.my_trials._general.sections import SectionList
    from common.sqlalchemy_models.my_trials._general.enum import SectionType
    
    stmt = (
        select(Conversation)
        .join(SectionList, Conversation.section_id == SectionList.id)
        .where(
            Conversation.deliverable_id == deliverable_id,
            Conversation.user_id == user_id,
            SectionList.section_type == SectionType.KNOWLEDGE_BASE
        )
        .order_by(desc(Conversation.updated_at))
        .limit(1)
    )
    result = await db_session.execute(stmt)
    return result.scalar_one_or_none()


async def get_all_research_conversations(
    db_session: AsyncSession,
    deliverable_id: int,
    user_id: int
) -> list[Conversation]:
    """Get all research/KB conversations for a deliverable"""
    from common.sqlalchemy_models.my_trials._general.sections import SectionList
    from common.sqlalchemy_models.my_trials._general.enum import SectionType
    
    stmt = (
        select(Conversation)
        .join(SectionList, Conversation.section_id == SectionList.id)
        .where(
            Conversation.deliverable_id == deliverable_id,
            Conversation.user_id == user_id,
            SectionList.section_type == SectionType.KNOWLEDGE_BASE
        )
        .order_by(desc(Conversation.updated_at))
    )
    result = await db_session.execute(stmt)
    return result.scalars().all()


async def initialize_agent_state(
    db_session: AsyncSession,
    conversation_id: int,
    section_id: Optional[int]
) -> AgentState:
    """Initialize minimal agent state for a conversation (section_id can be None for research agent)"""
    state = AgentState(
        conversation_id=conversation_id,
        section_id=section_id,
        gathered_information={},
        completeness_score=0,
        missing_elements={},
        ready_for_finalization=False
    )
    db_session.add(state)
    return state


async def create_message(
    db_session: AsyncSession,
    conversation_id: int,
    role: str,
    content: str,
    model_id: int,
    metadata: Optional[Dict[str, Any]] = None,
    token_count: Optional[int] = None
) -> ConversationMessage:
    """
    Create a new message and automatically update conversation counts
    
    Args:
        token_count: Optional token count for the message content (output tokens that go into context).
                    For LLM responses, this is typically the output_tokens from result.usage().
                    For user messages, estimate from content length.
    """
    from common.utils.util_ml import estimate_appr_token_count
    
    # Estimate token count if not provided
    if token_count is None:
        token_count = estimate_appr_token_count(content)
    
    # Create the message
    message = ConversationMessage(
        conversation_id=conversation_id,
        role=role,
        content=content,
        model_id=model_id,
        additional_metadata=metadata or {},
        token_count=token_count
    )
    db_session.add(message)
    
    # Automatically update conversation counts
    # Use table column reference for proper SQL increment
    # Note: updated_at is automatically handled by SQLAlchemy's onupdate=func.now() in base_class.py
    update_values = {
        'message_count': Conversation.__table__.c.message_count + 1
    }
    
    # Update total_tokens if we have a token_count
    # This tracks the cumulative tokens in the conversation context
    if token_count:
        update_values['total_tokens'] = Conversation.__table__.c.total_tokens + token_count
    
    stmt = (
        Conversation.__table__.update()
        .where(Conversation.__table__.c.id == conversation_id)
        .values(**update_values)
    )
    await db_session.execute(stmt)
    
    return message


async def get_messages_paginated(
    db_session: AsyncSession,
    conversation_id: int,
    limit: int = 50,
    before_timestamp: Optional[str] = None  # ISO format string (e.g., "2025-10-23T22:30:15.123456")
) -> Dict[str, Any]:
    """
    Get paginated messages for a conversation
    
    Uses the "limit + 1" technique for accurate has_more detection:
    - Request one extra message beyond the limit
    - If we get more than limit, there are more messages
    - Remove the extra message before returning
    
    This prevents false positives when message count equals limit exactly.
    
    Args:
        before_timestamp: ISO format string timestamp for pagination
    """
    query = (
        select(ConversationMessage)
        .where(ConversationMessage.conversation_id == conversation_id)
        .order_by(desc(ConversationMessage.created_at))
        .limit(limit + 1)  # Request one extra to check if there are more
    )
    
    if before_timestamp:
        # Convert ISO string to datetime for proper SQL comparison
        timestamp_dt = datetime.fromisoformat(before_timestamp)
        query = query.where(ConversationMessage.created_at < timestamp_dt)
    
    result = await db_session.execute(query)
    messages = result.scalars().all()
    
    # Check if there are more messages (we got limit + 1)
    has_more = len(messages) > limit
    if has_more:
        messages = messages[:-1]  # Remove the extra message
    
    # Format messages in chronological order
    formatted_messages = [
        {
            "id": msg.id,
            "type": "message",  # Consistent type for stored messages
            "role": msg.role,
            "content": msg.content,
            "created_at": msg.created_at.isoformat(),
            "token_count": msg.token_count,
            "metadata": msg.additional_metadata or {}
        }
        for msg in reversed(messages)
    ]
    
    return {
        "conversation_id": conversation_id,
        "messages": formatted_messages,
        "has_more": has_more,
        "oldest_timestamp": messages[-1].created_at.isoformat() if messages else None
    }


async def validate_conversation_access(
    db_session: AsyncSession,
    conversation_id: int,
    user_id: int
) -> Conversation:
    """Validate user has access to conversation"""
    conversation = await get_conversation_by_id(db_session, conversation_id)
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if conversation.user_id != user_id:
        raise HTTPException(status_code=403, detail="Access denied")
    return conversation


async def delete_conversation_data(
    db_session: AsyncSession,
    conversation_id: int
) -> None:
    """
    Delete a conversation and all associated data
    
    This function deletes:
    - Conversation summaries (must be deleted first - they reference messages)
    - All conversation messages
    - Agent state for the conversation
    - The conversation itself
    
    Args:
        db_session: Database session
        conversation_id: ID of conversation to delete
    """
    
    # Delete conversation summaries FIRST (before messages)
    # Summaries have foreign keys (start_message_id, end_message_id) to messages
    # If we delete messages first, the foreign key constraint tries to SET NULL,
    # but the columns are NOT NULL, causing a constraint violation
    delete_summaries_stmt = delete(ConversationSummary).where(
        ConversationSummary.conversation_id == conversation_id
    )
    await db_session.execute(delete_summaries_stmt)
    
    # Delete all messages for this conversation (now safe - no summaries reference them)
    delete_messages_stmt = delete(ConversationMessage).where(
        ConversationMessage.conversation_id == conversation_id
    )
    await db_session.execute(delete_messages_stmt)
    
    # Delete agent state
    delete_agent_state_stmt = delete(AgentState).where(
        AgentState.conversation_id == conversation_id
    )
    await db_session.execute(delete_agent_state_stmt)
    
    # Finally, delete the conversation itself
    delete_conversation_stmt = delete(Conversation).where(
        Conversation.id == conversation_id
    )
    await db_session.execute(delete_conversation_stmt)


async def get_trial_background(
    db_session: AsyncSession,
    deliverable_id: int
) -> Optional[Dict[str, Any]]:
    """Fetch trial background information from MyTrialsInfo and MyTrialsDeliverablesTrialContext"""
    from common.sqlalchemy_models.my_trials._general.my_trials import (
        MyTrialsDeliverables, 
        MyTrialsDeliverablesTrialContext,
        MyTrialsInfo
    )
    
    # Single query with joins to get title, conditions, and all trial contexts
    stmt = (
        select(
            MyTrialsInfo.trial_title,
            MyTrialsInfo.conditions,
            func.array_agg(MyTrialsDeliverablesTrialContext.trial_info).label('trial_contexts')
        )
        .select_from(MyTrialsDeliverables)
        .outerjoin(MyTrialsInfo, MyTrialsInfo.my_trials_id == MyTrialsDeliverables.my_trials_id)
        .outerjoin(MyTrialsDeliverablesTrialContext, MyTrialsDeliverablesTrialContext.deliverable_id == MyTrialsDeliverables.id)
        .where(MyTrialsDeliverables.id == deliverable_id)
        .group_by(MyTrialsInfo.trial_title, MyTrialsInfo.conditions)
    )
    
    result = await db_session.execute(stmt)
    row = result.first()
    
    if not row:
        return None
    
    # Concatenate all trial_info entries, filtering out nulls
    concatenated_trial_info = "\n\n".join([
        info for info in (row.trial_contexts or []) if info
    ]) if row.trial_contexts and any(row.trial_contexts) else None
    
    return {
        "title": row.trial_title,
        "conditions": row.conditions,
        "trial_info": concatenated_trial_info
    }


async def get_section_background(
    db_session: AsyncSession,
    deliverable_id: int,
    section_id: int
) -> Optional[list[Dict[str, str]]]:
    """Fetch section-specific background information from SectionInfo"""
    from common.sqlalchemy_models.my_trials._general.sections import SectionInfo
    
    stmt = select(SectionInfo).where(
        SectionInfo.deliverable_id == deliverable_id,
        SectionInfo.section_id == section_id
    )
    result = await db_session.execute(stmt)
    section_infos = result.scalars().all()
    
    if not section_infos:
        return None
    
    return [
        {
            "type": info.info_type,
            "content": info.info_content or "",
            "metadata": info.info_metadata
        }
        for info in section_infos
    ]
