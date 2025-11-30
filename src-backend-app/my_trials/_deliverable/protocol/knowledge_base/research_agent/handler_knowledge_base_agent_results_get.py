import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, and_
from fastapi import HTTPException

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables
from common.sqlalchemy_models.my_trials._general.knowledge_base import (
    KnowledgeBaseResearchAgentResults,
    KnowledgeBase,
    KnowledgeBaseResearchAgent
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class GetResearchAgentResultsForm(BaseModel):
    """Form for fetching research agent results for a conversation."""
    deliverable_id      : int = Field(..., description="Deliverable ID to fetch agent results for")
    conversation_id     : int = Field(..., description="Conversation ID to fetch results for")
    
    org_id              : Optional[int] = Field(None, description="Organization ID")
    user_id             : Optional[int] = Field(None, description="ID of user making the request")

    model_config = {
        "json_schema_extra": {
            "example": {
                "deliverable_id": 2,
                "conversation_id": 6,
                "user_id": 1,
                "org_id": 1
            }
        }
    }


class ConversationAgentResultResponse(BaseModel):
    """Response model for conversation agent results"""
    id              : int
    deliverable_id  : int
    title           : str
    date            : Optional[str] = None
    url             : str
    snippet         : Optional[str] = None
    in_kb           : bool
    is_active       : bool


async def handler(form: GetResearchAgentResultsForm, db: DBSession) -> Dict[str, Any]:
    """
    Fetches agent results for a given protocol ID and conversation ID.
    """
    try:
        # First verify deliverable exists and belongs to organization
        deliverable_query = select(MyTrialsDeliverables).where(
            MyTrialsDeliverables.id == form.deliverable_id,
            MyTrialsDeliverables.org_id == form.org_id
        )
        deliverable_result = await db.execute(deliverable_query)
        deliverable = deliverable_result.scalar_one_or_none()
        
        if not deliverable:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Deliverable not found or access denied",
                data=None
            )

        # Fetch agent results linked to the deliverable and conversation
        # Join with KnowledgeBaseResearchAgent to check if content exists
        # Then join with KnowledgeBase to check if it's linked to this deliverable
        logger.info(f"Fetching agent results for deliverable {form.deliverable_id} and conversation {form.conversation_id}")
        stmt = (
            select(
                KnowledgeBaseResearchAgentResults,
                KnowledgeBase.is_active.label('kb_is_active')
            )
            .outerjoin(
                KnowledgeBaseResearchAgent,
                KnowledgeBaseResearchAgent.source_url == KnowledgeBaseResearchAgentResults.url
            )
            .outerjoin(
                KnowledgeBase,
                and_(
                    KnowledgeBase.kb_research_agent_id == KnowledgeBaseResearchAgent.id,
                    KnowledgeBase.deliverable_id == form.deliverable_id
                )
            )
            .where(
                KnowledgeBaseResearchAgentResults.deliverable_id == form.deliverable_id,
                KnowledgeBaseResearchAgentResults.conversation_id == form.conversation_id
            )
            .order_by(KnowledgeBaseResearchAgentResults.updated_at.desc())
        )

        result = await db.execute(stmt)
        records = result.fetchall()

        # Convert SQLAlchemy objects to validated response models
        agent_result_items = []
        for agent_result, kb_is_active in records:
            item = ConversationAgentResultResponse(
                id=agent_result.id,
                deliverable_id=form.deliverable_id,
                title=agent_result.title or "",
                date=agent_result.date,  # date is already a string in the database
                url=agent_result.url,
                snippet=agent_result.snippet,
                in_kb=agent_result.in_kb,
                is_active=kb_is_active if kb_is_active is not None else False,
            )
            agent_result_items.append(item.model_dump())

        return StandardResponse(
            status=ResponseStatus.SUCCESS, 
            data=agent_result_items, 
            message="Agent results fetched successfully"
        )

    except Exception as e:
        logger.error(f"Error fetching agent results: {e}")
        raise HTTPException(status_code=500, detail="Internal Server Error")


if __name__ == "__main__":

    from common.utils.utils_test import test_handler

    request = GetResearchAgentResultsForm(
        deliverable_id=3,
        conversation_id=74,
        user_id=1,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)