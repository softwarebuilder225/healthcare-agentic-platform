import logging
import traceback
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, func, literal, desc
from fastapi import HTTPException

from protocol.utils.utils_knowledge_base import KnowledgeBaseService
from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.knowledge_base import (
    KnowledgeBaseEmbeddings,
    KnowledgeBaseContent,
    KnowledgeBase
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class GetRelevantResultsForm(BaseModel):
    """Form for fetching similar results from knowledge base using semantic search."""
    protocol_id         : int = Field(..., description="Protocol ID to search within")
    query               : str = Field(..., description="Search query text for semantic similarity")
    k                   : int = Field(default=5, ge=1, le=50, description="Number of results to return (1-50)")
    min_similarity      : int = Field(default=50, ge=0, le=100, description="Minimum similarity percentage (0-100)")
    
    org_id              : Optional[int] = Field(None, description="Organization ID")
    user_id             : Optional[int] = Field(None, description="ID of user making the request")

    model_config = {
        "json_schema_extra": {
            "example": {
                "protocol_id": 2,
                "query": "SGLT2 inhibitors in cardiovascular diseases",
                "k": 5,
                "min_similarity": 60,
                "user_id": 1,
                "org_id": 1
            }
        }
    }


class RelevantResultResponse(BaseModel):
    """Response model for relevant search results"""
    id                  : int
    scope               : str
    type                : str
    source_id           : str
    source_type         : str
    title               : Optional[str] = None
    s3_url              : Optional[str] = None
    source_url          : Optional[str] = None
    research_context    : Optional[Dict[str, Any]] = None
    tags                : Optional[List[str]] = None
    notes               : Optional[str] = None
    summary             : str
    similarity_score    : float
    similarity_percent  : int


class GetRelevantResultsResponse(BaseModel):
    """Response model for relevant results fetch operation"""
    protocol_id         : int
    query               : str
    results_count       : int
    min_similarity      : int
    results             : List[RelevantResultResponse]


async def handler(form: GetRelevantResultsForm, db: DBSession) -> Dict[str, Any]:
    """
    Fetches similar results from the knowledge base using semantic search.
    """
    try:
        # First verify protocol exists and belongs to organization
        protocol_query = select(MyProtocol).where(
            MyProtocol.id == form.protocol_id,
            MyProtocol.org_id == form.org_id
        )
        protocol_result = await db.execute(protocol_query)
        protocol = protocol_result.scalar_one_or_none()
        
        if not protocol:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Protocol not found or access denied",
                data=None
            )

        logger.info(f"Fetching similar results for protocol {form.protocol_id} with query: '{form.query}'")
        
        # Initialize knowledge base service
        knowledge_base_service = KnowledgeBaseService(db, form.protocol_id)

        # Fetch relevant results
        relevant_results_raw = await knowledge_base_service.fetch_relevant_results(
            query=form.query, 
            k=form.k, 
            min_similarity=form.min_similarity
        )

        if not relevant_results_raw:
            return StandardResponse(
                status=ResponseStatus.ERROR, 
                message=f"No similar results found for query with minimum {form.min_similarity}% similarity", 
                data=None
            )

        # Convert to response models
        relevant_results = []
        for result in relevant_results_raw:
            result_item = RelevantResultResponse(
                id=result["id"],
                scope=result["scope"],
                type=result["type"],
                source_id=result["source_id"],
                source_type=result["source_type"],
                title=result["title"],
                s3_url=result["s3_url"],
                source_url=result["source_url"],
                research_context=result["research_context"],
                tags=result["tags"],
                notes=result["notes"],
                summary=result["summary"],
                similarity_score=result["similarity_score"],
                similarity_percent=result["similarity_percent"]
            )
            relevant_results.append(result_item.model_dump())

        # Create response data
        response_data = GetRelevantResultsResponse(
            protocol_id=form.protocol_id,
            query=form.query,
            results_count=len(relevant_results),
            min_similarity=form.min_similarity,
            results=relevant_results
        )

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            data=response_data.model_dump(),
            message=f"Found {len(relevant_results)} relevant results"
        )

    except Exception as e:
        logger.error(f"Error fetching relevant results: {e}")
        raise HTTPException(status_code=500, detail="Internal Server Error while fetching relevant results")


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    os.environ['STAGE'] = 'dev'

    from common.utils.utils_test import test_handler
    from common.llm.config import initialize_llm_config
    
    initialize_llm_config()

    request = GetRelevantResultsForm(
        protocol_id=1,
        query="Which SGLT2 inhibitor is more cost-effective for preventing cardiovascular death in HF across all ejection fractions: dapagliflozin or empagliflozin?",
        k=3,
        min_similarity=50,
        user_id=1,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)