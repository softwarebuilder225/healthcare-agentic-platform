from fastapi import APIRouter, Path, Query, Depends
from pydantic import BaseModel
from typing import Dict, Any, List, Optional, Annotated
import json


from common.db.dependencies     import DBSession
from common.auth.dependencies   import get_current_user_id, get_optional_user_active_org_id
from common.models.api_models   import StandardResponse, ResponseStatus
from common.cache.redis_dependencies import RedisSession

# Import handlers
from protocol.my_protocols.handler_my_protocols_add import handler as add_protocol_handler, CreateProtocolForm
from protocol.my_protocols.handler_my_protocols_get import handler as get_protocols_handler, ProtocolListForm
from protocol.my_protocols.handler_my_protocols_delete import handler as delete_protocol_handler, DeleteProtocolForm
from protocol.my_protocols.handler_my_protocols_update import handler as update_protocol_handler, UpdateProtocolForm
from protocol.my_protocols.handler_my_protocols_detail import handler as get_protocol_detail_handler, ProtocolDetailForm
from protocol.my_protocols.handler_my_protocols_edit import handler as edit_protocol_handler, EditProtocolForm

from protocol.chat.handler_protocol_chat import ConversationManager, get_conversation_manager, StartConversationRequest, SendMessageRequest, ApproveSectionRequest, BackgroundTasks, get_document_service

from protocol.utils.utils_generate import DocumentGenerationService

# Create router with prefix and tag
protocol_router = APIRouter()

UserID          = Annotated[int, Depends(get_current_user_id)]
ActiveOrgId     = Annotated[Optional[int], Depends(get_optional_user_active_org_id)]

# -----------------------------------------
# Protocol Management
# -----------------------------------------
@protocol_router.post("/add")
async def add_protocol(
    protocol_data: CreateProtocolForm,
    active_org_id: ActiveOrgId,
    db: DBSession
):
    """Create a new protocol"""
    protocol_data.org_id = active_org_id
    return await add_protocol_handler(protocol_data, db)


@protocol_router.get("/list")
async def get_protocols(
    org_id  : ActiveOrgId,
    user_id : UserID,
    db      : DBSession,
    status  : Optional[List[str]] = Query(None, description="Filter by protocol statuses", alias="status[]"),
    tags    : Optional[List[str]] = Query(None, description="Filter by tags", alias="tags[]"),
    notes   : Optional[str] = Query(None, description="Search in notes"),
    page    : int = Query(0, description="Page number (0-based)"),
    limit   : int = Query(20, description="Max number of results"),
    sort_by : str = Query("updated_at", description="Sort field"),
    sort_dir: str = Query("desc", description="Sort direction (asc/desc)")
):
    """
    Get protocols for an organization with optional filtering
    
    - **org_id**: Organization ID to get protocols for
    - **status**: Filter by protocol statuses (e.g., ["draft", "in_progress"])
    - **tags**: Filter by tags (e.g., ["oncology", "phase-3"])
    - **notes**: Search text in notes field
    - **page**: Page number (0-based)
    - **limit**: Max number of results to return
    - **sort_by**: Field to sort by (updated_at, created_at, status)
    - **sort_dir**: Sort direction (asc/desc)
    """
    
    # Create the form object with the request parameters
    form = ProtocolListForm(
        user_id=user_id,
        org_id=org_id,
        status=status,
        tags=tags,
        notes=notes,
        pagination={
            "page": page,
            "limit": limit,
            "sort_by": sort_by,
            "sort_dir": sort_dir
        }
    )
    
    return await get_protocols_handler(form, db)


@protocol_router.get("/detail/{protocol_uq_id}")
async def get_protocol_detail(
    protocol_uq_id: str,
    org_id: ActiveOrgId,
    user_id: UserID,
    db: DBSession
):
    """
    Get detailed information for a specific protocol
    
    - **org_id**: Organization ID
    - **protocol_uq_id**: Unique protocol ID to retrieve details for
    """
    
    # Create the form object with the request parameters
    form = ProtocolDetailForm(
        user_id=user_id,
        org_id=org_id,
        protocol_uq_id=protocol_uq_id
    )
    
    return await get_protocol_detail_handler(form, db)


@protocol_router.put("/update/{protocol_uq_id}")
async def update_protocol(
    update_data: UpdateProtocolForm,
    protocol_uq_id: str,
    active_org_id: ActiveOrgId,
    db: DBSession
):
    """
    Update a protocol's tags, status, and/or notes
    
    - **org_id**: Organization ID
    - **protocol_uq_id**: Unique protocol ID to update
    - **tags**: Optional list of tags to update
    - **status**: Optional status to update (draft, in_progress, in_review, approved, finalized, archived)
    - **notes**: Optional notes to update
    """
    update_data.protocol_uq_id = protocol_uq_id
    update_data.org_id = active_org_id
    
    return await update_protocol_handler(update_data, db)


@protocol_router.put("/edit/{protocol_uq_id}")
async def edit_protocol(
    protocol_uq_id: str,
    edit_data: EditProtocolForm,
    active_org_id: ActiveOrgId,
    db: DBSession
):
    """
    Edit a protocol with full trial information
    
    - **org_id**: Organization ID
    - **protocol_uq_id**: Unique protocol ID to edit
    - **trial_id**: Optional trial ID to update
    - **protocol_version_name**: Optional version name to update
    - **status**: Optional status to update
    - **tags**: Optional tags to update
    - **notes**: Optional notes to update
    - **trial_title**: Optional trial title to update
    - **conditions**: Optional conditions to update
    - **background_scientific**: Optional background to update
    - **trial_rationale**: Optional rationale to update
    - **trial_constraints**: Optional constraints to update
    - **target_demographic**: Optional demographic to update
    - **primary_indication**: Optional indication to update
    - **study_phase**: Optional study phase to update
    - **study_type**: Optional study type to update
    - **intervention_model**: Optional intervention model to update
    - **primary_purpose**: Optional primary purpose to update
    - **study_design**: Optional study design to update
    """

    edit_data.protocol_uq_id = protocol_uq_id
    edit_data.org_id = active_org_id
    
    return await edit_protocol_handler(edit_data, db)


@protocol_router.delete("/delete/{protocol_uq_id}")
async def delete_protocol(
    protocol_uq_id: str,
    org_id: ActiveOrgId,
    user_id: UserID,
    db: DBSession
):
    """
    Delete a protocol by its unique ID
    
    - **org_id**: Organization ID
    - **protocol_uq_id**: Unique protocol ID to delete
    """
    
    # Create the form object with the request parameters
    form = DeleteProtocolForm(
        user_id=user_id,
        org_id=org_id,
        protocol_uq_id=protocol_uq_id
    )
    
    return await delete_protocol_handler(form, db)



@protocol_router.get("/api/protocols/{protocol_id}")
async def get_protocol_overview(
    protocol_id: str,
    manager: ConversationManager = Depends(get_conversation_manager)
):
    """Get protocol overview with sections status"""
    return await manager.get_protocol_overview(protocol_id)

@protocol_router.post("/api/protocols/{protocol_id}/conversations")
async def start_conversation(
    user_id: UserID,
    active_org_id: ActiveOrgId,
    protocol_id: str,
    request: StartConversationRequest,
    manager: ConversationManager = Depends(get_conversation_manager),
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
