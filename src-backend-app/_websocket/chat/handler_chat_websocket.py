"""
WebSocket Chat Handler

Handles send_chat_message WebSocket action (with AI agent streaming).
Structured like REST API handlers for consistency.
"""
import json
import logging
import traceback
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field

from common.utils.utils_websocket import websocket_manager, Message
from my_trials._util.chat_service import ChatService
from my_trials._util.chat_event_buffer import ChatEventBuffer
from _agents._base import AgentConfigurationError
from sqlalchemy import update
from common.sqlalchemy_models.my_trials._agent.chat import Conversation

logger = logging.getLogger(__name__)


# ============================================================================
# FORM MODEL (like REST API forms)
# ============================================================================

class SendChatMessageForm(BaseModel):
    """
    Form for send_chat_message WebSocket action.

    Frontend sends:
    {
        "action": "send_chat_message",
        "conversation_id": 123,
        "message": "What are the study endpoints?",
        "deliverable_id": 15,
        "section_id": 27,
        "metadata": {},
        "data_hub_ids": [42, 50],
        "kb_ids": [15, 23]
    }
    """
    action: str
    conversation_id: int = Field(..., description="Conversation ID to send message to")
    message: str = Field(..., min_length=1, description="Message text")
    deliverable_id: int = Field(..., description="Deliverable ID for context")
    section_id: int = Field(..., description="Section ID for context")
    metadata: Optional[dict] = Field(default_factory=dict, description="Optional metadata")
    request_id: Optional[str] = Field(None, description="Optional request ID for tracking")
    data_hub_ids: Optional[List[int]] = Field(None, description="IDs of data hub files to attach as context")
    kb_ids: Optional[List[int]] = Field(None, description="IDs of knowledge base items (files or clinical trials) to attach as context")

    model_config = ConfigDict(extra="ignore")  # Ignore unknown fields from client


# ============================================================================
# HANDLER
# ============================================================================

