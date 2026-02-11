import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, func, or_

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrial
from common.sqlalchemy_models.my_trials._main.enum import TrialStatus
from common.utils.utils_user_details import _get_user_details

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class PaginationParams(BaseModel):
    """Pagination parameters"""
    page: int = Field(default=0, ge=0, description="Page number (0-based)")
    limit: int = Field(default=20, ge=1, le=100, description="Maximum number of results per page")
    sort_by: str = Field(default="updated_at", description="Field to sort by")
    sort_dir: str = Field(default="desc", description="Sort direction (asc/desc)")


class TrialListForm(BaseModel):
    """Request model for getting list of trials"""
    user_id: Optional[int] = Field(None, description="User ID")
    org_id: Optional[int] = Field(None, description="Organization ID")
    trial_id: Optional[str] = Field(None, description="Filter by specific trial ID")
    status: Optional[List[str]] = Field(None, description="Filter by trial statuses")
    tags: Optional[List[str]] = Field(None, description="Filter by tags")
    notes: Optional[str] = Field(None, description="Search in notes")
    pagination: Optional[PaginationParams] = Field(default_factory=PaginationParams, description="Pagination parameters")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "trial_id": "MT-00000001",
                "status": ["draft", "in_progress"],
                "tags": ["oncology", "phase3"],
                "notes": "search text",
                "pagination": {
                    "page": 0,
                    "limit": 20,
                    "sort_by": "updated_at",
                    "sort_dir": "desc"
                }
            }
        }
    }


class TrialListResponse(BaseModel):
    """Response model for trial list"""
    trials: List[Dict[str, Any]]
    total: int
    page: int
    limit: int
    total_pages: int


async def handler(form: TrialListForm, db: DBSession):
    try:
        # Build the base query (fields now in MyTrial directly)
        query = select(MyTrial).where(
            MyTrial.org_id == form.org_id
        )
        
        # Apply filters
        if form.trial_id:
            query = query.where(MyTrial.trial_display_id == form.trial_id)
        
        if form.status:
            # Convert status strings to enum values
            status_enums = []
            for status_str in form.status:
                try:
                    status_enums.append(TrialStatus(status_str))
                except ValueError:
                    logger.warning(f"Invalid status value: {status_str}")
            
            if status_enums:
                query = query.where(MyTrial.status.in_(status_enums))
        
        if form.tags:
            # Filter by tags (PostgreSQL array contains)
            query = query.where(MyTrial.tags.overlap(form.tags))
        
        if form.notes:
            query = query.where(
                or_(
                    MyTrial.notes.ilike(f"%{form.notes}%"),
                    MyTrial.trial_title.ilike(f"%{form.notes}%"),
                )
            )
        
        # Get total count before pagination
        count_query = select(func.count()).select_from(query.subquery())
        total_result = await db.execute(count_query)
        total = total_result.scalar()
        
        # Apply sorting
        pagination = form.pagination or PaginationParams()
        sort_field = getattr(MyTrial, pagination.sort_by, MyTrial.updated_at)
        if pagination.sort_dir.lower() == "asc":
            query = query.order_by(sort_field.asc())
        else:
            query = query.order_by(sort_field.desc())
        
        # Apply pagination
        query = query.offset(pagination.page * pagination.limit).limit(pagination.limit)
        
        # Execute query
        result = await db.execute(query)
        trials = result.scalars().unique().all()
        
        # Prepare response data (all fields now in MyTrial directly)
        trials_data = []
        for trial in trials:
            trial_data = {
                "id": trial.id,
                "trial_id": trial.trial_display_id,
                "org_id": trial.org_id,
                "status": trial.status.value if trial.status else None,
                "tags": trial.tags or [],
                "notes": trial.notes,
                "trial_title": trial.trial_title,
                "conditions": trial.conditions or [],
                "created_at": trial.created_at.isoformat() if trial.created_at else None,
                "created_by": trial.created_by,
                "updated_at": trial.updated_at.isoformat() if trial.updated_at else None,
                "updated_by": trial.updated_by,
                # Team members deprecated - user implementing permissions later
                "team_members": []
            }
            trials_data.append(trial_data)
        
        # Calculate total pages
        total_pages = (total + pagination.limit - 1) // pagination.limit
        
        response = TrialListResponse(
            trials=trials_data,
            total=total,
            page=pagination.page,
            limit=pagination.limit,
            total_pages=total_pages
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(trials_data)} trials (page {pagination.page + 1} of {total_pages})",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error getting trials list: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error getting trials list: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = TrialListForm(
        org_id=1,
        pagination=PaginationParams(
            page=0,
            limit=20,
            sort_by="updated_at",
            sort_dir="desc"
        )
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Trial list result:", result)
