from fastapi import APIRouter, Path, Query, Depends, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
from typing import Dict, Any, List, Optional, Annotated, AsyncGenerator
from sqlalchemy import select
from sqlalchemy.orm import selectinload
import json
from datetime import datetime
import os

# Set default TYPE for protocol routes
os.environ.setdefault("TYPE", "portal")

from common.db.dependencies import DBSession
from common.auth.dependencies import get_current_user_id, get_optional_user_active_org_id
from common.models.api_models import StandardResponse, ResponseStatus
from common.cache.redis_dependencies import RedisSession
from common.models.protocol.chat_models import StartConversationRequest, SendMessageRequest, GetConversationsRequest, ApproveSectionRequest
from common.sqlalchemy_models.protocol.enum import ConversationStatus
from common.sqlalchemy_models.protocol.chat import Conversation, ConversationMessage
from common.sqlalchemy_models.protocol.sections import ProtocolSection
from common.sqlalchemy_models.protocol.knowledge_base import KnowledgeBase
from common.sqlalchemy_models.protocol.generate import GeneratedDocument

# Import from utils (the correct location)
from protocol.utils.utils_chat import get_conversation_manager, ConversationManager
from protocol.utils.utils_generate import DocumentGenerationService, get_document_service

# Create router with prefix and tag  
local_router = APIRouter()

UserID = Annotated[int, Depends(get_current_user_id)]
ActiveOrgId = Annotated[Optional[int], Depends(get_optional_user_active_org_id)]

# ===== Chat Routes with Authentication =====
@local_router.post("/api/protocols/{protocol_id}/conversations")
async def start_conversation(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    protocol_id: str,
    request: StartConversationRequest,
    manager: ConversationManager = Depends(get_conversation_manager),
):
    """Start a new conversation for a protocol section"""
    request.protocol_id = protocol_id
    request.user_id = user_id  # Fix: set user_id properly
    conversation_id = await manager.start_conversation(request)
    return {"conversation_id": conversation_id}

@local_router.post("/api/conversations/{conversation_id}/messages")
async def send_message(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    conversation_id: str,
    request: SendMessageRequest,
    manager: ConversationManager = Depends(get_conversation_manager),
):
    """Send a message in a conversation"""
    request.conversation_id = conversation_id  # Fix: set conversation_id properly
    response = await manager.send_message(request)
    return response

@local_router.get("/api/conversations/{conversation_id}/history")
async def get_conversation_history(
    conversation_id: str,
    manager: ConversationManager = Depends(get_conversation_manager)
):
    """Get conversation history and current state"""
    return await manager.get_conversation_history(conversation_id)

@local_router.post("/api/sections/{section_id}/approve")
async def approve_section(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    section_id: str,
    request: ApproveSectionRequest,
    manager: ConversationManager = Depends(get_conversation_manager),
):
    """Approve a protocol section"""
    return await manager.approve_section(section_id, request, str(user_id))

@local_router.get("/api/protocols/{protocol_id}/sections")
async def get_protocol_sections(
    db: DBSession,
    protocol_id: str,
    status: Optional[str] = None,
):
    """Get all sections for a protocol"""
    
    stmt = select(ProtocolSection).where(
        ProtocolSection.protocol_id == protocol_id,
        ProtocolSection.is_current == True
    )
    
    if status:
        stmt = stmt.where(ProtocolSection.status == ConversationStatus(status))
    
    result = await db.execute(stmt)
    sections = result.scalars().all()
    
    return {
        "sections": [
            {
                "id": str(section.id),
                "section_type": section.section_type.value,
                "status": section.status.value,
                "created_at": section.created_at.isoformat(),
                "approved_at": section.approved_at.isoformat() if section.approved_at else None,
                "content": section.content
            }
            for section in sections
        ]
    }

@local_router.post("/api/protocols/{protocol_id}/generate-document")
async def generate_protocol_document(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    protocol_id: str,
    template_id: str,
    db: DBSession,
):
    """Generate Word document for protocol"""
    
    # Get document service
    doc_service = await get_document_service(db)
    
    # Start document generation
    result = await doc_service.generate_protocol_document(protocol_id, template_id)
    
    return {"message": "Document generation started", "status": "processing", "result": result}

@local_router.get("/api/protocols/{protocol_id}/documents")
async def get_protocol_documents(
    protocol_id: str,
    db: DBSession
):
    """Get list of generated documents for protocol"""
    
    stmt = select(GeneratedDocument).where(
        GeneratedDocument.protocol_id == protocol_id
    ).order_by(GeneratedDocument.generated_at.desc())
    
    result = await db.execute(stmt)
    documents = result.scalars().all()
    
    return {
        "documents": [
            {
                "id": str(doc.id),
                "file_name": doc.file_name,
                "generated_at": doc.generated_at.isoformat(),
                "sections_included": doc.sections_included
            }
            for doc in documents
        ]
    }

