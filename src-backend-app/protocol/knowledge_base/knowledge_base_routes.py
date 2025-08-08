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
    handler_fetch_agent_results, FetchAgentResultsForm,
    handler_fetch_similar_results, FetchSimilarResultsForm
)

knowledge_base_router = APIRouter()

UserID = Annotated[int, Depends(get_current_user_id)]
ActiveOrgId = Annotated[Optional[int], Depends(get_optional_user_active_org_id)]

# ------------------------------------------------
# Knowledge Base APIs
# ------------------------------------------------

@knowledge_base_router.post("/create/{protocol_id}")
async def create_knowledge_base(
    protocol_id: str,
    request_data: CreateKnowledgeBaseForm,
    user_id: UserID,
    active_org_id: ActiveOrgId,
    db: DBSession
):
    """
    Create a knowledge base for a protocol by running a knowledge agent with the provided query
    
    - **protocol_id**: Protocol ID
    - **query**: Search query for the knowledge base
    """
    request_data.protocol_id = int(protocol_id)
    request_data.user_id = user_id
    
    return await handler_create_knowledge_base(request_data, db)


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
async def fetch_agent_results(
    protocol_id: str,
    user_id: UserID,
    active_org_id: ActiveOrgId,
    db: DBSession
):
    """
    Fetch agent results for a given protocol
    
    - **protocol_id**: Protocol ID
    """
    form = FetchAgentResultsForm(
        protocol_id=int(protocol_id),
        user_id=user_id
    )
    
    return await handler_fetch_agent_results(form, db)


@knowledge_base_router.post("/similar-results/{protocol_id}")
async def fetch_similar_results(
    protocol_id: str,
    request_data: FetchSimilarResultsForm,
    user_id: UserID,
    active_org_id: ActiveOrgId,
    db: DBSession
):
    """
    Fetch similar results from the knowledge base using a query
    
    - **protocol_id**: Protocol ID
    - **query**: Query to fetch similar results from the knowledge base
    - **k**: Number of similar results to fetch (default: 5)
    """
    request_data.protocol_id = int(protocol_id)
    request_data.user_id = user_id
    
    return await handler_fetch_similar_results(request_data, db)