import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, func, and_, or_, desc, case
from fastapi import HTTPException

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus, PaginationRequest
from common.utils.pagination import get_pagination_dict
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables
from common.sqlalchemy_models.my_trials._general.knowledge_base import (
    KnowledgeBase,
    KnowledgeBaseResearchAgent,
    KnowledgeBasePrivateDataSources
)
from common.sqlalchemy_models.ctgov import CtgovContent

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class GetKnowledgeBaseForm(BaseModel):
    """Form for fetching knowledge base entries for a protocol."""
    user_id             : Optional[int]         = Field(None, description="ID of user making the request")
    org_id              : Optional[int]         = Field(None, description="Organization ID")
    deliverable_id         : int                   = Field(..., description="Protocol ID to fetch knowledge base entries for")
    document_name       : Optional[str]         = Field(None, description="Search Document Name")
    source_type         : Optional[str]         = Field(None, description="Search Source Type")
    tags                : Optional[List[str]]   = Field(None, description="List of tags to filter by")
    notes               : Optional[str]         = Field(None, description="Search notes field")
    pagination          : PaginationRequest     = Field(default_factory=PaginationRequest, description="Pagination parameters")

    model_config = {
        "json_schema_extra": {
            "example": {
                "deliverable_id": 2,
                "user_id": 1,
                "org_id": 1,
                "document_name": "clinical",
                "source_type": "pdf",
                "tags": ["oncology"],
                "notes": "study protocol",
                "pagination": {
                    "page": 0,
                    "limit": 20,
                    "sort_by": "updated_at",
                    "sort_dir": "desc"
                }
            }
        }
    }


class KnowledgeBaseItemResponse(BaseModel):
    """Response model for knowledge base entries"""
    id              : int
    deliverable_id     : int
    type            : str
    scope           : str
    title           : Optional[str] = None
    url             : Optional[str] = None  # Can be source_url (research) or s3_url (private)
    is_active       : bool
    tags            : Optional[List[str]] = None
    notes           : Optional[str] = None
    
    # Content-specific fields
    content_id      : Optional[int] = None  # ID from the content table
    nct_id          : Optional[str] = None  # For CTGov entries
    file_name       : Optional[str] = None  # For private documents


