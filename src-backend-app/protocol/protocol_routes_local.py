from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from typing import Optional, AsyncGenerator
import json
from datetime import datetime
import os

# Set default TYPE for protocol routes
os.environ.setdefault("TYPE", "portal")

from common.db.dependencies import DBSession

# Import handlers and form models
from protocol.sections.create.handler_protocol_sections_create import (
    handler_get_conversations_for_section, 
    handler_get_conversation_history,
    handler_start_conversation, 
    handler_send_message, 
    handler_send_message_stream
)
from common.models.protocol.chat_models import (EnterSectionChatForm, GetConversationsForSectionForm,  GetConversationHistoryForm, 
                                                StartConversationForm, SendMessageForm)

# Create router with prefix and tag  
local_router = APIRouter()

# ===== Local Testing Routes (No Authentication) - Updated to use handlers =====
@local_router.post("/local/start-conversation")
async def local_start_conversation(
    db: DBSession,
    protocol_id: str,
    section_type: str,
    title: Optional[str] = None,
    user_id: int = 8,  # Default test user
):
    """
    🧪 LOCAL: Start conversation without authentication
    
    **Example usage:**
    ```
    POST /protocol/local/start-conversation?protocol_id=KP-1234B123&section_type=objectives_endpoints
    ```
    """
    form = StartConversationForm(
        user_id=user_id,
        protocol_id=int(protocol_id),
        section_id=1,  # Default section ID for testing
        title=title or f"Test {section_type.replace('_', ' ').title()}",
        model_id=1  # Default model ID for testing
    )
    
    result = await handler_start_conversation(form, db)
    return {
        "conversation_id": result.get("conversation_id"),
        "protocol_id": protocol_id,
        "section_type": section_type,
        "user_id": user_id,
        "message": f"✅ Started conversation for {section_type}"
    }

@local_router.post("/local/send-message")
async def local_send_message(
    db: DBSession,
    conversation_id: str,
    protocol_id: str,
    message: str,
    model_id: int,
    section_id:int
):
    """
    🧪 LOCAL: Send message without authentication
    
    **Example usage:**
    ```
    POST /protocol/local/send-message
    {
        "conversation_id": "uuid-here",
        "protocol_id": "KP-1234B123", 
        "message": "I want to design a Phase 2 oncology trial"
    }
    ```
    """
    form = SendMessageForm(
        user_id=8,  # Default test user
        active_org_id=None,
        conversation_id=conversation_id,
        message=message,
        model_id=model_id,
        section_id= section_id,
    )
    
    response = await handler_send_message(form, db)
    return {
        "agent_response": response,
        "debug_info": {
            "conversation_id": conversation_id,
            "user_message": message,
            "model_id": model_id
        }
    }

@local_router.post("/local/send-message-stream")
async def local_send_message_stream(
    db: DBSession,
    conversation_id: str,
    protocol_id: str,
    message: str,
    model_id: int,
    section_id: int
):
    """
    🧪 LOCAL: Send message with streaming response (no authentication)
    
    **Example usage:**
    ```
    POST /protocol/local/send-message-stream
    {
        "conversation_id": "uuid-here",
        "protocol_id": "KP-1234B123", 
        "message": "I want to design a Phase 2 oncology trial"
    }
    ```
    """
    form = SendMessageForm(
        user_id=8,  # Default test user
        active_org_id=None,
        conversation_id=conversation_id,
        message=message,
        model_id=model_id,
        setion_id=section_id
    )
    
    async def generate_stream() -> AsyncGenerator[str, None]:
        try:
            async for chunk in handler_send_message_stream(form, db):
                yield chunk
        except Exception as e:
            error_chunk = {
                "type": "error", 
                "content": f"Streaming error: {str(e)}",
                "timestamp": datetime.now().isoformat()
            }
            yield f"data: {json.dumps(error_chunk)}\n\n"
        
        # Send end marker
        yield f"data: {json.dumps({'type': 'stream_end'})}\n\n"
    
    return StreamingResponse(
        generate_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "*",
        }
    )

@local_router.get("/local/conversation/{conversation_id}/history")
async def local_get_conversation_history(
    conversation_id: str,
    db: DBSession
):
    """🧪 LOCAL: Get conversation history"""
    form = GetConversationHistoryForm(conversation_id=conversation_id)
    return await handler_get_conversation_history(form, db)

@local_router.get("/local/conversations")
async def local_get_conversations(
    db: DBSession,
    protocol_id: str = "KP-1234B123",
    section_id: int = 1, 
    user_id: int = 8,
):
    """🧪 LOCAL: Get all conversations with defaults"""
    form = GetConversationsForSectionForm(
        user_id=user_id,
        protocol_id=int(protocol_id),
        section_id=section_id
    )
    
    conversations = await handler_get_conversations_for_section(form, db)
    return {
        "conversations": conversations,
        "debug_info": {
            "protocol_id": protocol_id,
            "section_id": section_id,
            "user_id": user_id,
            "total_count": len(conversations.get("conversations", []))
        }
    }

@local_router.get("/local/test-data")
async def local_get_test_data():
    """🧪 LOCAL: Get common test data for quick testing"""
    return {
        "common_protocol_ids": ["KP-1234B123", "KP-TEST-001"],
        "section_types": [
            "objectives_endpoints",
            "study_design", 
            "eligibility_criteria",
            "study_intervention",
            "schedule_activities",
            "statistical_considerations"
        ],
        "test_messages": [
            "I want to design a Phase 2 oncology trial",
            "What should be the primary endpoint?",
            "Help me with inclusion criteria",
            "What's the recommended sample size?"
        ],
        "example_conversation_flow": {
            "1": "Start conversation with section type",
            "2": "Send initial message about your trial",
            "3": "Continue conversation to gather requirements",
            "4": "Review history to see gathered information"
        }
    }
