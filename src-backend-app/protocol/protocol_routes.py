from fastapi import APIRouter, Path, Query, Depends
from pydantic import BaseModel
from typing import Dict, Any, List, Optional, Annotated
import json


from common.db.dependencies     import DBSession
from common.auth.dependencies   import get_current_user_id, get_optional_user_active_org_id
from common.models.api_models   import StandardResponse, ResponseStatus
from common.cache.redis_dependencies import RedisSession



# Create router with prefix and tag
protocol_router = APIRouter()

UserID          = Annotated[int, Depends(get_current_user_id)]
ActiveOrgId     = Annotated[Optional[int], Depends(get_optional_user_active_org_id)]



# API Endpoints
@protocol_router.post("/api/protocols")
async def create_protocol(
    user_id : UserID,
    active_org_id: ActiveOrgId,
    request: CreateProtocolRequest,
    manager: ConversationManager = Depends(get_conversation_manager),
):
    """Create a new clinical trial protocol"""
    protocol_id = await manager.create_protocol(request, user_id)
    return {"protocol_id": protocol_id}

@protocol_router.get("/api/protocols/{protocol_id}")
async def get_protocol_overview(
    protocol_id: str,
    manager: ConversationManager = Depends(get_conversation_manager)
):
    """Get protocol overview with sections status"""
    return await manager.get_protocol_overview(protocol_id)

@protocol_router.post("/api/protocols/{protocol_id}/conversations")
async def start_conversation(
    protocol_id: str,
    request: StartConversationRequest,
    manager: ConversationManager = Depends(get_conversation_manager),
    user_id: str = Depends(get_current_user)
):
    """Start a new conversation for a protocol section"""
    request.protocol_id = protocol_id
    conversation_id = await manager.start_conversation(request, user_id)
    return {"conversation_id": conversation_id}

@protocol_router.post("/api/conversations/{conversation_id}/messages")
async def send_message(
    user_id : UserID,
    active_org_id: ActiveOrgId,
    conversation_id: str,
    request: SendMessageRequest,
    manager: ConversationManager = Depends(get_conversation_manager),
):
    """Send a message in a conversation"""
    response = await manager.send_message(conversation_id, request, user_id)
    return response

@protocol_router.get("/api/conversations/{conversation_id}/history")
async def get_conversation_history(
    conversation_id: str,
    manager: ConversationManager = Depends(get_conversation_manager)
):
    """Get conversation history and current state"""
    return await manager.get_conversation_history(conversation_id)

@protocol_router.post("/api/sections/{section_id}/approve")
async def approve_section(
    user_id : UserID,
    active_org_id: ActiveOrgId,
    section_id: str,
    request: ApproveSectionRequest,
    manager: ConversationManager = Depends(get_conversation_manager),
):
    """Approve a protocol section"""
    return await manager.approve_section(section_id, request, user_id)

@protocol_router.get("/api/protocols/{protocol_id}/sections")
async def get_protocol_sections(
    protocol_id: str,
    status: Optional[str] = None,
    db: DBSession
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

@protocol_router.post("/api/protocols/{protocol_id}/generate-document")
async def generate_protocol_document(
    user_id : UserID,
    active_org_id: ActiveOrgId,
    protocol_id: str,
    template_id: str,
    background_tasks: BackgroundTasks,
    doc_service: DocumentGenerationService = Depends(get_document_service),
):
    """Generate Word document for protocol"""
    
    # Start document generation in background
    background_tasks.add_task(
        doc_service.generate_protocol_document,
        protocol_id,
        template_id
    )
    
    return {"message": "Document generation started", "status": "processing"}

@protocol_router.get("/api/protocols/{protocol_id}/documents")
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

@protocol_router.get("/api/documents/{document_id}/download")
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

@protocol_router.get("/api/protocols/{protocol_id}/knowledge-base")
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

@protocol_router.get("/api/templates")
async def get_document_templates(
    doc_service: DocumentGenerationService = Depends(get_document_service)
):
    """Get available document templates"""
    return await doc_service.get_available_templates()
