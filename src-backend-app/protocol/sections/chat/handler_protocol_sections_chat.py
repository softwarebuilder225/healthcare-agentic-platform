"""
MESSAGE SENDING (Choose based on your needs):

   A. REST API (Simple, No Streaming):
      - handler_send_message
      - Returns complete response at once
      - Use for: Testing, REST APIs, simple integrations

   B. WebSocket (Simple Status Updates):
      - handler_send_message_websocket
      - Shows \"processing\" and \"complete\" status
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

WHICH HANDLER SHOULD YOU USE?

For most production chat interfaces:
✅ Use handler_send_message_websocket_tool
   - Real-time updates
   - Shows tool calls and thinking
   - Best UX

For simple REST API:
✅ Use handler_send_message
   - No streaming needed
   - Simple request/response

For basic WebSocket without tool streaming:
✅ Use handler_send_message_websocket
   - Simpler than _tool variant
   - Just status updates

For SSE (when WebSocket not available):
✅ Use handler_send_message_stream
   - HTTP-based streaming
   - No WebSocket needed
"""
import json
import logging
import os

from typing import Dict, Any, List, AsyncGenerator
from fastapi import HTTPException
from sqlalchemy import select
    
from common.utils.utils_logging             import logger
from common.db.dependencies                 import DBSession
from common.models.api_models               import StandardResponse, ResponseStatus
from common.models.protocol.chat_models     import (SendMessageForm, EnterSectionChatForm, GetConversationsForSectionForm,
                                                    GetConversationHistoryForm, LoadMoreMessagesForm, DeleteConversationForm)

from protocol.utils.chat_service            import ChatService
from protocol.utils.utils_websocket         import websocket_manager, Message
from protocol._agents._base                 import AgentConfigurationError


