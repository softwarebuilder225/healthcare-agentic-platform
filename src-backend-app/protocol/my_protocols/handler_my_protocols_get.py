import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, func, and_, or_, desc, any_
from sqlalchemy.orm import joinedload, selectinload

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus, PaginationRequest
from common.utils.pagination import get_pagination_dict
from common.sqlalchemy_models.protocol.my_protocol import (
    MyProtocol, ProtocolTrialInfo, ProtocolStatus, ProtocolTeamMember
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class ProtocolListForm(BaseModel):
    """Request model for retrieving a list of protocols"""
    org_id      : int                   = Field(None, description="Organization ID")
    trial_id    : Optional[str]         = Field(None, description="Search with trial ID")
    status      : Optional[List[str]]   = Field(None, description="List of protocol statuses to filter by")
    tags        : Optional[List[str]]   = Field(None, description="List of tags to filter by")
    notes       : Optional[str]         = Field(None, description="Search notes field")
    pagination  : PaginationRequest     = Field(default_factory=PaginationRequest, description="Pagination parameters")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 456,
                "status": ["draft", "in_progress"],
                "tags": ["oncology"],
                "notes": "breast cancer",
                "pagination": {
                    "page": 0,
                    "limit": 20,
                    "sort_by": "updated_at",
                    "sort_dir": "desc"
                }
            }
        }
    }


class ProtocolListItemResponse(BaseModel):
    """Response model for a protocol list item"""
    id: int
    protocol_uq_id: str
    org_id: int
    trial_id: str
    protocol_version_name: str
    status: str
    tags: List[str]
    notes: Optional[str] = None
    trial_info: Optional[dict] = None
    created_at: str
    updated_at: str
    


async def handler(form: ProtocolListForm, db: DBSession):
    try:
        # Build base query with required org_id filter
        query = select(MyProtocol, ProtocolTrialInfo).outerjoin(
            ProtocolTrialInfo, MyProtocol.id == ProtocolTrialInfo.protocol_id
        ).where(MyProtocol.org_id == form.org_id)
        
        # Apply additional filters
        filters = []
        
        # Status filter - simple string comparison
        if form.status:
            filters.append(MyProtocol.status.in_(form.status))
        
        # Tags filter (any tag matches) - case insensitive
        if form.tags:
            tag_conditions = []
            for tag in form.tags:
                # Use array_to_string and ILIKE for case-insensitive matching
                # This avoids set-returning functions in WHERE clause
                tag_conditions.append(
                    func.array_to_string(MyProtocol.tags, ',').ilike(f'%{tag.lower()}%')
                )
            if tag_conditions:
                filters.append(or_(*tag_conditions))

        # Search query filter (search in notes)
        if form.trial_id:
            filters.append(
                MyProtocol.trial_id.ilike(f"%{form.trial_id}%")
            )
        
        # Search query filter (search in notes)
        if form.notes:
            filters.append(
                MyProtocol.notes.ilike(f"%{form.notes}%")
            )
        
        # Apply all filters
        if filters:
            query = query.where(and_(*filters))
        
        # Get total count for pagination
        count_query = select(func.count(MyProtocol.id)).where(MyProtocol.org_id == form.org_id)
        if filters:
            count_query = count_query.where(and_(*filters))
        
        total_result = await db.execute(count_query)
        total_protocols = total_result.scalar() or 0
        
        # Apply sorting
        sort_by = form.pagination.sort_by
        sort_dir = form.pagination.sort_dir
        
        if sort_by == "updated_at":
            sort_column = MyProtocol.updated_at
        elif sort_by == "created_at":
            sort_column = MyProtocol.created_at
        elif sort_by == "status":
            sort_column = MyProtocol.status
        else:
            sort_column = MyProtocol.updated_at
        
        if sort_dir.lower() == "desc":
            sort_column = desc(sort_column)
        
        query = query.order_by(sort_column)
        
        # Apply pagination
        page = form.pagination.page
        limit = form.pagination.limit
        query = query.offset(page * limit).limit(limit)
        
        # Execute query
        result = await db.execute(query)
        protocols = result.all()
        
        # Build response
        protocol_responses = []
        for protocol, trial_info in protocols:                   
            protocol_item = ProtocolListItemResponse(
                id=protocol.id,
                protocol_uq_id=protocol.protocol_uq_id,
                org_id=protocol.org_id,
                trial_id=protocol.trial_id,
                protocol_version_name=protocol.protocol_version_name,
                status=protocol.status.value,
                tags=protocol.tags or [],
                notes=protocol.notes,
                trial_info={
                    "trial_title": trial_info.trial_title,
                    "conditions": trial_info.conditions,
                    "background_scientific": trial_info.background_scientific,
                    "trial_rationale": trial_info.trial_rationale,
                    "trial_constraints": trial_info.trial_constraints,
                    "target_demographic": trial_info.target_demographic,
                    "primary_indication": trial_info.primary_indication,
                    "study_phase": trial_info.study_phase,
                    "study_type": trial_info.study_type,
                    "intervention_model": trial_info.intervention_model,
                    "primary_purpose": trial_info.primary_purpose,
                    "study_design": trial_info.study_design,
                } if trial_info else {},
                created_at=protocol.created_at.isoformat(),
                updated_at=protocol.updated_at.isoformat(),
            )
            
            protocol_responses.append(protocol_item.model_dump())
        
        # Get pagination metadata
        pagination = get_pagination_dict(
            total_count=total_protocols,
            page=page,
            limit=limit
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Protocols retrieved successfully",
            data={
                "protocols": protocol_responses,
                "pagination": pagination
            }
        )
        
    except Exception as e:
        logger.error(f"Error retrieving protocol list: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving protocol list: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    request = ProtocolListForm(
        org_id=1,
        status=["draft", "in_progress"],
        pagination={
            "page": 0,
            "limit": 20,
            "sort_by": "updated_at",
            "sort_dir": "desc"
        }
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)