@local_router.get("/api/documents/{document_id}/download")
async def download_document(
    document_id: str,
    db: DBSession
):
    """Download a generated document"""
    
    stmt = select(GeneratedDocument).where(GeneratedDocument.id == document_id)
    result = await db.execute(stmt)
    document = result.scalar_one_or_none()
    
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    
    return FileResponse(
        path=document.file_path,
        filename=document.file_name,
        media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    )

@local_router.get("/api/protocols/{protocol_id}/knowledge-base")
async def get_knowledge_base_summary(
    protocol_id: str,
    db: DBSession
):
    """Get knowledge base summary for protocol"""
    
    stmt = select(KnowledgeBase).options(
        selectinload(KnowledgeBase.research_items)
    ).where(KnowledgeBase.protocol_id == protocol_id)
    
    result = await db.execute(stmt)
    kb = result.scalar_one_or_none()
    
    if not kb:
        return {"status": "not_found"}
    
    return {
        "status": kb.research_status,
        "summary": kb.summary,
        "research_items_count": len(kb.research_items),
        "last_updated": kb.updated_at.isoformat(),
        "research_items": [
            {
                "id": str(item.id),
                "title": item.title,
                "source_type": item.source_type.value,
                "relevance_score": item.relevance_score,
                "summary": item.summary
            }
            for item in kb.research_items[:10]  # Return top 10 items
        ]
    }

@local_router.get("/api/templates")
async def get_document_templates(
    db: DBSession,
):
    """Get available document templates"""
    # Get document service
    doc_service = await get_document_service(db)
    return await doc_service.get_available_templates()

# ===== Local Testing Routes (No Authentication) =====
@local_router.post("/local/start-conversation")
async def local_start_conversation(
    protocol_id: str,
    section_type: str,
    title: Optional[str] = None,
    user_id: int = 8,  # Default test user
    manager: ConversationManager = Depends(get_conversation_manager),
):
    """
    🧪 LOCAL: Start conversation without authentication
    
    **Example usage:**
    ```
    POST /protocol/local/start-conversation?protocol_id=KP-1234B123&section_type=objectives_endpoints
    ```
    """
    request = StartConversationRequest(
        protocol_id=protocol_id,
        section_type=section_type,
        title=title or f"Test {section_type.replace('_', ' ').title()}",
        user_id=user_id,
        model_id=2  # Default model ID for testing, can be adjusted
    )
    
    conversation_id = await manager.start_conversation(request)
    return {
        "conversation_id": conversation_id,
        "protocol_id": protocol_id,
        "section_type": section_type,
        "user_id": user_id,
        "message": f"✅ Started conversation for {section_type}"
    }

@local_router.post("/local/send-message")
async def local_send_message(
    conversation_id: str,
    protocol_id: str,
    message: str,
    model: str = "gpt-4",
    manager: ConversationManager = Depends(get_conversation_manager),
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
    request = SendMessageRequest(
        protocol_id=protocol_id,
        conversation_id=conversation_id,
        message=message,
        model=model
    )
    
    response = await manager.send_message(request)
    return {
        "agent_response": response,
        "debug_info": {
            "conversation_id": conversation_id,
            "user_message": message,
            "model_used": model
        }
    }

@local_router.post("/local/send-message-stream")
async def local_send_message_stream(
    conversation_id: str,
    protocol_id: str,
    message: str,
    model: str = "gpt-4",
    manager: ConversationManager = Depends(get_conversation_manager),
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
    request = SendMessageRequest(
        protocol_id=protocol_id,
        conversation_id=conversation_id,
        message=message,
        model=model
    )
    
    async def generate_stream() -> AsyncGenerator[str, None]:
        try:
            async for chunk in manager.send_message_streaming(request):
                # Format as Server-Sent Events
                yield f"data: {json.dumps(chunk)}\n\n"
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
    manager: ConversationManager = Depends(get_conversation_manager)
):
    """🧪 LOCAL: Get conversation history"""
    return await manager.get_conversation_history(conversation_id)

@local_router.get("/local/conversations")
async def local_get_conversations(
    protocol_id: str = "KP-1234B123",
    section_type: str = "objectives_endpoints", 
    user_id: int = 8,
    manager: ConversationManager = Depends(get_conversation_manager)
):
    """🧪 LOCAL: Get all conversations with defaults"""
    request = GetConversationsRequest(
        protocol_id=protocol_id,
        section_type=section_type,
        user_id=user_id
    )
    
    conversations = await manager.get_conversations(request)
    return {
        "conversations": conversations,
        "debug_info": {
            "protocol_id": protocol_id,
            "section_type": section_type,
            "user_id": user_id,
            "total_count": len(conversations)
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