async def handler_enter_section_chat(
    form: EnterSectionChatForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for entering a section chat
    
    PURPOSE:
    - Entry point when user clicks on a protocol section to start/continue chatting
    - Gets or creates a conversation for the section
    - Returns conversation data with recent messages
    
    FLOW:
    1. Get latest conversation OR create new one (if force_new=True)
    2. Load recent messages (default: 50, configurable)
    3. Return conversation metadata + messages
    
    USAGE:
    - Initial page load for a section chat
    - User clicks "New Conversation" button
    - Returning to an existing conversation
    """
    try:
        # Create simplified chat service
        chat_service = ChatService(db_session=db, user_id=form.user_id, protocol_id=form.protocol_id)
        
        # Get or create conversation
        conversation_data = await chat_service.get_or_create_conversation(
            section_id=form.section_id,
            force_new=getattr(form, 'force_new', False),
            title=getattr(form, 'title', None)
        )
        
        # If it's an existing conversation, get recent messages
        if not conversation_data["is_new"]:
            messages = await chat_service.get_conversation_messages(
                conversation_id=conversation_data["conversation_id"],
                limit=form.message_limit or 50
            )
            conversation_data["messages"] = messages["messages"]
            conversation_data["has_more"] = messages["has_more"]
        else:
            # New conversation - get the initial greeting
            messages = await chat_service.get_conversation_messages(
                conversation_id=conversation_data["conversation_id"],
                limit=1
            )
            conversation_data["messages"] = messages["messages"]
            conversation_data["has_more"] = False
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Conversation started successfully",
            data=conversation_data
        )
            
    except HTTPException:
        # Re-raise HTTP exceptions as-is
        raise
    except Exception as e:
        logger.error(f"Failed to enter section chat: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=500, 
            detail=f"Failed to enter section chat: {str(e)}"
        )


async def handler_get_conversations_for_section(
    form: GetConversationsForSectionForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for getting all conversations for a section - for the sidebar
    """
    try:
        chat_service = ChatService(db_session=db, user_id=form.user_id, protocol_id=form.protocol_id)
        
        conversations = await chat_service.get_conversations_for_section(
            section_id=form.section_id
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Conversations retrieved successfully",
            data=conversations
        )

    except AgentConfigurationError as e:
        logger.error(f"Agent configuration error: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Agent configuration error: {str(e)}. Please ensure all agents are properly configured in the database."
        )
    except Exception as e:
        logger.error(f"Failed to get conversations: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Failed to get conversations: {str(e)}"
        )


async def handler_get_conversation_history(
    form: GetConversationHistoryForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for getting conversation history with timestamp-based pagination
    """
    try:
        chat_service = ChatService(db_session=db, user_id=form.user_id, protocol_id=form.protocol_id)
        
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
        raise HTTPException(
            status_code=500, 
            detail=f"Failed to get conversation history: {str(e)}"
        )


async def handler_send_message(
    form: SendMessageForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for sending a message (SIMPLE, NON-STREAMING)
    
    PURPOSE:
    - Send user message and get complete agent response
    - Used for REST API endpoints (non-real-time)
    - Returns full response after agent finishes processing
    
    FLOW:
    1. User sends message
    2. Agent processes (user waits)
    3. Return complete response with all metadata
    
    USAGE:
    - REST API calls (POST /send-message)
    - When real-time streaming is not needed
    - Testing and debugging
    
    DIFFERENCE FROM OTHER HANDLERS:
    - No streaming - returns complete response at once
    - No WebSocket - simple HTTP request/response
    - No tool call visibility - user sees only final result
    """
    try:
        chat_service = ChatService(db_session=db, user_id=form.user_id, protocol_id=form.protocol_id)
        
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
    except Exception as e:
        logger.error(f"Failed to send message: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Failed to send message: {str(e)}"
        )


async def handler_send_message_websocket(form: SendMessageForm, db: DBSession, connection_id: str):
    """
    Handler for sending a message via WebSocket (SIMPLE, NO TOOL STREAMING)
    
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
    
    DIFFERENCE FROM handler_send_message_websocket_tool:
    - Does NOT show tool calls in real-time
    - Does NOT stream "thinking" deltas
    - Simpler, less verbose output
    - Use this for basic chat, use _tool variant for advanced UX
    """
    await websocket_manager.send_message(connection_id, Message(type='status', message='processing'))

    try:
        chat_service = ChatService(db_session=db, user_id=form.user_id, protocol_id=form.protocol_id)
        
        response = await chat_service.send_message(
            conversation_id=form.conversation_id,
            message=form.message,
            metadata=form.additional_metadata
        )
        
        await websocket_manager.send_message(connection_id, Message(type='data', message=json.dumps(response)))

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
            Message(
                type='error',
                message=f"Failed to send message: {str(e)}"
            )
        )

    await websocket_manager.send_message(connection_id, Message(type='status', message='complete'))

async def handler_send_message_websocket_tool(form: SendMessageForm, connection_id: str):
    """
    Handler for sending a message via WebSocket (ADVANCED, WITH TOOL STREAMING)
    
    PURPOSE:
    - Send message with REAL-TIME streaming of agent's internal process
    - User sees tool calls, thinking deltas, and reasoning as they happen
    - Provides best UX for complex agent interactions
    
    FLOW:
    1. Send "processing" status
    2. Stream "thinking_delta" messages (agent's reasoning)
    3. Stream "tool_call" messages (when agent uses tools)
    4. Stream "output" chunks (final response)
    5. Send "complete" status
    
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
    
    WHY USE THIS vs handler_send_message_websocket:
    - TRANSPARENCY: User sees what agent is doing
    - UX: Shows "thinking..." and "searching knowledge base..." states
    - DEBUGGING: Easier to see where agent gets stuck
    - ENGAGEMENT: More interactive, less "black box"
    
    TECHNICAL DETAILS:
    - Uses agent.iter() for granular streaming control
    - Handles Pydantic validation errors gracefully
    - Streams thinking deltas from OpenAI o1/o3 models
    - Shows tool calls from function calling
    
    NOTE: This handler is called as a background task, so we create our own DB session
    to avoid session lifecycle issues with FastAPI's dependency injection.
    """
    # Create a new database session for this background task
    # This prevents SQLAlchemy state errors when the parent session closes
    from common.db.session import get_async_session
    
    await websocket_manager.send_message(connection_id, Message(type='status', message='processing'))

    try:
        # Create independent DB session for this background task
        async with get_async_session() as db_session:
            chat_service = ChatService(db_session=db_session, user_id=form.user_id, protocol_id=form.protocol_id)
            
            # Use ADVANCED tool streaming method - THIS IS AN ASYNC GENERATOR!
            # We MUST iterate through it to consume the yielded chunks
            async for message_chunk in chat_service.send_message_with_tools_streaming(
                conversation_id=form.conversation_id,
                message=form.message,
                metadata=form.additional_metadata
            ):
                # Stream each chunk to the WebSocket in real-time
                # Each chunk has "type" and "content" fields
                # For "done" message, send full JSON to include metadata
                await websocket_manager.send_message(
                    connection_id,
                    Message(
                        type=message_chunk.get("type", "data"),
                        message=json.dumps(message_chunk)
                    )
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
        logger.error(f"Failed to send message: {str(e)}", exc_info=True)
        await websocket_manager.send_message(
            connection_id,
            Message(
                type='error',
                message=f"Failed to send message: {str(e)}"
            )
        )

    await websocket_manager.send_message(connection_id, Message(type='status', message='complete'))

async def handler_send_message_stream(
    form: SendMessageForm, 
    db: DBSession
) -> AsyncGenerator[str, None]:
    """
    Handler for sending a streaming message (SERVER-SENT EVENTS - SSE)
    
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
    
    DIFFERENCE FROM WEBSOCKET:
    - HTTP-based (not WebSocket protocol)
    - One-way only (server → client)
    - Simpler connection management
    - Automatic reconnection in browsers
    
    OUTPUT FORMAT:
    - Server-Sent Events format: 'data: {json}\n\n'
    - Each chunk is a JSON object with type and content
    """
    try:
        chat_service = ChatService(db_session=db, user_id=form.user_id, protocol_id=form.protocol_id)
        
        async for chunk in chat_service.send_message_streaming(
            conversation_id=form.conversation_id,
            message=form.message,
            metadata=form.additional_metadata
        ):
            yield f"data: {json.dumps(chunk)}\n\n"
            
    except AgentConfigurationError as e:
        logger.error(f"Agent configuration error in streaming: {str(e)}")
        yield f"data: {json.dumps({'type': 'error', 'error': f'Agent configuration error: {str(e)}. Please ensure all agents are properly configured in the database.'})}\n\n"
    except Exception as e:
        logger.error(f"Failed to send streaming message: {str(e)}")
        yield f"data: {json.dumps({'type': 'error', 'error': f'Failed to send streaming message: {str(e)}'})}\n\n"


async def handler_load_more_messages(
    form: LoadMoreMessagesForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for loading more messages using timestamp-based pagination
    """
    try:
        chat_service = ChatService(db_session=db, user_id=form.user_id, protocol_id=form.protocol_id)
        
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
        raise HTTPException(
            status_code=500, 
            detail=f"Failed to load more messages: {str(e)}"
        )


async def handler_delete_conversation(
    form: DeleteConversationForm, 
    db: DBSession
) -> Dict[str, Any]:
    """
    Handler for deleting a conversation
    
    PURPOSE:
    - Delete a conversation and all its associated data
    - Validates user has permission to delete
    - Removes conversation, messages, and agent state
    
    FLOW:
    1. Validate user has access to conversation
    2. Delete all messages
    3. Delete agent state
    4. Delete conversation
    5. Commit transaction
    
    USAGE:
    - User clicks "Delete Conversation" in UI
    - Cleanup old test conversations
    - Remove unwanted conversation history
    """
    try:
        chat_service = ChatService(db_session=db, user_id=form.user_id, protocol_id=form.protocol_id)
        
        await chat_service.delete_conversation(
            conversation_id=form.conversation_id
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Conversation deleted successfully",
            data={"conversation_id": form.conversation_id}
        )

    except HTTPException:
        # Re-raise HTTP exceptions as-is
        raise
    except Exception as e:
        logger.error(f"Failed to delete conversation: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Failed to delete conversation: {str(e)}"
        )


if __name__ == "__main__":
    os.environ['TYPE'] = 'website'
    
    from common.utils.utils_test import test_handler
    from common.llm.config import initialize_llm_config
    
    initialize_llm_config()

    # Test cases (uncomment the ones you want to test)
    
    # Test 1: Enter section chat
    # request = EnterSectionChatForm(
    #     user_id=1,
    #     active_org_id=1,
    #     protocol_id=1,
    #     section_id=27
    # )
    # result = test_handler(handler_enter_section_chat, request, stage='dev')
    # print(result)

    # Test 2: Get conversations for section
    # request = GetConversationsForSectionForm(
    #     user_id=1,
    #     protocol_id=6,
    #     section_id=8
    # )
    # result = test_handler(handler_get_conversations_for_section, request, stage='dev')
    # print(result)

    # Test 3: Get conversation history
    # request = GetConversationHistoryForm(
    #     user_id=1,
    #     protocol_id=1,
    #     conversation_id=31,
    # )
    # result = test_handler(handler_get_conversation_history, request, stage='dev')
    # print(result)

    # Test 4: Force new conversation
    request = EnterSectionChatForm(
        user_id=1,
        active_org_id=1,
        protocol_id=1,
        section_id=36,
        force_new=True,
    )
    result = test_handler(handler_enter_section_chat, request, stage='dev')
    print(result)

    # Test 5: Send message (with tool logging)
    # request = SendMessageForm(
    #     user_id=1,
    #     protocol_id=1,
    #     conversation_id=31,
    #     message="What specific concordance thresholds and statistical metrics would be most defensible for regulatory review, and how do we determine adequate sample size for the agreement study?",
    #     additional_metadata={}
    # )
    # result = test_handler(handler_send_message, request, stage='dev')
    # print(result)

    # Test 6: Load more messages (pagination test)
    # load_more_request = LoadMoreMessagesForm(
    #     user_id=1,
    #     protocol_id=6,
    #     conversation_id=41,
    #     before_timestamp="2025-10-23T22:30:15.123456",
    #     limit=5
    # )
    # result = test_handler(handler_load_more_messages, load_more_request, stage='dev')
    # print(result)

    # Test 7: Delete conversation
    # delete_request = DeleteConversationForm(
    #     user_id=1,
    #     protocol_id=1,
    #     conversation_id=129
    # )
    # result = test_handler(handler_delete_conversation, delete_request, stage='dev')
    # print(result)
 