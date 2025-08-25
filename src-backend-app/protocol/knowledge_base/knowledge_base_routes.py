import os
from fastapi import APIRouter, Depends
from typing import Annotated, Optional

# Set default TYPE for protocol routes
os.environ.setdefault("TYPE", "portal")

from common.db.dependencies import DBSession
from common.auth.dependencies import get_current_user_id, get_optional_user_active_org_id

# Import knowledge base handlers
from protocol.knowledge_base.handler_protocol_knowledge_base import (
    handler_create_knowledge_base, CreateKnowledgeBaseForm,
    handler_create_context, CreateContextForm,
    handler_fetch_conversation_agent_results, FetchConversationAgentResultsForm,
    handler_fetch_knowledge_base, FetchingKnowledgeBaseForm,
    handler_fetch_similar_results, FetchSimilarResultsForm
)

knowledge_base_router = APIRouter()

UserID = Annotated[int, Depends(get_current_user_id)]
ActiveOrgId = Annotated[Optional[int], Depends(get_optional_user_active_org_id)]

# ------------------------------------------------
# Knowledge Base APIs
# ------------------------------------------------


@knowledge_base_router.post("/context/{protocol_id}")
async def create_context(
    protocol_id: str,
    request_data: CreateContextForm,
    user_id: UserID,
    active_org_id: ActiveOrgId,
    db: DBSession
):
    """
    Create context for a protocol by processing selected sources and updating knowledge base
    
    - **protocol_id**: Protocol ID
    - **source_ids**: List of source IDs to create context from
    """
    request_data.protocol_id = int(protocol_id)
    request_data.user_id = user_id
    
    return await handler_create_context(request_data, db)


@knowledge_base_router.get("/agent-results/{protocol_id}")
async def fetch_conversation_agent_results(
    protocol_id: str,
    user_id: UserID,
    active_org_id: ActiveOrgId,
    conversation_id: int,
    db: DBSession
):
    """
    Fetch agent results for a given protocol and conversation
    
    - **protocol_id**: Protocol ID
    - **conversation_id**: Conversation ID
    """
    form = FetchConversationAgentResultsForm(
        protocol_id=int(protocol_id),
        user_id=user_id,
        conversation_id=conversation_id
    )
    
    return await handler_fetch_conversation_agent_results(form, db)


@knowledge_base_router.get("/{protocol_id}")
async def fetch_knowledge_base(
    protocol_id: str,
    user_id: UserID,
    active_org_id: ActiveOrgId,
    db: DBSession
):
    """
    Fetch knowledge base entries for a given protocol
    
    - **protocol_id**: Protocol ID
    """
    form = FetchingKnowledgeBaseForm(
        protocol_id=int(protocol_id),
        user_id=user_id
    )
    
    return await handler_fetch_knowledge_base(form, db)


