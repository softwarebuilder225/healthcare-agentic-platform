import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, func, or_

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus, PaginationRequest
from common.utils.pagination import get_pagination_dict
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrial
from common.sqlalchemy_models.my_trials._main.enum import TrialStatus
from common.utils.utils_user_details import _get_user_details

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class TrialListForm(BaseModel):
    """Request model for getting list of trials"""
    user_id: Optional[int] = Field(None, description="User ID")
    trial_id: Optional[str] = Field(None, description="Filter by specific trial ID")
    status: Optional[List[str]] = Field(None, description="Filter by trial statuses")
    tags: Optional[List[str]] = Field(None, description="Filter by tags")
    notes: Optional[str] = Field(None, description="Search in notes")
    pagination: PaginationRequest = Field(default_factory=PaginationRequest, description="Pagination parameters")

    model_config = {
        "json_schema_extra": {
            "example": {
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


async def handler(form: TrialListForm, db: DBSession):
    try:
        # Build the base query
        query = select(MyTrial)
        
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
        
        # Get pagination parameters
        page = form.pagination.page
        limit = form.pagination.limit
        sort_by = form.pagination.sort_by
        sort_dir = form.pagination.sort_dir
        
        # Apply sorting
        sort_field = getattr(MyTrial, sort_by, MyTrial.updated_at)
        if sort_dir.lower() == "asc":
            query = query.order_by(sort_field.asc())
        else:
            query = query.order_by(sort_field.desc())
        
        # Apply pagination
        query = query.offset(page * limit).limit(limit)
        
        # Execute query
        result = await db.execute(query)
        trials = result.scalars().unique().all()
        
        # Prepare response data with only specified fields
        trials_data = []
        for trial in trials:
            trial_data = {
                "id": trial.id,
                "trial_uq_id": trial.trial_uq_id,
                "trial_display_id": trial.trial_display_id,
                "trial_title": trial.trial_title,
                "phase": trial.phase,
                "conditions": trial.conditions or []
            }
            trials_data.append(trial_data)
        
        # Get pagination metadata
        pagination = get_pagination_dict(
            total_count=total,
            page=page,
            limit=limit
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Trials retrieved successfully",
            data={
                "trials": trials_data,
                "pagination": pagination
            }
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
        pagination={
            "page": 0,
            "limit": 20,
            "sort_by": "updated_at",
            "sort_dir": "desc"
        }
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
