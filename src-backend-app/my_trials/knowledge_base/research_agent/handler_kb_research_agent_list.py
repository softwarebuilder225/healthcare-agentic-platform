import logging
from typing import Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select
from fastapi import HTTPException

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.permissions.conversation_access import check_conversation_access
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class GetResearchAgentResultsForm(BaseModel):
    """Form for fetching research agent results for a conversation."""
    conversation_id     : int = Field(..., description="Conversation ID to fetch results for")
    deliverable_id      : int = Field(..., description="Deliverable ID — must match the conversation; mismatches silently return no results")
    section_id          : int = Field(..., description="Section ID — must match the conversation; mismatches silently return no results")

    org_id              : Optional[int] = Field(None, description="Organization ID")
    user_id             : Optional[int] = Field(None, description="ID of user making the request")

    model_config = {
        "json_schema_extra": {
            "example": {
                "conversation_id": 6,
                "deliverable_id": 2,
                "section_id": 1,
                "user_id": 1,
                "org_id": 1
            }
        }
    }


class ConversationAgentResultResponse(BaseModel):
    """Response model for conversation agent results"""
    id              : int
    deliverable_id  : int
    section_id      : int
    title           : str
    date            : Optional[str] = None
    url             : str
    snippet         : Optional[str] = None
    in_kb           : bool


async def handler(form: GetResearchAgentResultsForm, db: DBSession) -> Dict[str, Any]:
    """
    Fetches research agent results for a given conversation.

    All three IDs are applied as filters on the Conversation row. If any ID
    doesn't match, the lookup returns nothing and an empty list is returned
    — no error is surfaced, preventing URL-tampering data leakage.

    Additionally checks conversation ownership and section-level VIEW permission
    (same pattern as handler_chat) so users cannot read another user's search
    queries even if they obtain valid IDs.
    """
    from common.sqlalchemy_models.my_trials._agent.chat import Conversation
    from common.sqlalchemy_models.my_trials._agent.kb_research_agent import (
        KnowledgeBaseResearchAgentResults,
    )

    try:
        conv = (await db.execute(
            select(Conversation).where(
                Conversation.id == form.conversation_id,
                Conversation.deliverable_id == form.deliverable_id,
                Conversation.section_id == form.section_id,
            )
        )).scalar_one_or_none()

        if not conv:
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                data=[],
                message="Agent results fetched successfully"
            )

        # Verify ownership + section-level VIEW permission (Redis-cached)
        await check_conversation_access(
            db=db,
            user_id=form.user_id,
            org_id=form.org_id,
            conversation_id=form.conversation_id,
            required_level=AccessLevel.VIEW,
        )

        logger.info(
            f"Fetching agent results for conversation {form.conversation_id} "
            f"(deliverable={form.deliverable_id}, section={form.section_id})"
        )

        stmt = (
            select(KnowledgeBaseResearchAgentResults)
            .where(KnowledgeBaseResearchAgentResults.conversation_id == form.conversation_id)
            .order_by(KnowledgeBaseResearchAgentResults.updated_at.desc())
        )

        records = (await db.execute(stmt)).scalars().all()

        agent_result_items = [
            ConversationAgentResultResponse(
                id=r.id,
                deliverable_id=form.deliverable_id,
                section_id=form.section_id,
                title=r.title or "",
                date=r.date,
                url=r.url,
                snippet=r.snippet,
                in_kb=r.in_kb,
            ).model_dump()
            for r in records
        ]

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
        conversation_id=74,
        deliverable_id=3,
        section_id=1,
        user_id=1,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
