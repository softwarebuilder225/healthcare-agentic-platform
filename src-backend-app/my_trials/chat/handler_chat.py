"""
Unified Protocol Chat Handler - All sections use the same API

This handler provides a single, consistent interface for ALL protocol chat operations.
Every section (content sections, KB, general chat, etc.) is treated identically.

UNIFIED ARCHITECTURE:
- All sections use section_id (no agent_type routing needed)
- ChatService automatically determines agent configuration from section
- KB and General Chat are real sections in the database (not special cases)
- Zero code duplication - one API for everything

MESSAGE SENDING OPTIONS:

   A. REST API (Simple, No Streaming):
      - handler_send_message
      - Returns complete response at once
      - Use for: Testing, REST APIs, simple integrations

   B. WebSocket (Simple Status Updates):
      - handler_send_message_websocket
      - Shows "processing" and "complete" status
      - Does NOT stream tool calls or thinking
      - Use for: Basic real-time chat without advanced features

   C. WebSocket (Advanced Tool Streaming) ⭐ RECOMMENDED FOR PRODUCTION:
      - handler_send_message_websocket_tool
      - Streams thinking deltas, tool calls, and output in real-time
      - Best UX - user sees agent's process transparently
      - Use for: Production chat, complex agents, best user experience

   D. Server-Sent Events (SSE Streaming):
      - handler_send_message_stream
      - HTTP-based streaming (not WebSocket)
      - Use for: Browsers without WebSocket support, mobile apps

USAGE EXAMPLES:

# Content Section (Statistical Design):
form = EnterChatForm(
    user_id=1,
    deliverable_id=15,
    section_id=27  # Objectives section from section_list table
)

# Knowledge Base Section:
form = EnterChatForm(
    user_id=1,
    deliverable_id=15,
    section_id=123  # KB section from section_list table (section_type=KNOWLEDGE_BASE)
)

# General Chat Section:
form = EnterChatForm(
    user_id=1,
    deliverable_id=15,
    section_id=124  # General section from section_list table (section_type=GENERAL_CHAT)
)

KEY INSIGHT:
All sections (Objectives, Design, KB, General Chat, etc.) exist as rows in the 
section_list table. The handler doesn't need to know what type of section it is - 
ChatService handles all the routing internally based on the section's configuration.
"""
import json
import logging
import os

from typing import Dict, Any, AsyncGenerator
from fastapi import HTTPException
    
from common.db.dependencies                 import DBSession
from common.models.api_models               import StandardResponse, ResponseStatus
from common.models.protocol.chat_models     import (
    EnterChatForm, GetConversationsForm, SendMessageForm,
    GetConversationHistoryForm, LoadMoreMessagesForm, DeleteConversationForm
)

from my_trials._util.chat_service            import ChatService
from common.utils.utils_websocket           import websocket_manager, Message
from _agents._base                 import AgentConfigurationError

logger = logging.getLogger(__name__)


# ============================================================================
# CONVERSATION LIFECYCLE
# ============================================================================