async def handler(
    form: SendChatMessageForm,
    db_m,  # Website database (WebsiteDB) - like REST API pattern
    db_t,  # Portal database (PortalDB) - like REST API pattern
    connection_id: str,
    user_id: int,
    org_id: Optional[int]
):
    """
    Send chat message with AI agent streaming.
    
    ⭐ RECOMMENDED FOR PRODUCTION - Advanced tool streaming with multi-tab support
    
    PURPOSE:
    - Send message with REAL-TIME streaming of agent's internal process
    - User sees tool calls, thinking deltas, and reasoning as they happen
    - Provides best UX for complex agent interactions
    - Sets conversation status to prevent duplicate processing
    - ✅ MULTI-TAB SUPPORT: Streams continue after refresh
    
    FLOW:
    1. Set conversation status to "in_progress"
    2. Send "processing" status
    3. Stream "thinking_delta" messages (agent's reasoning)
    4. Stream "tool_call" messages (when agent uses tools)
    5. Stream "output" chunks (final response)
    6. Set status back to "active"
    7. Send "complete" status
    
    MESSAGE TYPES STREAMED:
    - "status": processing/complete
    - "thinking_delta": Agent's internal reasoning chunks
    - "tool_call_start": Agent is about to use tools
    - "tool_call": Specific tool being called (e.g., "search_knowledge_base")
    - "output": Final response chunks
    - "error": Validation or execution errors
    - "done": Agent finished
    
    STREAMING BEHAVIOR:
    - Streams to ALL user's tabs (✅ survives refresh)
    - Uses multi-tab broadcasting via send_to_user()
    
    Args:
        form: Validated SendChatMessageForm from client
        db_m: Website database session (not used for chat, but follows REST API pattern)
        db_t: Portal database session (where chat data lives)
        connection_id: WebSocket connection ID (used for error handling)
        user_id: Current user ID (from JWT token)
        org_id: Current org ID (from JWT token, required for chat)
    """
    
    # Validate connection is still active
    if not websocket_manager.is_connected(connection_id):
        logger.warning(
            f"User disconnected before processing started for conversation_id={form.conversation_id}"
        )
        return
    
    # Helper function to send messages to all user's tabs
    async def send_ws_message(msg_type: str, msg_content: str, **extra_fields):
        """
        Send message to ALL user's connections (multi-tab support).
        """
        message_data = {
            "type": msg_type,
            "action": "my_trials_deliverables_send_chat",
            "message": msg_content,
            "conversation_id": form.conversation_id,
            "deliverable_id": form.deliverable_id,
            "section_id": form.section_id,
            **extra_fields
        }
        # Add request_id if provided
        if form.request_id:
            message_data["request_id"] = form.request_id
        
        await websocket_manager.send_to_user(
            org_id=org_id,
            user_id=user_id,
            message=message_data
        )
    
    # Request deduplication — prevent duplicate processing from retries or double-clicks.
    # Cache request_id for 5 minutes. If the same request_id arrives again, return
    # an idempotent "already processing" status instead of an error.
    _DEDUP_TTL = 300  # 5 minutes
    if form.request_id:
        try:
            from common.cache.redis_config import get_redis_client
            _dedup_redis = await get_redis_client()
            if _dedup_redis:
                dedup_key = f"chat:dedup:{form.conversation_id}:{form.request_id}"
                already_seen = await _dedup_redis.set(dedup_key, "1", nx=True, ex=_DEDUP_TTL)
                if not already_seen:
                    # This request_id was already processed — return idempotent status
                    logger.info(
                        "Duplicate request_id=%s for conversation %d — returning idempotent status",
                        form.request_id, form.conversation_id,
                    )
                    await send_ws_message('status', 'processing')
                    await send_ws_message('status', 'complete')
                    return
        except Exception as _dedup_err:
            logger.debug("Dedup check failed (non-blocking): %s", _dedup_err)

    # Send initial processing status
    await send_ws_message('status', 'processing')

    event_buffer: Optional[ChatEventBuffer] = None

    try:
        # Use db_t (Portal database) where chat data lives
        # Set conversation status to "in_progress" with optimistic locking
        # Only update if status is currently 'active' to prevent race conditions
        result = await db_t.execute(
            update(Conversation)
            .where(
                Conversation.id == form.conversation_id,
                Conversation.status == 'active'  # Optimistic lock
            )
            .values(status='in_progress')
        )
        await db_t.commit()

        # Check if update succeeded
        if result.rowcount == 0:
            logger.warning(
                f"Conversation {form.conversation_id} is not in 'active' state. "
                f"Possible duplicate request or already processing."
            )
            await send_ws_message(
                'error',
                'This message is already being processed. Please wait for the current response to complete.'
            )
            return
        
        logger.info(f"Creating ChatService with user_id={user_id}, deliverable_id={form.deliverable_id}")
        chat_service = ChatService(
            db_session=db_t,  # Use portal database
            user_id=user_id,
            deliverable_id=form.deliverable_id,
            org_id=org_id,
        )
            
        logger.info(
            f"Starting message streaming for conversation_id={form.conversation_id} "
            f"(org_id={org_id}, user_id={user_id})"
        )

        # Create a per-turn Redis event buffer so reconnecting clients can replay
        # in-flight events.  The buffer is cleared automatically by commit_turn()
        # on success, or by the chat service on error.
        try:
            from common.cache.redis_config import get_redis_client
            redis = await get_redis_client()
            if redis:
                event_buffer = ChatEventBuffer(redis, form.conversation_id)
        except Exception as _buf_err:
            logger.warning("Could not create ChatEventBuffer: %s", _buf_err)

        # Direct send for specialist streaming deltas — bypasses the generator
        # loop so that real-time chunks reach the client during a tool run.
        async def _direct_ws_send(event: dict) -> None:
            full_message = {
                **event,
                "action": "my_trials_deliverables_send_chat",
                "conversation_id": form.conversation_id,
                "deliverable_id": form.deliverable_id,
                "section_id": form.section_id,
            }
            if form.request_id:
                full_message["request_id"] = form.request_id
            if event_buffer is not None:
                await event_buffer.push(event)
            await websocket_manager.send_to_user(
                org_id=org_id,
                user_id=user_id,
                message=full_message,
            )

        # Stream agent response with tool visibility
        async for message_chunk in chat_service.send_message_with_tools_streaming_using_ag_ui(
            conversation_id=form.conversation_id,
            message=form.message,
            metadata=form.metadata,
            event_buffer=event_buffer,
            direct_ws_send=_direct_ws_send,
            data_hub_ids=form.data_hub_ids,
            kb_ids=form.kb_ids,
        ):
            # Push every event to the replay buffer before forwarding to WS
            if event_buffer is not None:
                await event_buffer.push(message_chunk)

            # Wrap chunk with context fields (always included outside the chunk)
            full_message = {
                **message_chunk,
                "action": "my_trials_deliverables_send_chat",
                "conversation_id": form.conversation_id,
                "deliverable_id": form.deliverable_id,
                "section_id": form.section_id,
            }
            
            # Add request_id if provided
            if form.request_id:
                full_message["request_id"] = form.request_id
            
            # Send to all user's connections (multi-tab support)
            await websocket_manager.send_to_user(
                org_id=org_id,
                user_id=user_id,
                message=full_message
            )
        
        logger.info(f"Streaming complete for conversation_id={form.conversation_id}")

        # Set conversation status back to "active" in both DB and Redis
        await db_t.execute(
            update(Conversation)
            .where(Conversation.id == form.conversation_id)
            .values(status='active')
        )
        await db_t.commit()

        try:
            from common.cache.redis_config import get_redis_client
            from common.cache.conversation_cache import ConversationCache
            _redis = await get_redis_client()
            if _redis:
                await ConversationCache(_redis).update_status(form.conversation_id, "active")
        except Exception:
            pass  # Redis status is best-effort; DB is the authority

    except AgentConfigurationError as e:
        logger.error(f"Agent configuration error: {str(e)}")
        error_msg = f"Agent configuration error: {str(e)}. Please ensure all agents are properly configured in the database."
        await send_ws_message('error', error_msg)
        if event_buffer is not None:
            await event_buffer.clear()
        await _reset_conversation_status(form.conversation_id, db_t)
        
    except Exception as e:
        logger.error(f"Failed to send message: {str(e)}")
        logger.error(f"Traceback: {traceback.format_exc()}")
        await send_ws_message('error', f"Failed to send message: {str(e)}")
        if event_buffer is not None:
            await event_buffer.clear()
        await _reset_conversation_status(form.conversation_id, db_t)

    # Send completion status
    await send_ws_message('status', 'complete')


async def _reset_conversation_status(conversation_id: int, db_t):
    """Helper to reset conversation status to 'active' in both DB and Redis on error."""
    try:
        await db_t.execute(
            update(Conversation)
            .where(Conversation.id == conversation_id)
            .values(status='active')
        )
        await db_t.commit()

        from common.cache.redis_config import get_redis_client
        from common.cache.conversation_cache import ConversationCache
        _redis = await get_redis_client()
        if _redis:
            await ConversationCache(_redis).update_status(conversation_id, "active")

        logger.info(f"Reset conversation {conversation_id} status to 'active'")
        return True
    except Exception as reset_error:
        logger.error(
            f"Failed to reset conversation {conversation_id} status: {reset_error}",
            exc_info=True
        )
        return False

