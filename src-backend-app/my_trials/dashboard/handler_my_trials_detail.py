import logging
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials.my_trials import MyTrials, MyTrialsInfo, MyTrialsTeamMember
from common.utils.utils_user_details import _get_user_details

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class MyTrialsDetailForm(BaseModel):
    """Request model for retrieving trial details"""
    user_id: int = Field(..., description="ID of the user requesting the details")
    org_id: int = Field(..., description="Organization ID")
    my_trials_id: int = Field(..., description="Trial ID to retrieve")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "my_trials_id": 1
            }
        }
    }


class UserDetail(BaseModel):
    """Basic user information"""
    email: str
    name: str
    profile_photo_thumbnail_url: Optional[str] = None


class TeamMemberDetail(BaseModel):
    """Team member details in trial response"""
    user_id: int
    details: UserDetail
    role: str
    can_edit: bool
    can_manage_team: bool
    created_at: str


class MyTrialsDetailResponse(BaseModel):
    """Response model for trial details"""
    id: int
    my_trials_uq_id: str
    org_id: int
    trial_id: str
    my_trials_version_name: str
    status: str
    tags: list[str]
    notes: Optional[str] = None
    created_at: str
    updated_at: str
    
    # Trial information (flattened)
    trial_title: Optional[str] = None
    conditions: Optional[list[str]] = None
    background_scientific: Optional[str] = None
    trial_rationale: Optional[str] = None
    trial_constraints: Optional[str] = None
    target_demographic: Optional[Dict[str, Any]] = None
    primary_indication: Optional[str] = None
    study_phase: Optional[str] = None
    study_type: Optional[str] = None
    intervention_model: Optional[str] = None
    primary_purpose: Optional[str] = None
    study_design: Optional[Dict[str, Any]] = None
    
    # Team members
    team_members: List[TeamMemberDetail] = Field(default_factory=list, description="Trial team members")


async def get_trial_team_members(db_session: DBSession, my_trials_id: int) -> List[MyTrialsTeamMember]:
    """Get all team members for a trial"""
    stmt = select(MyTrialsTeamMember).where(
        MyTrialsTeamMember.my_trials_id == my_trials_id
    ).order_by(MyTrialsTeamMember.created_at)
    
    result = await db_session.execute(stmt)
    return result.scalars().all()


async def handler(form: MyTrialsDetailForm, db: DBSession):
    try:
        # Single query with LEFT JOIN to get trial and trial info
        query = select(MyTrials, MyTrialsInfo).outerjoin(
            MyTrialsInfo, MyTrials.id == MyTrialsInfo.my_trials_id
        ).where(
            MyTrials.id == form.my_trials_id,
            MyTrials.org_id == form.org_id
        )
        
        result = await db.execute(query)
        row = result.first()
        
        if not row:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Trial not found or access denied",
                data=None
            )
        
        trial, trial_info = row
        
        # Get trial info fields if they exist
        trial_fields = {}
        if trial_info:
            trial_fields = {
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
            }
        
        # Get team members
        team_members = await get_trial_team_members(db, form.my_trials_id)
        
        # Get user details for all team members
        user_ids = [member.user_id for member in team_members]
        user_details = await _get_user_details(db, user_ids)
        
        # Build team member details with user information
        team_member_details = [
            TeamMemberDetail(
                user_id=member.user_id,
                details=user_details.get(member.user_id),
                role=member.role,
                can_edit=member.can_edit,
                can_manage_team=member.can_manage_team,
                created_at=member.created_at.isoformat()
            )
            for member in team_members
        ]
        
        # Prepare response
        response = MyTrialsDetailResponse(
            id=trial.id,
            my_trials_uq_id=trial.my_trials_uq_id,
            org_id=trial.org_id,
            trial_id=trial.trial_id,
            my_trials_version_name=trial.my_trials_version_name,
            status=trial.status.value if hasattr(trial.status, 'value') else trial.status,
            tags=trial.tags or [],
            notes=trial.notes,
            created_at=trial.created_at.isoformat(),
            updated_at=trial.updated_at.isoformat(),
            team_members=team_member_details,
            **trial_fields
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Trial details retrieved successfully",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error getting trial details: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error getting trial details: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = MyTrialsDetailForm(
        user_id=41,
        org_id=1,
        my_trials_id=2
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)
