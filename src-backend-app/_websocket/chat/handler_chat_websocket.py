"""
WebSocket Chat Handler

Handles send_chat_message WebSocket action (with AI agent streaming).
Structured like REST API handlers for consistency.
"""
import json
import logging
import traceback
from typing import Optional
from pydantic import BaseModel, Field

from common.utils.utils_websocket import websocket_manager, Message, get_websocket_db_session
from common.models.protocol.chat_models import SendMessageForm
from my_trials._util.chat_service import ChatService
from _agents._base import AgentConfigurationError
from sqlalchemy import update
from common.sqlalchemy_models.my_trials._general.chat import Conversation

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
        "metadata": {}  // optional
    }
    """
    action: str
    conversation_id: int = Field(..., description="Conversation ID to send message to")
    message: str = Field(..., min_length=1, description="Message text")
    deliverable_id: int = Field(..., description="Deliverable ID for context")
    metadata: Optional[dict] = Field(default_factory=dict, description="Optional metadata")
    request_id: Optional[str] = Field(None, description="Optional request ID for tracking")
    
    class Config:
        extra = "ignore"  # Ignore unknown fields from client


# ============================================================================
# HANDLER
# ============================================================================

async def handler(
    form: SendChatMessageForm,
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
    
    # Send initial processing status
    await send_ws_message('status', 'processing')

    try:
        # Use WebSocket DB session utility
        async with get_websocket_db_session(connection_id, send_error_on_exception=False) as db_session:
            # Set conversation status to "in_progress" with optimistic locking
            # Only update if status is currently 'active' to prevent race conditions
            result = await db_session.execute(
                update(Conversation)
                .where(
                    Conversation.id == form.conversation_id,
                    Conversation.status == 'active'  # Optimistic lock
                )
                .values(status='in_progress')
            )
            await db_session.commit()
            
            # Check if update succeeded
            if result.rowcount == 0:
                # Conversation is already being processed or not in active state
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
                db_session=db_session, 
                user_id=user_id, 
                deliverable_id=form.deliverable_id
            )
            
            logger.info(
                f"Starting message streaming for conversation_id={form.conversation_id} "
                f"(org_id={org_id}, user_id={user_id})"
            )
            
            # Stream agent response with tool visibility
            # To use AG UI adapter instead, uncomment the line below and comment out the current streaming call
            # async for message_chunk in chat_service.send_message_with_tools_streaming_using_ag_ui(
            
            async for message_chunk in chat_service.send_message_with_tools_streaming(
                conversation_id=form.conversation_id,
                message=form.message,
                metadata=form.metadata
            ):
                # Stream each event to WebSocket
                # Event types: thinking_delta, tool_call_start, tool_call, output, done
                
                # Wrap chunk with context fields (always included outside the chunk)
                full_message = {
                    **message_chunk,
                    "action": "my_trials_deliverables_send_chat",
                    "conversation_id": form.conversation_id,
                    "deliverable_id": form.deliverable_id,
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
            
            # Set conversation status back to "active"
            await db_session.execute(
                update(Conversation)
                .where(Conversation.id == form.conversation_id)
                .values(status='active')
            )
            await db_session.commit()

    except AgentConfigurationError as e:
        logger.error(f"Agent configuration error: {str(e)}")
        error_msg = f"Agent configuration error: {str(e)}. Please ensure all agents are properly configured in the database."
        await send_ws_message('error', error_msg)
        await _reset_conversation_status(form.conversation_id)
        
    except Exception as e:
        logger.error(f"Failed to send message: {str(e)}")
        logger.error(f"Traceback: {traceback.format_exc()}")
        await send_ws_message('error', f"Failed to send message: {str(e)}")
        await _reset_conversation_status(form.conversation_id)

    # Send completion status
    await send_ws_message('status', 'complete')


async def _reset_conversation_status(conversation_id: int):
    """Helper to reset conversation status to 'active' on error"""
    try:
        from common.db.session import get_async_session
        
        async with get_async_session() as db_session:
            await db_session.execute(
                update(Conversation)
                .where(Conversation.id == conversation_id)
                .values(status='active')
            )
            await db_session.commit()
            logger.info(f"Reset conversation {conversation_id} status to 'active'")
            return True
    except Exception as reset_error:
        logger.error(
            f"Failed to reset conversation {conversation_id} status: {reset_error}",
            exc_info=True
        )
        return False

