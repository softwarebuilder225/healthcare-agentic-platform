"""
Conversation utility functions - Simple helper functions for conversation operations
Similar to utils_section_agents.py - focused utility functions only
"""
import uuid
from dataclasses import dataclass, field
from typing import Optional, Dict, Any, List
from datetime import datetime
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, func, delete
from sqlalchemy.orm import selectinload
from fastapi import HTTPException

from common.sqlalchemy_models.my_trials._agent.chat import Conversation, ConversationMessage, ConversationSummary
from common.models.my_trials.chat_models import MessageType


# =========================================================================
# Data transfer object used when building a full turn in memory
# =========================================================================

@dataclass
class TurnPart:
    """Represents one intermediate step in an agent turn (thinking, tool call, tool result)."""
    message_type: str                   # MessageType constant
    content: str
    tool_name: Optional[str] = None
    token_count: Optional[int] = None
    _flushed_to_redis: bool = False     # Set by _flush_part_to_redis; used to skip re-write in bulk
    _flushed_cache_dict: Optional[dict] = None  # Original dict written to Redis; used for replace on promotion


async def get_conversation_by_id(
    db_session: AsyncSession,
    conversation_id: int
) -> Optional[Conversation]:
    """Get conversation by ID with eagerly loaded agent and section relationships"""
    stmt = (
        select(Conversation)
        .where(Conversation.id == conversation_id)
        .options(
            selectinload(Conversation.agent_master),  # Eagerly load agent to avoid lazy loading issues
            selectinload(Conversation.section)  # Eagerly load section to avoid lazy loading issues
        )
    )
    result = await db_session.execute(stmt)
    return result.scalar_one_or_none()


