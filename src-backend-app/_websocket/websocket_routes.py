"""
Unified WebSocket Routes for Real-time Features

This module provides a single WebSocket endpoint for chat functionality.
"""

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Cookie
from typing import Optional
import json
import asyncio
import logging
from pydantic import ValidationError

from common.utils.utils_websocket import websocket_manager, Message
from common.auth.dependencies import decode_token
from common.models.api_models import StandardResponse
from common.db.multi_db_session import get_multi_db_session

# Import WebSocket action forms and handlers (similar to REST API pattern)
from _websocket.chat.handler_chat_websocket import handler as send_chat_message_handler, SendChatMessageForm
from _websocket.chat.handler_get_conversation_status import handler as get_conversation_status_handler, GetConversationStatusForm
from _websocket.chat.handler_doc_generation_websocket import (
    handler_generate_new_doc, GenerateNewDocForm,
    handler_generate_existing_doc, GenerateExistingDocForm,
    handler_generate_answer, GenerateAnswerForm,
    handler_generate_existing_doc_answer, GenerateExistingDocAnswerForm,
)

logger = logging.getLogger(__name__)

websocket_router = APIRouter()

# Maximum message size (1MB) to prevent memory attacks
MAX_MESSAGE_SIZE = 1_000_000


@websocket_router.websocket("")
async def unified_websocket(
    websocket: WebSocket,
    kitsa_access_token: Optional[str] = Cookie(None)
):
    """
    Unified WebSocket endpoint for real-time features.
    
    Connection ID format: ws-{org_id}-{user_id}-{uuid} or ws-{user_id}-{uuid}
    - Supports multiple tabs per user
    - Messages broadcast to all user's tabs
    
    Actions Supported:
    - my_trials_deliverables_send_chat: Send chat messages with AI agent streaming
    - my_trials_deliverables_get_chat_status: Check conversation status (replaces REST polling)
    
    Client sends: {"action": "my_trials_deliverables_send_chat", "conversation_id": 123, "message": "..."}
    Server streams: {"type": "thinking_delta", "message": "..."}
    """
    connection_id = None
    current_user = None
    
    try:
        # Connect and get deterministic connection_id
        connection_id = await websocket_manager.connect(websocket, kitsa_access_token)
        
        # Validate token
        if not kitsa_access_token:
            await websocket_manager.send_message(
                connection_id,
                Message(type='error', message='Authentication required')
            )
            websocket_manager.disconnect(connection_id)
            return
        
        try:
            current_user = decode_token(kitsa_access_token)
        except Exception as token_err:
            # Covers old HS256 tokens (no kid), expired tokens, signature failures, etc.
            logger.warning(f"WebSocket token invalid for connection {connection_id}: {token_err}")
            await websocket_manager.send_message(
                connection_id,
                Message(type='error', message='Invalid or expired token - please log in again')
            )
            websocket_manager.disconnect(connection_id)
            return
        if not current_user or not current_user.get('sub'):
            await websocket_manager.send_message(
                connection_id,
                Message(type='error', message='Invalid token')
            )
            websocket_manager.disconnect(connection_id)
            return
        
        user_id = int(current_user['sub'])  # Convert to int for DB comparison
        org_id = int(current_user.get('active_org_id')) if current_user.get('active_org_id') else None
        
        logger.info(f"WebSocket connected: connection_id={connection_id}, user_id={user_id}, org_id={org_id}")
        
        # Broadcast user is online (optional - can be enabled when presence is needed)
        # await broadcast_user_status(user_id, org_id, 'online')
        
        # Main message loop
        while True:
            # Receive message from client
            data = await websocket.receive_text()
            
            # Validate message size
            if len(data) > MAX_MESSAGE_SIZE:
                await websocket_manager.send_message(
                    connection_id,
                    Message(
                        type='error',
                        message=f'Message too large. Maximum size is {MAX_MESSAGE_SIZE / 1024 / 1024:.1f}MB'
                    )
                )
                logger.warning(
                    f"Message too large from connection {connection_id}: {len(data)} bytes"
                )
                continue
            
            try:
                client_message = json.loads(data)
            except json.JSONDecodeError as e:
                await websocket_manager.send_message(
                    connection_id,
                    Message(type='error', message=f'Invalid JSON: {str(e)}')
                )
                logger.warning(f"Invalid JSON from connection {connection_id}: {e}")
                continue
            
            action = client_message.get('action')
            
            # Route to appropriate handler based on action (similar to REST API routing)
            if action == 'my_trials_deliverables_send_chat':
                asyncio.create_task(
                    handle_send_chat_message(client_message, connection_id, user_id, org_id)
                )
            elif action == 'my_trials_deliverables_get_chat_status':
                asyncio.create_task(
                    handle_get_conversation_status(client_message, connection_id, user_id, org_id)
                )
            elif action == 'my_trials_deliverables_generate_doc':
                asyncio.create_task(
                    handle_generate_new_doc(client_message, connection_id, user_id, org_id)
                )
            elif action == 'my_trials_deliverables_generate_existing_doc':
                asyncio.create_task(
                    handle_generate_existing_doc(client_message, connection_id, user_id, org_id)
                )
            elif action == 'my_trials_deliverables_generate_answer':
                asyncio.create_task(
                    handle_generate_answer(client_message, connection_id, user_id, org_id)
                )
            elif action == 'my_trials_deliverables_generate_existing_doc_answer':
                asyncio.create_task(
                    handle_generate_existing_doc_answer(client_message, connection_id, user_id, org_id)
                )
            else:
                await websocket_manager.send_message(
                    connection_id,
                    Message(type='error', message=f'Unknown action: {action}')
                )
    
    except WebSocketDisconnect:
        logger.info(f"WebSocket disconnected: connection_id={connection_id}")
        if connection_id:
            websocket_manager.disconnect(connection_id)
            # Broadcast user is offline (optional)
            # if current_user:
            #     await broadcast_user_status(
            #         current_user['sub'], 
            #         current_user.get('active_org_id'), 
            #         'offline'
            #     )
    
    except Exception as e:
        logger.error(f"WebSocket error for connection_id={connection_id}: {e}", exc_info=True)
        if connection_id:
            websocket_manager.disconnect(connection_id)
            try:
                await websocket.close()
            except:
                pass


