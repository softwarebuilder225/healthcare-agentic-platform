import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, func, and_, or_, desc
from fastapi import HTTPException

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus, PaginationRequest
from common.utils.pagination import get_pagination_dict
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.knowledge_base import KnowledgeBase

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class GetKnowledgeBaseForm(BaseModel):
    """Form for fetching knowledge base entries for a protocol."""
    user_id             : Optional[int]         = Field(None, description="ID of user making the request")
    org_id              : Optional[int]         = Field(None, description="Organization ID")
    protocol_id         : int                   = Field(..., description="Protocol ID to fetch knowledge base entries for")
    document_name       : Optional[str]         = Field(None, description="Search Document Name")
    source_type         : Optional[str]         = Field(None, description="Search Source Type")
    tags                : Optional[List[str]]   = Field(None, description="List of tags to filter by")
    notes               : Optional[str]         = Field(None, description="Search notes field")
    pagination          : PaginationRequest     = Field(default_factory=PaginationRequest, description="Pagination parameters")

    model_config = {
        "json_schema_extra": {
            "example": {
                "protocol_id": 2,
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
    protocol_id     : int
    type            : str
    source_id       : str
    source_type     : str
    title           : Optional[str] = None
    s3_url          : Optional[str] = None
    source_url      : Optional[str] = None
    is_active       : bool
    tags            : Optional[List[str]] = None
    notes           : Optional[str] = None
    created_at      : str
    updated_at      : str


async def handler(form: GetKnowledgeBaseForm, db: DBSession) -> Dict[str, Any]:
    """
    Fetches knowledge base entries for a given protocol ID with filtering and pagination.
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

        # Build base query with required filters
        query = select(KnowledgeBase).where(
            and_(
                KnowledgeBase.protocol_id == form.protocol_id,
                KnowledgeBase.is_active == True
            )
        )

        # Build additional filters list
        filters = []

        # Document name filter - case insensitive
        if form.document_name:
            filters.append(KnowledgeBase.title.ilike(f"%{form.document_name}%"))

        # Source type filter - case insensitive
        if form.source_type:
            filters.append(KnowledgeBase.source_type.ilike(f"%{form.source_type}%"))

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
        count_query = select(func.count(KnowledgeBase.id)).where(
            and_(
                KnowledgeBase.protocol_id == form.protocol_id,
                KnowledgeBase.is_active == True
            )
        )
        if filters:
            count_query = count_query.where(and_(*filters))
        
        total_result = await db.execute(count_query)
        total_items = total_result.scalar() or 0

        # Apply sorting
        sort_by = form.pagination.sort_by
        sort_dir = form.pagination.sort_dir
        
        if sort_by == "updated_at":
            sort_column = KnowledgeBase.updated_at
        elif sort_by == "created_at":
            sort_column = KnowledgeBase.created_at
        elif sort_by == "document_name":
            sort_column = KnowledgeBase.title
        elif sort_by == "source_type":
            sort_column = KnowledgeBase.source_type
        else:
            sort_column = KnowledgeBase.updated_at
        
        if sort_dir.lower() == "desc":
            sort_column = desc(sort_column)
        
        query = query.order_by(sort_column)

        # Apply pagination
        page = form.pagination.page
        limit = form.pagination.limit
        query = query.offset(page * limit).limit(limit)

        # Execute query
        result = await db.execute(query)
        records = result.scalars().all()

        # Convert SQLAlchemy objects to validated response models
        knowledge_base_items = []
        for kb in records:
            item = KnowledgeBaseItemResponse(
                id=kb.id,
                protocol_id=kb.protocol_id,
                type=kb.type,
                source_id=kb.source_id,
                source_type=kb.source_type,
                title=kb.title,
                s3_url=kb.s3_url,
                source_url=kb.source_url,
                is_active=kb.is_active,
                tags=kb.tags if kb.tags else None,
                notes=kb.notes,
                created_at=kb.created_at.isoformat(),
                updated_at=kb.updated_at.isoformat(),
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
        protocol_id=1,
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
