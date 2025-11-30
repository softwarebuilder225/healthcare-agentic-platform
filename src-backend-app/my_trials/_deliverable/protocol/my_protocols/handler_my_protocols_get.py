import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, func, and_, or_, desc, any_
from sqlalchemy.orm import joinedload, selectinload

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus, PaginationRequest
from common.utils.pagination import get_pagination_dict
from common.sqlalchemy_models.my_trials._general.my_trials import (
    MyTrials, MyTrialsInfo, MyTrialsDeliverables
)
from common.sqlalchemy_models.my_trials._general.enum import MyTrialsStatus, DeliverableType

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class ProtocolListForm(BaseModel):
    """Request model for retrieving a list of trials with protocol deliverables"""
    org_id      : int                   = Field(None, description="Organization ID")
    trial_id    : Optional[str]         = Field(None, description="Search with trial ID")
    status      : Optional[List[str]]   = Field(None, description="List of trial statuses to filter by")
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
    """Response model for a trial with protocol deliverable"""
    trial_id: int
    deliverable_id: int
    deliverable_uq_id: str
    protocol_uq_id: str
    org_id: int
    trial_nct_id: str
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
        # Select specific columns from each table for clarity
        query = select(
            # From MyTrials
            MyTrials.id.label('trial_id'),
            MyTrials.my_trials_uq_id,
            MyTrials.org_id,
            MyTrials.trial_id.label('trial_nct_id'),
            MyTrials.my_trials_version_name,
            # From MyTrialsInfo
            MyTrialsInfo.trial_title,
            MyTrialsInfo.conditions,
            # From MyTrialsDeliverables (protocol)
            MyTrialsDeliverables.id.label('deliverable_id'),
            MyTrialsDeliverables.status.label('deliverable_status'),
            MyTrialsDeliverables.name.label('deliverable_name'),
            MyTrialsDeliverables.tags.label('deliverable_tags'),
            MyTrialsDeliverables.notes.label('deliverable_notes'),
            MyTrialsDeliverables.created_at.label('deliverable_created_at'),
            MyTrialsDeliverables.updated_at.label('deliverable_updated_at'),
        ).outerjoin(
            MyTrialsInfo, MyTrials.id == MyTrialsInfo.my_trials_id
        ).join(
            MyTrialsDeliverables, 
            and_(
                MyTrials.id == MyTrialsDeliverables.my_trials_id,
                MyTrialsDeliverables.deliverable_uq_id == 'full_protocol'
            )
        ).where(MyTrials.org_id == form.org_id)
        
        # Apply additional filters
        filters = []
        
        # Status filter - simple string comparison
        if form.status:
            filters.append(MyTrialsDeliverables.status.in_(form.status))
        
        # Tags filter (any tag matches) - case insensitive
        if form.tags:
            tag_conditions = []
            for tag in form.tags:
                # Use array_to_string and ILIKE for case-insensitive matching
                # This avoids set-returning functions in WHERE clause
                tag_conditions.append(
                    func.array_to_string(MyTrialsDeliverables.tags, ',').ilike(f'%{tag.lower()}%')
                )
            if tag_conditions:
                filters.append(or_(*tag_conditions))

        # Search query filter (search in trial_id)
        if form.trial_id:
            filters.append(
                MyTrials.trial_id.ilike(f"%{form.trial_id}%")
            )
        
        # Search query filter (search in notes)
        if form.notes:
            filters.append(
                MyTrialsDeliverables.notes.ilike(f"%{form.notes}%")
            )
        
        # Apply all filters
        if filters:
            query = query.where(and_(*filters))
        
        # Get total count for pagination with proper joins
        count_query = select(func.count(MyTrials.id)).join(
            MyTrialsDeliverables,
            and_(
                MyTrials.id == MyTrialsDeliverables.my_trials_id,
                MyTrialsDeliverables.deliverable_uq_id == 'full_protocol'
            )
        ).where(MyTrials.org_id == form.org_id)
        if filters:
            count_query = count_query.where(and_(*filters))
        
        total_result = await db.execute(count_query)
        total_trials = total_result.scalar() or 0
        
        # Apply sorting
        sort_by = form.pagination.sort_by
        sort_dir = form.pagination.sort_dir
        
        if sort_by == "updated_at":
            sort_column = MyTrialsDeliverables.updated_at
        elif sort_by == "created_at":
            sort_column = MyTrialsDeliverables.created_at
        elif sort_by == "status":
            sort_column = MyTrialsDeliverables.status
        else:
            sort_column = MyTrialsDeliverables.updated_at
        
        if sort_dir.lower() == "desc":
            sort_column = desc(sort_column)
        
        query = query.order_by(sort_column)
        
        # Apply pagination
        page = form.pagination.page
        limit = form.pagination.limit
        query = query.offset(page * limit).limit(limit)
        
        # Execute query
        result = await db.execute(query)
        trials = result.all()
        
        # Build response
        trial_responses = []
        for row in trials:
            trial_item = ProtocolListItemResponse(
                trial_id=row.trial_id,
                deliverable_id=row.deliverable_id,
                deliverable_uq_id='full_protocol',
                protocol_uq_id=row.my_trials_uq_id,
                org_id=row.org_id,
                trial_nct_id=row.trial_nct_id,
                protocol_version_name=row.my_trials_version_name,
                status=row.deliverable_status.value,
                tags=row.deliverable_tags or [],
                notes=row.deliverable_notes,
                trial_info={
                    "trial_title": row.trial_title,
                    "conditions": row.conditions,
                } if row.trial_title else {},
                created_at=row.deliverable_created_at.isoformat(),
                updated_at=row.deliverable_updated_at.isoformat(),
            )
            
            trial_responses.append(trial_item.model_dump())
        
        # Get pagination metadata
        pagination = get_pagination_dict(
            total_count=total_trials,
            page=page,
            limit=limit
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Protocols retrieved successfully",
            data={
                "protocols": trial_responses,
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
        org_id=149,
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