# ============================================================================
# ACTION HANDLERS (Structured like REST API handlers in my_trials_routes.py)
# ============================================================================

async def handle_send_chat_message(
    message: dict,
    connection_id: str,
    user_id: int,
    org_id: Optional[int]
):
    """
    Handle send_chat_message action.
    
    Structured like REST API handlers:
    1. Get database sessions (db_m, db_t)
    2. Parse client message into Pydantic form
    3. Call handler function with form and DB sessions
    
    ✅ MULTI-TAB SUPPORT: Passes org_id and user_id to enable streaming to all user's tabs.
    Streams will continue even if user refreshes the page!
    
    Expected action:
    {
        "action": "my_trials_deliverables_send_chat",
        "conversation_id": 123,
        "message": "What are the study endpoints?",
        "deliverable_id": 15,
        "section_id": 27,
        "metadata": {}  // optional
    }
    
    Streams: thinking_delta, tool_call, output, status messages
    """
    try:
        # Get database sessions (like REST API pattern with db_m and db_t)
        async with get_multi_db_session("website") as db_m:
            async with get_multi_db_session("portal") as db_t:
                # Parse and validate client message into Pydantic form (like REST APIs)
                form = SendChatMessageForm(**message)
                
                # Call handler with validated form, DB sessions, connection_id, user context (REST API pattern)
                await send_chat_message_handler(form, db_m, db_t, connection_id, user_id, org_id)
                
    except ValidationError as e:
        # Pydantic validation failed
        logger.warning(f"Validation error for send_chat_message: {e}")
        await websocket_manager.send_message(
            connection_id,
            Message(type='error', message=f'Invalid request: {str(e)}')
        )
        
    except Exception as e:
        # Handler execution failed
        logger.error(f"Error handling send_chat_message: {e}", exc_info=True)
        await websocket_manager.send_message(
            connection_id,
            Message(type='error', message=f'Failed to send chat message: {str(e)}')
        )


async def handle_get_conversation_status(
    message: dict,
    connection_id: str,
    user_id: int,
    org_id: Optional[int]
):
    """
    Handle get_conversation_status action.
    
    PURPOSE:
    - Pure WebSocket approach - no REST polling needed
    - Check conversation status on demand
    - Frontend calls this on mount or after refresh
    
    Expected action:
    {
        "action": "my_trials_deliverables_get_chat_status",
        "conversation_id": 123
    }
    
    Response:
    {
        "type": "conversation_status",
        "conversation_id": 123,
        "status": "active",
        "can_send_message": true,
        "time_in_current_status_seconds": 45,
        "is_stuck": false
    }
    """
    try:
        # Get database sessions (like REST API pattern with db_m and db_t)
        async with get_multi_db_session("website") as db_m:
            async with get_multi_db_session("portal") as db_t:
                # Parse and validate client message into Pydantic form
                form = GetConversationStatusForm(**message)
                
                # Call handler with validated form and DB sessions (REST API pattern)
                await get_conversation_status_handler(form, db_m, db_t, connection_id, user_id, org_id)
                
    except ValidationError as e:
        # Pydantic validation failed
        logger.warning(f"Validation error for get_conversation_status: {e}")
        await websocket_manager.send_message(
            connection_id,
            Message(type='error', message=f'Invalid request: {str(e)}')
        )
        
    except Exception as e:
        # Handler execution failed
        logger.error(f"Error handling get_conversation_status: {e}", exc_info=True)
        await websocket_manager.send_message(
            connection_id,
            Message(type='error', message=f'Failed to get conversation status: {str(e)}')
        )