async def handler(form: GetKnowledgeBaseForm, db: DBSession) -> Dict[str, Any]:
    """
    Fetches knowledge base entries for a given protocol ID with filtering and pagination.
    """
    try:
        # First verify protocol exists and belongs to organization
        protocol_query = select(MyTrialsDeliverables).where(
            MyTrialsDeliverables.id == form.deliverable_id,
            MyTrialsDeliverables.org_id == form.org_id
        )
        deliverable_result = await db.execute(protocol_query)
        deliverable = deliverable_result.scalar_one_or_none()
        
        if not deliverable:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Deliverable not found or access denied",
                data=None
            )

        # Build base query with LEFT OUTER JOINs to get content details
        query = (
            select(
                KnowledgeBase,
                KnowledgeBaseResearchAgent.title.label('research_title'),
                KnowledgeBaseResearchAgent.source_url.label('research_url'),
                CtgovContent.trial_title.label('ctgov_trial_title'),
                CtgovContent.nct_id,
                KnowledgeBasePrivateDataSources.title.label('private_title'),
                KnowledgeBasePrivateDataSources.s3_url,
                KnowledgeBasePrivateDataSources.file_name
            )
            .outerjoin(KnowledgeBaseResearchAgent, KnowledgeBase.kb_research_agent_id == KnowledgeBaseResearchAgent.id)
            .outerjoin(CtgovContent, KnowledgeBase.ctgov_content_id == CtgovContent.id)
            .outerjoin(KnowledgeBasePrivateDataSources, KnowledgeBase.kb_private_data_sources_id == KnowledgeBasePrivateDataSources.id)
            .where(
                and_(
                    KnowledgeBase.deliverable_id == form.deliverable_id,
                    KnowledgeBase.is_active == True
                )
            )
        )

        # Build additional filters list
        filters = []

        # Document name filter - search across all title fields
        if form.document_name:
            title_filters = or_(
                KnowledgeBaseResearchAgent.title.ilike(f"%{form.document_name}%"),
                CtgovContent.trial_title.ilike(f"%{form.document_name}%"),
                KnowledgeBasePrivateDataSources.title.ilike(f"%{form.document_name}%")
            )
            filters.append(title_filters)

        # Source type filter - use the KB type enum
        if form.source_type:
            filters.append(KnowledgeBase.type.ilike(f"%{form.source_type}%"))

        # Tags filter (any tag matches) - case insensitive
        if form.tags:
            tag_conditions = []
            for tag in form.tags:
                # Use array_to_string and ILIKE for case-insensitive matching
                tag_conditions.append(
                    func.array_to_string(KnowledgeBase.tags, ',').ilike(f'%{tag.lower()}%')
                )
            if tag_conditions:
                filters.append(or_(*tag_conditions))

        # Notes filter - case insensitive
        if form.notes:
            filters.append(KnowledgeBase.notes.ilike(f"%{form.notes}%"))

        # Apply all filters
        if filters:
            query = query.where(and_(*filters))

        # Get total count for pagination
        count_query = (
            select(func.count(KnowledgeBase.id))
            .outerjoin(
                KnowledgeBaseResearchAgent,
                KnowledgeBase.kb_research_agent_id == KnowledgeBaseResearchAgent.id
            )
            .outerjoin(
                CtgovContent,
                KnowledgeBase.ctgov_content_id == CtgovContent.id
            )
            .outerjoin(
                KnowledgeBasePrivateDataSources,
                KnowledgeBase.kb_private_data_sources_id == KnowledgeBasePrivateDataSources.id
            )
            .where(
                and_(
                    KnowledgeBase.deliverable_id == form.deliverable_id,
                    KnowledgeBase.is_active == True
                )
            )
        )
        # Apply same filters to count query
        if filters:
            count_query = count_query.where(and_(*filters))
        
        total_result = await db.execute(count_query)
        total_items = total_result.scalar() or 0

        # Apply sorting
        sort_by = form.pagination.sort_by
        sort_dir = form.pagination.sort_dir
        
        if sort_by == "document_name":
            # Sort by whichever title is populated
            sort_column = case(
                (KnowledgeBase.kb_research_agent_id != None, KnowledgeBaseResearchAgent.title),
                (KnowledgeBase.ctgov_content_id != None, CtgovContent.trial_title),
                (KnowledgeBase.kb_private_data_sources_id != None, KnowledgeBasePrivateDataSources.title),
                else_=""
            )
        elif sort_by == "source_type":
            sort_column = KnowledgeBase.type
        else:
            # Default to KB id for sorting (since created_at/updated_at are in Base class)
            sort_column = KnowledgeBase.id
        
        if sort_dir.lower() == "desc":
            sort_column = desc(sort_column)
        
        query = query.order_by(sort_column)

        # Apply pagination
        page = form.pagination.page
        limit = form.pagination.limit
        query = query.offset(page * limit).limit(limit)

        # Execute query
        result = await db.execute(query)
        rows = result.all()

        # Convert SQLAlchemy objects to validated response models
        knowledge_base_items = []
        for row in rows:
            # Extract the KnowledgeBase object and joined columns
            kb = row[0]
            research_title = row[1]
            research_url = row[2]
            ctgov_trial_title = row[3]
            nct_id = row[4]
            private_title = row[5]
            s3_url = row[6]
            file_name = row[7]
            
            # Determine which title and URL to use based on which FK is populated
            if kb.kb_research_agent_id:
                title = research_title
                url = research_url
                content_id = kb.kb_research_agent_id
                nct_id_value = None
                file_name_value = None
            elif kb.ctgov_content_id:
                title = ctgov_trial_title
                url = None  # CTGov entries don't have URLs in the schema
                content_id = kb.ctgov_content_id
                nct_id_value = nct_id
                file_name_value = None
            elif kb.kb_private_data_sources_id:
                title = private_title
                url = s3_url
                content_id = kb.kb_private_data_sources_id
                nct_id_value = None
                file_name_value = file_name
            else:
                # Fallback if no FK is set (shouldn't happen)
                title = "Unknown"
                url = None
                content_id = None
                nct_id_value = None
                file_name_value = None
            
            item = KnowledgeBaseItemResponse(
                id=kb.id,
                deliverable_id=kb.deliverable_id,
                scope=kb.scope,
                type=kb.type,
                title=title,
                url=url,
                content_id=content_id,
                nct_id=nct_id_value,
                file_name=file_name_value,
                is_active=kb.is_active,
                tags=kb.tags if kb.tags else None,
                notes=kb.notes
            )
            knowledge_base_items.append(item.model_dump())


        # Get pagination metadata
        pagination = get_pagination_dict(
            total_count=total_items,
            page=page,
            limit=limit
        )

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Knowledge base entries retrieved successfully",
            data={
                "knowledge_base_items": knowledge_base_items,
                "pagination": pagination
            }
        )

    except Exception as e:
        logger.error(f"Error fetching knowledge base entries: {e}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving knowledge base entries: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    from common.utils.utils_test import test_handler

    os.environ['STAGE'] = 'dev'

    request = GetKnowledgeBaseForm(
        deliverable_id=1,
        user_id=1,
        org_id=1,
        # document_name="clinical",
        # tags=["oncology"],
        pagination={
            "page": 0,
            "limit": 20,
            # "sort_by": "updated_at",
            # "sort_dir": "desc"
        }
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)
