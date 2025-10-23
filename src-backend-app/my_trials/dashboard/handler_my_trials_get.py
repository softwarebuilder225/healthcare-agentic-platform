import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, func, or_

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials.my_trials import (
    MyTrials, MyTrialsInfo, MyTrialsTeamMember, MyTrialsStatus
)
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
        # Build the base query with JOIN to MyTrialsInfo
        query = select(MyTrials).outerjoin(
            MyTrialsInfo, MyTrials.id == MyTrialsInfo.my_trials_id
        ).where(
            MyTrials.org_id == form.org_id
        )
        
        # Apply filters
        if form.trial_id:
            query = query.where(MyTrials.trial_id == form.trial_id)
        
        if form.status:
            # Convert status strings to enum values
            status_enums = []
            for status_str in form.status:
                try:
                    status_enums.append(MyTrialsStatus(status_str))
                except ValueError:
                    logger.warning(f"Invalid status value: {status_str}")
            
            if status_enums:
                query = query.where(MyTrials.status.in_(status_enums))
        
        if form.tags:
            # Filter by tags (PostgreSQL array contains)
            query = query.where(MyTrials.tags.overlap(form.tags))
        
        if form.notes:
            query = query.where(
                or_(
                    MyTrials.notes.ilike(f"%{form.notes}%"),
                    MyTrialsInfo.trial_title.ilike(f"%{form.notes}%"),
                    MyTrialsInfo.background_scientific.ilike(f"%{form.notes}%")
                )
            )
        
        # Get total count before pagination
        count_query = select(func.count()).select_from(query.subquery())
        total_result = await db.execute(count_query)
        total = total_result.scalar()
        
        # Apply sorting
        pagination = form.pagination or PaginationParams()
        sort_field = getattr(MyTrials, pagination.sort_by, MyTrials.updated_at)
        if pagination.sort_dir.lower() == "asc":
            query = query.order_by(sort_field.asc())
        else:
            query = query.order_by(sort_field.desc())
        
        # Apply pagination
        query = query.offset(pagination.page * pagination.limit).limit(pagination.limit)
        
        # Execute query
        result = await db.execute(query)
        trials = result.scalars().unique().all()
        
        # Prepare response data
        trials_data = []
        for trial in trials:
            # Get trial info
            trial_info_query = select(MyTrialsInfo).where(
                MyTrialsInfo.my_trials_id == trial.id
            )
            info_result = await db.execute(trial_info_query)
            trial_info = info_result.scalar_one_or_none()
            
            # Get team members
            team_query = select(MyTrialsTeamMember).where(
                MyTrialsTeamMember.my_trials_id == trial.id
            )
            team_result = await db.execute(team_query)
            team_members = team_result.scalars().all()
            
            # Get user details for team members
            team_details = []
            if team_members:
                user_ids = [member.user_id for member in team_members]
                user_details_map = await _get_user_details(db, user_ids)
                
                for member in team_members:
                    user_detail = user_details_map.get(member.user_id, {})
                    team_details.append({
                        "user_id": member.user_id,
                        "user_name": user_detail.get("user_name"),
                        "email": user_detail.get("email"),
                        "role": member.role,
                        "can_edit": member.can_edit,
                        "can_manage_team": member.can_manage_team,
                        "created_at": member.created_at.isoformat() if member.created_at else None
                    })
            
            trial_data = {
                "id": trial.id,
                "trial_id": trial.trial_id,
                "org_id": trial.org_id,
                "status": trial.status.value if trial.status else None,
                "tags": trial.tags or [],
                "notes": trial.notes,
                "created_at": trial.created_at.isoformat() if trial.created_at else None,
                "created_by": trial.created_by,
                "updated_at": trial.updated_at.isoformat() if trial.updated_at else None,
                "updated_by": trial.updated_by,
                "team_members": team_details
            }
            
            # Add trial info fields if available
            if trial_info:
                trial_data.update({
                    "trial_title": trial_info.trial_title,
                    "conditions": trial_info.conditions or [],
                    "background_scientific": trial_info.background_scientific,
                    "trial_rationale": trial_info.trial_rationale,
                    "trial_constraints": trial_info.trial_constraints,
                    "target_demographic": trial_info.target_demographic,
                    "primary_indication": trial_info.primary_indication,
                    "study_phase": trial_info.study_phase,
                    "study_type": trial_info.study_type,
                    "intervention_model": trial_info.intervention_model,
                    "primary_purpose": trial_info.primary_purpose,
                    "study_design": trial_info.study_design
                })
            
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