async def handler_enter_chat(
    form: EnterChatForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for entering any chat section
    
    PURPOSE:
    - Entry point when user opens a chat for any section
    - Gets or creates a conversation for the specified section
    - Returns conversation data with recent messages
    - PREVENTS duplicate initialization if user refreshes during setup
    
    FLOW:
    1. Check for existing conversation (even if initializing)
    2. If initializing/in_progress, return that conversation (don't create new)
    3. Otherwise get or create conversation
    4. Load recent messages
    5. Return conversation metadata + messages + chat_status
    
    RESPONSE:
    {
        "conversation_id": int,
        "is_new": bool,
        "title": str,
        "status": str,
        "chat_status": str,  # "initializing", "in_progress", "active"
        "message_count": int,
        "messages": [...],
        "has_more": bool
    }
    
    USAGE:
    - Content section: section_id=27 (Objectives, Design, etc.)
    - KB section: section_id=123 (Knowledge Base section)
    - General section: section_id=124 (General Chat section)
    - Force new conversation: force_new=True
    
    NOTE: All sections are treated identically - the section_id comes from 
    the section_list table regardless of section type.
    """
    try:
        from my_trials._util.utils_section_agents import get_latest_conversation_for_section
        from datetime import datetime, timezone, timedelta
        
        # Only check for existing conversation if NOT force_new
        # If force_new=True, user explicitly wants a new conversation
        if not form.force_new:
            existing = await get_latest_conversation_for_section(
                db, form.deliverable_id, form.user_id, form.section_id
            )
            
            # If conversation exists and is initializing/in_progress, return it
            # This prevents duplicate initialization if user refreshes
            if existing and existing.status.value in ['initializing', 'in_progress']:
                # Check if it's been too long (more than 10 minutes)
                time_elapsed = datetime.now(timezone.utc) - existing.updated_at
                if time_elapsed > timedelta(minutes=10):
                    # Stuck conversation - mark as active and continue
                    logger.warning(f"Conversation {existing.id} stuck in {existing.status.value} for {time_elapsed}. Resetting to active.")
                    from sqlalchemy import update
                    from common.sqlalchemy_models.my_trials._general.chat import Conversation
                    await db.execute(
                        update(Conversation)
                        .where(Conversation.id == existing.id)
                        .values(status='active')
                    )
                    await db.commit()
                else:
                    # Still processing - return existing conversation
                    logger.info(f"Conversation {existing.id} is {existing.status.value}. Returning existing conversation.")
                    
                    # Load messages for this conversation
                    messages_data = await ChatService(
                        db_session=db,
                        user_id=form.user_id,
                        deliverable_id=form.deliverable_id
                    ).get_conversation_messages(
                        conversation_id=existing.id,
                        limit=50
                    )
                    
                    return StandardResponse(
                        status=ResponseStatus.SUCCESS,
                        message=f"Conversation is currently {existing.status.value}",
                        data={
                            "conversation_id": existing.id,
                            "is_new": False,
                            "title": existing.title,
                            "status": existing.status.value,
                            "chat_status": existing.status.value,  # For frontend to block UI
                            "message_count": existing.message_count,
                            "messages": messages_data.get("messages", []),
                            "has_more": messages_data.get("has_more", False)
                        }
                    )
        
        chat_service = ChatService(
            db_session=db, 
            user_id=form.user_id, 
            deliverable_id=form.deliverable_id
        )
        
        # Get or create conversation
        conversation_data = await chat_service.get_or_create_conversation(
            section_id=form.section_id,
            force_new=form.force_new,
            title=form.title
        )
        
        # Load recent messages for the conversation
        conversation_id = conversation_data["conversation_id"]
        
        # Optimize message loading based on conversation state
        if not conversation_data["is_new"]:
            # Existing conversation - load recent messages (default: 50, configurable)
            messages_data = await chat_service.get_conversation_messages(
                conversation_id=conversation_id,
                limit=50  # Load last 50 messages
            )
            conversation_data["messages"] = messages_data.get("messages", [])
            conversation_data["has_more"] = messages_data.get("has_more", False)
        else:
            # New conversation - just get the initial greeting (limit=1)
            messages_data = await chat_service.get_conversation_messages(
                conversation_id=conversation_id,
                limit=1
            )
            conversation_data["messages"] = messages_data.get("messages", [])
            conversation_data["has_more"] = False
        
        # Add chat_status for frontend
        conversation_data["chat_status"] = conversation_data.get("status", "active")
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Conversation started successfully",
            data=conversation_data
        )
            
    except ValueError as e:
        logger.error(f"Validation error: {str(e)}")
        raise HTTPException(status_code=400, detail=str(e))
    except AgentConfigurationError as e:
        logger.error(f"Agent configuration error: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Agent configuration error: {str(e)}. Please ensure all agents are properly configured in the database."
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to enter chat: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to enter chat: {str(e)}")


async def handler_get_conversations(
    form: GetConversationsForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for getting all conversations for a section
    
    PURPOSE:
    - Get list of all conversations for a specific section
    - Used to populate the conversation history sidebar
    
    FLOW:
    1. Fetch all conversations for the section from database
    2. Return formatted list with metadata
    
    USAGE:
    - Any section type: just pass section_id
    - Works identically for content sections, KB, general chat, etc.
    
    NOTE: All sections are treated the same - no special logic needed.
    """
    try:
        chat_service = ChatService(
            db_session=db, 
            user_id=form.user_id, 
            deliverable_id=form.deliverable_id
        )

        # Unified API: get conversations for any section type
        conversations = await chat_service.get_conversations_for_section(
            section_id=form.section_id
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Conversations retrieved successfully",
            data=conversations
        )

    except ValueError as e:
        logger.error(f"Validation error: {str(e)}")
        raise HTTPException(status_code=400, detail=str(e))
    except AgentConfigurationError as e:
        logger.error(f"Agent configuration error: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Agent configuration error: {str(e)}. Please ensure all agents are properly configured in the database."
        )
    except Exception as e:
        logger.error(f"Failed to get conversations: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to get conversations: {str(e)}")


async def handler_get_conversation_history(
    form: GetConversationHistoryForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for getting conversation history with timestamp-based pagination
    
    PURPOSE:
    - Load messages for a specific conversation
    - Supports pagination for long conversations
    
    FLOW:
    1. Fetch messages from database (newest first)
    2. Apply pagination using timestamp
    3. Return messages with metadata
    
    NOTE: Works identically for all section types - no special logic needed.
    """
    try:
        chat_service = ChatService(
            db_session=db, 
            user_id=form.user_id, 
            deliverable_id=form.deliverable_id
        )
        
        conversation_data = await chat_service.get_conversation_messages(
            conversation_id=form.conversation_id,
            limit=form.limit or 50,
            before_timestamp=form.before_timestamp
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Conversation history retrieved successfully",
            data=conversation_data
        )

    except AgentConfigurationError as e:
        logger.error(f"Agent configuration error: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Agent configuration error: {str(e)}. Please ensure all agents are properly configured in the database."
        )
    except Exception as e:
        logger.error(f"Failed to get conversation history: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to get conversation history: {str(e)}")


async def handler_load_more_messages(
    form: LoadMoreMessagesForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for loading more messages using timestamp-based pagination
    
    PURPOSE:
    - Load older messages when user scrolls up in chat
    - Efficient pagination using timestamps (not offset/limit)
    
    FLOW:
    1. Fetch messages before specified timestamp
    2. Return paginated results
    
    NOTE: Works identically for all section types.
    """
    try:
        chat_service = ChatService(
            db_session=db, 
            user_id=form.user_id, 
            deliverable_id=form.deliverable_id
        )
        
        messages_data = await chat_service.get_conversation_messages(
            conversation_id=form.conversation_id,
            limit=form.limit or 50,
            before_timestamp=form.before_timestamp
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="More messages loaded successfully",
            data=messages_data
        )

    except Exception as e:
        logger.error(f"Failed to load more messages: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to load more messages: {str(e)}")


async def handler_delete_conversation(
    form: DeleteConversationForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for deleting a conversation
    
    PURPOSE:
    - Soft-delete or hard-delete a conversation
    - Remove all associated messages
    
    FLOW:
    1. Validate user has access to conversation
    2. Delete conversation and messages
    3. Return confirmation
    
    NOTE: Works identically for all section types.
    """
    try:
        chat_service = ChatService(
            db_session=db, 
            user_id=form.user_id, 
            deliverable_id=form.deliverable_id
        )
        
        await chat_service.delete_conversation(form.conversation_id)
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Conversation deleted successfully",
            data={"conversation_id": form.conversation_id}
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to delete conversation: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to delete conversation: {str(e)}")


# ============================================================================
# MESSAGE SENDING - REST API (Simple, No Streaming)
# ============================================================================

async def handler_send_message(
    form: SendMessageForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Unified handler for sending a message (SIMPLE, NON-STREAMING)
    
    PURPOSE:
    - Send user message and get complete agent response
    - Returns full response after agent finishes processing
    - No real-time streaming
    
    FLOW:
    1. Load conversation (determines section and agent config)
    2. Send message to appropriate agent
    3. Store message and response in database
    4. Return complete response with metadata
    
    USAGE:
    - REST API calls (POST /send-message)
    - When real-time streaming is not needed
    - Testing and debugging
    
    RESPONSE FORMAT:
    {
        "message": "Agent's response text",
        "follow_up_questions": [...],
        "references_list": [...],
        "metadata": {...}
    }
    
    NOTE: ChatService automatically routes to correct agent based on 
    conversation's section configuration. No agent_type needed!
    """
    try:
        chat_service = ChatService(
            db_session=db, 
            user_id=form.user_id, 
            deliverable_id=form.deliverable_id
        )
        
        # Unified API: ChatService routes to correct agent automatically
        response = await chat_service.send_message(
            conversation_id=form.conversation_id,
            message=form.message,
            metadata=form.additional_metadata
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Message sent successfully",
            data=response
        )

    except AgentConfigurationError as e:
        logger.error(f"Agent configuration error: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Agent configuration error: {str(e)}. Please ensure all agents are properly configured in the database."
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to send message: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to send message: {str(e)}")


# ============================================================================
# MESSAGE SENDING - WEBSOCKET (Simple Status Updates)
# ============================================================================

async def handler_send_message_websocket(
    form: SendMessageForm, 
    db: DBSession, 
    connection_id: str
):
    """
    Unified handler for sending a message via WebSocket (SIMPLE, NO TOOL STREAMING)
    
    PURPOSE:
    - Send message over WebSocket for real-time status updates
    - User sees "processing" and "complete" status messages
    - Does NOT stream tool calls or thinking deltas
    
    FLOW:
    1. Send "processing" status to user
    2. Agent processes message (user sees loading state)
    3. Send complete response
    4. Send "complete" status
    
    USAGE:
    - Basic WebSocket chat without advanced streaming
    - When you want status updates but not granular streaming
    - Simpler than handler_send_message_websocket_tool
    
    MESSAGE TYPES SENT:
    - "status": processing/complete
    - "data": Complete response JSON
    - "error": Error messages
    
    NOTE: ChatService automatically routes to correct agent based on conversation.
    """
    await websocket_manager.send_message(connection_id, Message(type='status', message='processing'))

    try:
        chat_service = ChatService(
            db_session=db, 
            user_id=form.user_id, 
            deliverable_id=form.deliverable_id
        )
        
        # Determine agent type from conversation
        from my_trials._util.utils_conversation import get_conversation_by_id
        
        conversation = await get_conversation_by_id(db, form.conversation_id)
        
        if not conversation:
            await websocket_manager.send_message(
                connection_id,
                Message(type='error', message="Conversation not found")
            )
            return
        
        # Unified API: ChatService routes to correct agent automatically
        response = await chat_service.send_message(
            conversation_id=form.conversation_id,
            message=form.message,
            metadata=form.additional_metadata
        )
        
        await websocket_manager.send_message(
            connection_id, 
            Message(type='data', message=json.dumps(response))
        )

    except AgentConfigurationError as e:
        logger.error(f"Agent configuration error: {str(e)}")
        await websocket_manager.send_message(
            connection_id,
            Message(
                type='error',
                message=f"Agent configuration error: {str(e)}. Please ensure all agents are properly configured in the database."
            )
        )
    except Exception as e:
        logger.error(f"Failed to send message: {str(e)}")
        await websocket_manager.send_message(
            connection_id,
            Message(type='error', message=f"Failed to send message: {str(e)}")
        )

    await websocket_manager.send_message(connection_id, Message(type='status', message='complete'))


# ============================================================================
# MESSAGE SENDING - WEBSOCKET (Advanced Tool Streaming) ⭐ RECOMMENDED
# ============================================================================

async def handler_send_message_websocket_tool(
    form: SendMessageForm,
    connection_id: str
):
    """
    Unified handler for sending a message via WebSocket (ADVANCED, WITH TOOL STREAMING)
    
    PURPOSE:
    - Send message with REAL-TIME streaming of agent's internal process
    - User sees tool calls, thinking deltas, and reasoning as they happen
    - Provides best UX for complex agent interactions
    - Sets conversation status to prevent duplicate processing
    
    FLOW:
    1. Set status to "in_progress"
    2. Send "processing" status
    3. Stream "thinking_delta" messages (agent's reasoning)
    4. Stream "tool_call" messages (when agent uses tools)
    5. Stream "output" chunks (final response)
    6. Set status back to "active"
    7. Send "complete" status
    
    USAGE:
    - Production chat interface with advanced UX
    - When user needs transparency into agent's process
    - Debugging complex agent behaviors
    
    MESSAGE TYPES SENT:
    - "status": processing/complete
    - "thinking_delta": Agent's internal reasoning chunks
    - "tool_call_start": Agent is about to use tools
    - "tool_call": Specific tool being called (e.g., "search_knowledge_base")
    - "output": Final response chunks
    - "error": Validation or execution errors
    - "done": Agent finished
    
    NOTE: This handler is called as a background task, so we create our own DB session
    to avoid SQLAlchemy state errors when the parent session closes.
    """
    # Create a new database session for this background task
    from common.db.session import get_async_session
    from sqlalchemy.util import greenlet_spawn
    from sqlalchemy import update
    from common.sqlalchemy_models.my_trials._general.chat import Conversation
    import traceback
    
    await websocket_manager.send_message(connection_id, Message(type='status', message='processing'))

    try:
        # Create independent DB session for this background task
        # Use greenlet_spawn to ensure proper async context
        async with get_async_session() as db_session:
            # Force greenlet context initialization
            await db_session.connection()
            
            # Set conversation status to "in_progress" to prevent duplicate sends
            await db_session.execute(
                update(Conversation)
                .where(Conversation.id == form.conversation_id)
                .values(status='in_progress')
            )
            await db_session.commit()
            
            logger.info(f"Creating ChatService with user_id={form.user_id}, deliverable_id={form.deliverable_id}")
            chat_service = ChatService(
                db_session=db_session, 
                user_id=form.user_id, 
                deliverable_id=form.deliverable_id
            )
            
            logger.info(f"Starting message streaming for conversation_id={form.conversation_id}")
            # Stream response with tool calls
            async for message_chunk in chat_service.send_message_with_tools_streaming(
                conversation_id=form.conversation_id,
                message=form.message,
                metadata=form.additional_metadata
            ):
                # Stream each chunk to the WebSocket in real-time
                await websocket_manager.send_message(
                    connection_id,
                    Message(
                        type=message_chunk.get("type", "data"),
                        message=json.dumps(message_chunk)
                    )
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
        await websocket_manager.send_message(
            connection_id,
            Message(
                type='error',
                message=f"Agent configuration error: {str(e)}. Please ensure all agents are properly configured in the database."
            )
        )
        # Reset status to active on error
        try:
            async with get_async_session() as db_session:
                await db_session.execute(
                    update(Conversation)
                    .where(Conversation.id == form.conversation_id)
                    .values(status='active')
                )
                await db_session.commit()
        except Exception as reset_error:
            logger.error(f"Failed to reset conversation status: {reset_error}")
    except Exception as e:
        logger.error(f"Failed to send message: {str(e)}")
        logger.error(f"Traceback: {traceback.format_exc()}")
        await websocket_manager.send_message(
            connection_id,
            Message(type='error', message=f"Failed to send message: {str(e)}")
        )
        # Reset status to active on error
        try:
            async with get_async_session() as db_session:
                await db_session.execute(
                    update(Conversation)
                    .where(Conversation.id == form.conversation_id)
                    .values(status='active')
                )
                await db_session.commit()
        except Exception as reset_error:
            logger.error(f"Failed to reset conversation status: {reset_error}")

    await websocket_manager.send_message(connection_id, Message(type='status', message='complete'))


# ============================================================================
# MESSAGE SENDING - SERVER-SENT EVENTS (SSE Streaming)
# ============================================================================

async def handler_send_message_stream(
    form: SendMessageForm, 
    db: DBSession
) -> AsyncGenerator[str, None]:
    """
    Unified handler for sending a streaming message (SERVER-SENT EVENTS - SSE)
    
    PURPOSE:
    - Stream agent response via HTTP SSE (Server-Sent Events)
    - Alternative to WebSocket for browsers with limited WS support
    - One-way streaming from server to client
    
    FLOW:
    1. Client opens SSE connection
    2. Stream agent response chunks as they're generated
    3. Close connection when done
    
    USAGE:
    - When WebSocket is not available/supported
    - Mobile apps or restricted networks
    - Simple one-way streaming needs
    
    OUTPUT FORMAT:
    - Server-Sent Events format: 'data: {json}\n\n'
    - Each chunk is a JSON object with type and content
    
    NOTE: ChatService automatically routes to correct agent based on conversation.
    """
    try:
        chat_service = ChatService(
            db_session=db, 
            user_id=form.user_id, 
            deliverable_id=form.deliverable_id
        )
        
        # Unified API: ChatService routes to correct agent automatically
        async for chunk in chat_service.send_message_streaming(
            conversation_id=form.conversation_id,
            message=form.message,
            metadata=form.additional_metadata
        ):
            yield f"data: {chunk}\n\n"
            
    except AgentConfigurationError as e:
        yield f"data: {json.dumps({'type': 'error', 'message': f'Agent configuration error: {str(e)}'})}\n\n"
    except Exception as e:
        yield f"data: {json.dumps({'type': 'error', 'message': f'Failed to send message: {str(e)}'})}\n\n"


# ============================================================================
# CONVERSATION STATUS CHECK (Heartbeat API)
# ============================================================================

async def handler_check_conversation_status(
    conversation_id: int,
    user_id: int,
    deliverable_id: int,
    db: DBSession
) -> Dict[str, Any]:
    """
    Check conversation status (heartbeat API for frontend polling)
    
    PURPOSE:
    - Allow frontend to poll conversation status every 10 seconds
    - Determine if conversation is ready for new messages
    - Auto-release if conversation stuck in "in_progress" for > 10 minutes
    
    USAGE:
    - Frontend polls this every 10 seconds when chat UI is blocked
    - If status changes to "active", frontend unblocks UI
    - If timeout detected, backend auto-resets to "active"
    
    RESPONSE:
    {
        "conversation_id": int,
        "status": str,  # "initializing", "in_progress", "active"
        "can_send_message": bool,  # True if status is "active"
        "time_in_current_status_seconds": int,
        "is_stuck": bool  # True if stuck for > 10 minutes
    }
    """
    try:
        from my_trials._util.utils_conversation import get_conversation_by_id, validate_conversation_access
        from datetime import datetime, timezone, timedelta
        from sqlalchemy import update
        from common.sqlalchemy_models.my_trials._general.chat import Conversation
        
        # Validate access
        conversation = await validate_conversation_access(
            db, conversation_id, user_id
        )
        
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
        
        # Calculate time in current status
        time_elapsed = datetime.now(timezone.utc) - conversation.updated_at
        time_in_status_seconds = int(time_elapsed.total_seconds())
        
        # Check if stuck (> 10 minutes in initializing/in_progress)
        is_stuck = False
        if conversation.status.value in ['initializing', 'in_progress']:
            if time_elapsed > timedelta(minutes=10):
                is_stuck = True
                logger.warning(
                    f"Conversation {conversation_id} stuck in {conversation.status.value} "
                    f"for {time_elapsed}. Auto-resetting to active."
                )
                # Auto-reset to active
                await db.execute(
                    update(Conversation)
                    .where(Conversation.id == conversation_id)
                    .values(status='active')
                )
                await db.commit()
                
                # Update status for response
                conversation.status = 'active'
        
        # Determine if can send message
        can_send_message = conversation.status.value == 'active'
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Conversation status retrieved",
            data={
                "conversation_id": conversation_id,
                "status": conversation.status.value if hasattr(conversation.status, 'value') else conversation.status,
                "can_send_message": can_send_message,
                "time_in_current_status_seconds": time_in_status_seconds,
                "is_stuck": is_stuck
            }
        )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to check conversation status: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to check conversation status: {str(e)}")


# ============================================================================
# TESTING
# ============================================================================

if __name__ == "__main__":
    
    from common.utils.utils_test import test_handler
    from common.llm.config import initialize_llm_config
    
    initialize_llm_config()

    # Test cases (uncomment the ones you want to test)
    
    # ========== SECTION AGENT TESTS ==========
    
    # Test 1: Enter section chat
    request = EnterChatForm(
        user_id=1,
        active_org_id=1,
        deliverable_id=3,
        section_id=10,
        force_new=True,
    )
    result = test_handler(handler_enter_chat, request, stage='dev')
    print(result)

    # Test 2: Get conversations for section
    # request = GetConversationsForm(
    #     user_id=1,
    #     deliverable_id=3,
    #     section_id=4
    # )
    # result = test_handler(handler_get_conversations, request, stage='dev')
    # print(result)

    # Test 3: Send message to section agent
    # request = SendMessageForm(
    #     user_id=1,
    #     deliverable_id=3,
    #     conversation_id=74,
    #     message= "Could you search for FDA guidance on endpoints relevant to type 2 diabetes and neuropathic pain trials?",
    #     additional_metadata={}
    # )
    # result = test_handler(handler_send_message, request, stage='dev')
    # print(result)