async def get_latest_conversation_for_agent(
    db_session: AsyncSession,
    deliverable_id: int,
    user_id: int,
    agent_id: str
) -> Optional[Conversation]:
    """Get the most recent conversation for a specific agent with eagerly loaded agent and section"""
    stmt = (
        select(Conversation)
        .where(
            Conversation.deliverable_id == deliverable_id,
            Conversation.user_id == user_id,
            Conversation.agent_id == agent_id
        )
        .options(
            selectinload(Conversation.agent_master),  # Eagerly load agent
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
    agent_id: str,
    title: str,
    status: str = 'active'  # Default to 'active', but allow 'initializing' during creation
) -> Conversation:
    """Create a new conversation"""
    conversation = Conversation(
        user_id=user_id,
        deliverable_id=deliverable_id,
        section_id=section_id,
        agent_id=agent_id,
        title=title,
        status=status
    )
    db_session.add(conversation)
    await db_session.flush()  # Get ID without committing
    return conversation


async def build_message(
    conversation_id: int,
    role: str,
    content: str,
    model_id: str,
    message_type: str,
    sequence_order: int,
    turn_group_id: Optional[str] = None,
    tool_name: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    token_count: Optional[int] = None,
) -> ConversationMessage:
    """
    Build an in-memory ConversationMessage — does NOT add to session or flush.

    Use build_turn_messages() for full turn construction (preferred) or call
    this directly for one-off messages (e.g. initial greeting).  Caller is
    responsible for persisting via commit_turn().
    """
    from common.utils.util_ml import estimate_appr_token_count

    if token_count is None:
        token_count = estimate_appr_token_count(content)

    return ConversationMessage(
        conversation_id=conversation_id,
        role=role,
        content=content,
        model_id=model_id,
        message_type=message_type,
        sequence_order=sequence_order,
        turn_group_id=turn_group_id,
        tool_name=tool_name,
        additional_metadata=metadata or {},
        token_count=token_count,
    )


def build_turn_messages(
    conversation_id: int,
    user_content: str,
    model_id: str,
    agent_parts: List[TurnPart],
    final_text: str,
    final_metadata: Optional[Dict[str, Any]] = None,
    final_token_count: Optional[int] = None,
    turn_group_id: Optional[str] = None,
    include_user_message: bool = True,
) -> List[ConversationMessage]:
    """
    Build all ConversationMessage rows for one complete request/response turn.

    Pure in-memory — no DB I/O.  Generates a shared turn_group_id that groups
    all rows so the frontend can reconstruct intermediate reasoning on replay.

    Row order (sequence_order):
      0  : user_input  (omitted when include_user_message=False — already committed)
      1…N: agent_parts (thinking blocks, tool calls, tool results in arrival order)
      N+1: agent_final
    """
    from common.utils.util_ml import estimate_appr_token_count

    if turn_group_id is None:
        turn_group_id = str(uuid.uuid4())
    messages: List[ConversationMessage] = []
    seq = 0

    # User input (skipped when eagerly committed before streaming)
    if include_user_message:
        messages.append(ConversationMessage(
            conversation_id=conversation_id,
            role='user',
            content=user_content,
            model_id=model_id,
            message_type=MessageType.USER_INPUT,
            sequence_order=seq,
            turn_group_id=turn_group_id,
            token_count=estimate_appr_token_count(user_content),
        ))
    seq += 1

    # Intermediate parts (thinking, tool calls, tool results)
    for part in agent_parts:
        messages.append(ConversationMessage(
            conversation_id=conversation_id,
            role='agent',
            content=part.content,
            model_id=model_id,
            message_type=part.message_type,
            sequence_order=seq,
            turn_group_id=turn_group_id,
            tool_name=part.tool_name,
            token_count=part.token_count,
        ))
        seq += 1

    # Agent final answer.
    # When final_text is empty (all text was sealed into AGENT_TEXT parts during
    # streaming), promote the last AGENT_TEXT message to AGENT_FINAL so metadata
    # (follow-up questions, references, token count) is attached without creating
    # a blank content row.
    if not final_text:
        last_agent_text = next(
            (m for m in reversed(messages)
             if m.role == "agent" and m.message_type == MessageType.AGENT_TEXT),
            None,
        )
        if last_agent_text is not None:
            last_agent_text.message_type = MessageType.AGENT_FINAL
            last_agent_text.additional_metadata = final_metadata or {}
            if final_token_count is not None:
                last_agent_text.token_count = final_token_count
            return messages
        # No AGENT_TEXT parts at all — fall through and write AGENT_FINAL with
        # the error fallback so the turn is never left without a final row.

    messages.append(ConversationMessage(
        conversation_id=conversation_id,
        role='agent',
        content=final_text or "I apologize, but I encountered an error generating a response.",
        model_id=model_id,
        message_type=MessageType.AGENT_FINAL,
        sequence_order=seq,
        turn_group_id=turn_group_id,
        additional_metadata=final_metadata or {},
        token_count=final_token_count,
    ))

    return messages


async def commit_turn(
    db_session: AsyncSession,
    conversation_id: int,
    messages: List[ConversationMessage],
    event_buffer=None,
) -> None:
    """
    Atomically add all turn messages to the DB and update conversation counters.

    Clears the Redis event buffer on success so reconnecting clients get a
    clean state after the turn is fully persisted.
    """
    for msg in messages:
        db_session.add(msg)

    total_new_tokens = sum(m.token_count or 0 for m in messages)
    update_values: Dict[str, Any] = {
        'message_count': Conversation.__table__.c.message_count + 2,
    }
    if total_new_tokens:
        update_values['total_tokens'] = Conversation.__table__.c.total_tokens + total_new_tokens

    stmt = (
        Conversation.__table__.update()
        .where(Conversation.__table__.c.id == conversation_id)
        .values(**update_values)
    )
    await db_session.execute(stmt)
    await db_session.commit()

    if event_buffer is not None:
        await event_buffer.clear()


async def get_messages_paginated(
    db_session: AsyncSession,
    conversation_id: int,
    limit: int = 50,
    before_timestamp: Optional[str] = None  # ISO format string (e.g., "2025-10-23T22:30:15.123456")
) -> Dict[str, Any]:
    """
    Get paginated messages for a conversation as a flat list.

    Pagination is anchored on the visible messages (user_input + agent_final) so that
    ``limit=50`` means ~50 user/agent exchanges regardless of how many thinking or
    tool-call steps each turn contains.

    All rows for each turn are returned in sequence_order (chronological) order:
      user_input → agent_thinking? → tool_call? → tool_result? → agent_final

    tool_name stores the human-readable display name from AgentMasterTool.display_name.
    """
    VISIBLE_TYPES = (MessageType.USER_INPUT, MessageType.AGENT_FINAL, MessageType.AGENT_TEXT, MessageType.AGENT_ERROR)

    # Step 1 — page of visible messages (anchor for pagination)
    query = (
        select(ConversationMessage)
        .where(
            ConversationMessage.conversation_id == conversation_id,
            ConversationMessage.message_type.in_(VISIBLE_TYPES),
        )
        .order_by(desc(ConversationMessage.created_at))
        .limit(limit + 1)
    )

    if before_timestamp:
        timestamp_dt = datetime.fromisoformat(before_timestamp)
        query = query.where(ConversationMessage.created_at < timestamp_dt)

    result = await db_session.execute(query)
    visible_messages = result.scalars().all()

    has_more = len(visible_messages) > limit
    if has_more:
        visible_messages = visible_messages[:-1]

    if not visible_messages:
        return {
            "conversation_id": conversation_id,
            "messages": [],
            "has_more": False,
            "oldest_timestamp": None,
        }

    oldest_visible = min(visible_messages, key=lambda m: m.created_at)

    # Step 2 — fetch ALL rows for those turn_group_ids (thinking + tool + final + user)
    turn_group_ids = [m.turn_group_id for m in visible_messages if m.turn_group_id]
    all_rows: List[ConversationMessage] = []
    if turn_group_ids:
        group_query = (
            select(ConversationMessage)
            .where(
                ConversationMessage.conversation_id == conversation_id,
                ConversationMessage.turn_group_id.in_(turn_group_ids),
            )
            .order_by(ConversationMessage.id)
        )
        group_result = await db_session.execute(group_query)
        all_rows.extend(group_result.scalars().all())

    # Sort globally by id (insertion order = chronological within and across turns)
    all_rows.sort(key=lambda m: m.id)

    # Step 3 — fetch persisted pipeline events (PIPELINE_EVENT rows) within the
    # same window.  Pipeline events use a separate turn_group_id
    # ("pipeline-job-{id}") so they are never captured by the turn_group_id
    # query above.  Merging them here means warm_from_db restores them into
    # the sorted set alongside chat messages on every cache miss / re-warm.
    if all_rows:
        min_chat_id = all_rows[0].id
        pipeline_query = (
            select(ConversationMessage)
            .where(
                ConversationMessage.conversation_id == conversation_id,
                ConversationMessage.message_type == MessageType.PIPELINE_EVENT,
                ConversationMessage.id >= min_chat_id,
            )
            .order_by(ConversationMessage.id)
        )
        pipeline_result = await db_session.execute(pipeline_query)
        pipeline_rows = pipeline_result.scalars().all()
        if pipeline_rows:
            all_rows = sorted(all_rows + list(pipeline_rows), key=lambda m: m.id)

    # Step 4 — serialize as flat list; no nested "parts"
    formatted_messages = []
    for msg in all_rows:
        is_pipeline = msg.message_type == MessageType.PIPELINE_EVENT
        if is_pipeline:
            # Reconstruct the synthetic id that PipelineEventWriter used when
            # writing to Redis live, so the frontend receives a consistent key.
            # The real DB PK is stored in _db_pk so warm_from_db can use it as
            # the sorted-set score for correct chronological ordering.
            job_id_str = (msg.turn_group_id or "").replace("pipeline-job-", "")
            display_id = f"pipeline-{job_id_str}-{msg.sequence_order}"
        else:
            display_id = msg.id

        fmt: Dict[str, Any] = {
            "id": display_id,
            "type": "message",
            "role": msg.role,
            "content": msg.content,
            "message_type": msg.message_type,
            "created_at": msg.created_at.isoformat(),
            "token_count": msg.token_count,
            "metadata": msg.additional_metadata or {},
            "turn_group_id": msg.turn_group_id,
            "tool_name": msg.tool_name,
            "sequence_order": msg.sequence_order,
        }
        if is_pipeline:
            fmt["_db_pk"] = msg.id  # scoring key for warm_from_db
        formatted_messages.append(fmt)

    return {
        "conversation_id": conversation_id,
        "messages": formatted_messages,
        "has_more": has_more,
        "oldest_timestamp": oldest_visible.created_at.isoformat(),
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
    
    # Finally, delete the conversation itself
    delete_conversation_stmt = delete(Conversation).where(
        Conversation.id == conversation_id
    )
    await db_session.execute(delete_conversation_stmt)


# =========================================================================
# Background Context Retrieval - Hierarchy: Trial → Deliverable → Section
# =========================================================================

async def get_trial_context_for_deliverable(
    db_session: AsyncSession,
    deliverable_id: int
) -> Optional[Dict[str, Any]]:
    """
    Fetch trial-level metadata for a given deliverable.
    
    Retrieves trial information (title, conditions) by traversing up from deliverable.
    Use this when you have deliverable_id and need trial-level context.
    
    Args:
        db_session: Database session
        deliverable_id: The deliverable ID to get trial info for
    
    Returns:
        Dict with 'title' and 'conditions', or None if not found
        
    Related functions:
        - get_deliverable_context(): Get deliverable-specific context entries
        - get_section_context(): Get section-specific context entries
    """
    from common.sqlalchemy_models.my_trials._main.my_trial import (
        MyTrial,
        MyTrialDeliverable
    )
    
    stmt = (
        select(MyTrial.trial_title, MyTrial.conditions)
        .select_from(MyTrialDeliverable)
        .join(MyTrial, MyTrial.id == MyTrialDeliverable.trial_id)
        .where(MyTrialDeliverable.id == deliverable_id)
    )
    
    result = await db_session.execute(stmt)
    row = result.first()
    
    if not row:
        return None
    
    return {
        "title": row.trial_title,
        "conditions": row.conditions
    }


async def get_deliverable_context(
    db_session: AsyncSession,
    deliverable_id: int
) -> Optional[list[Dict[str, Any]]]:
    """
    Fetch deliverable-specific context entries.
    
    Retrieves all context entries stored for this deliverable from MyTrialDeliverableContext.
    Each entry has a type (e.g., "background", "rationale"), content, and metadata.
    
    Args:
        db_session: Database session
        deliverable_id: The deliverable ID to get context for
    
    Returns:
        List of context dicts with 'type', 'content', 'metadata' keys, or None if no contexts
        
    Related functions:
        - get_trial_context_for_deliverable(): Get trial-level info
        - get_section_context(): Get section-specific context entries
    """
    from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverableContext
    
    stmt = select(MyTrialDeliverableContext).where(
        MyTrialDeliverableContext.deliverable_id == deliverable_id
    )
    result = await db_session.execute(stmt)
    contexts = result.scalars().all()
    
    if not contexts:
        return None
    
    return [
        {
            "type": ctx.info_type,
            "content": ctx.info_content or "",
            "metadata": ctx.info_metadata
        }
        for ctx in contexts
    ]


async def get_section_context(
    db_session: AsyncSession,
    section_id: int
) -> Optional[list[Dict[str, Any]]]:
    """
    Fetch section-specific context entries.
    
    Retrieves all context entries stored for this section from MyTrialSectionContext.
    Each entry has a type (e.g., "background", "instructions"), content, and metadata.
    
    Args:
        db_session: Database session
        section_id: The section ID to get context for
    
    Returns:
        List of context dicts with 'type', 'content', 'metadata' keys, or None if no contexts
        
    Related functions:
        - get_trial_context_for_deliverable(): Get trial-level info
        - get_deliverable_context(): Get deliverable-specific context entries
    """
    from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialSectionContext
    
    stmt = select(MyTrialSectionContext).where(
        MyTrialSectionContext.section_id == section_id
    )
    result = await db_session.execute(stmt)
    contexts = result.scalars().all()
    
    if not contexts:
        return None
    
    return [
        {
            "type": ctx.info_type,
            "content": ctx.info_content or "",
            "metadata": ctx.info_metadata
        }
        for ctx in contexts
    ]