async def handle_generate_new_doc(
    message: dict,
    connection_id: str,
    user_id: int,
    org_id: Optional[int]
):
    """
    Handle my_trials_deliverables_generate_doc action.
    Starts or resumes the new-document generation pipeline.

    Expected action:
    {
        "action": "my_trials_deliverables_generate_doc",
        "deliverable_id": 15,
        "job_id": 42  // optional — omit to start a new job
    }
    """
    try:
        async with get_multi_db_session("website") as db_m:
            async with get_multi_db_session("portal") as db_t:
                form = GenerateNewDocForm(**message)
                await handler_generate_new_doc(form, db_m, db_t, connection_id, user_id, org_id)
    except ValidationError as e:
        logger.warning(f"Validation error for generate_new_doc: {e}")
        await websocket_manager.send_message(
            connection_id,
            Message(type='error', message=f'Invalid request: {str(e)}')
        )
    except Exception as e:
        logger.error(f"Error handling generate_new_doc: {e}", exc_info=True)
        await websocket_manager.send_message(
            connection_id,
            Message(type='error', message=f'Document generation failed: {str(e)}')
        )


async def handle_generate_existing_doc(
    message: dict,
    connection_id: str,
    user_id: int,
    org_id: Optional[int]
):
    """
    Handle my_trials_deliverables_generate_existing_doc action.
    Starts or resumes the existing-doc surgical replacement pipeline.

    Expected action:
    {
        "action": "my_trials_deliverables_generate_existing_doc",
        "deliverable_id": 15,
        "uploaded_s3_key": "uploads/trial_123/doc.docx",
        "job_id": 42  // optional
    }
    """
    try:
        async with get_multi_db_session("website") as db_m:
            async with get_multi_db_session("portal") as db_t:
                form = GenerateExistingDocForm(**message)
                await handler_generate_existing_doc(form, db_m, db_t, connection_id, user_id, org_id)
    except ValidationError as e:
        logger.warning(f"Validation error for generate_existing_doc: {e}")
        await websocket_manager.send_message(
            connection_id,
            Message(type='error', message=f'Invalid request: {str(e)}')
        )
    except Exception as e:
        logger.error(f"Error handling generate_existing_doc: {e}", exc_info=True)
        await websocket_manager.send_message(
            connection_id,
            Message(type='error', message=f'Existing-doc generation failed: {str(e)}')
        )


async def handle_generate_answer(
    message: dict,
    connection_id: str,
    user_id: int,
    org_id: Optional[int]
):
    """
    Handle my_trials_deliverables_generate_answer action.
    Submits user answers to a paused job and resumes the pipeline.

    Expected action:
    {
        "action": "my_trials_deliverables_generate_answer",
        "job_id": 42,
        "answers": {"0": "confirmed", "1": "skip", "full_protocol_objectives_endpoints": "replace"}
    }
    """
    try:
        async with get_multi_db_session("website") as db_m:
            async with get_multi_db_session("portal") as db_t:
                form = GenerateAnswerForm(**message)
                await handler_generate_answer(form, db_m, db_t, connection_id, user_id, org_id)
    except ValidationError as e:
        logger.warning(f"Validation error for generate_answer: {e}")
        await websocket_manager.send_message(
            connection_id,
            Message(type='error', message=f'Invalid request: {str(e)}')
        )
    except Exception as e:
        logger.error(f"Error handling generate_answer: {e}", exc_info=True)
        await websocket_manager.send_message(
            connection_id,
            Message(type='error', message=f'Submitting answers failed: {str(e)}')
        )


async def handle_generate_existing_doc_answer(
    message: dict,
    connection_id: str,
    user_id: int,
    org_id: Optional[int]
):
    """
    Handle my_trials_deliverables_generate_existing_doc_answer action.
    Submits user confirm/reject answers to a paused existing-doc job and resumes the pipeline.

    Expected action:
    {
        "action": "my_trials_deliverables_generate_existing_doc_answer",
        "job_id": 42,
        "answers": {"full_protocol_objectives_endpoints": "confirm", "full_protocol_study_design": "reject"}
    }
    """
    try:
        async with get_multi_db_session("website") as db_m:
            async with get_multi_db_session("portal") as db_t:
                form = GenerateExistingDocAnswerForm(**message)
                await handler_generate_existing_doc_answer(form, db_m, db_t, connection_id, user_id, org_id)
    except ValidationError as e:
        logger.warning(f"Validation error for generate_existing_doc_answer: {e}")
        await websocket_manager.send_message(
            connection_id,
            Message(type='error', message=f'Invalid request: {str(e)}')
        )
    except Exception as e:
        logger.error(f"Error handling generate_existing_doc_answer: {e}", exc_info=True)
        await websocket_manager.send_message(
            connection_id,
            Message(type='error', message=f'Submitting existing-doc answers failed: {str(e)}')
        )

