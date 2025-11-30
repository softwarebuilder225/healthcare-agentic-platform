import logging
from typing import Optional, Dict, Any, List
from datetime import date
from pydantic import BaseModel, Field
from sqlalchemy import select, and_
from sqlalchemy.orm import selectinload

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import (
    MyTrials, MyTrialsInfo, MyTrialsTeamMember, MyTrialsDeliverables, MyTrialsDeliverablesTrialContext
)
from common.utils.utils_user_details import _get_user_details

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

class ProtocolDetailForm(BaseModel):
    """Request model for retrieving protocol details"""
    user_id: int = Field(..., description="ID of the user requesting the details")
    org_id: int = Field(..., description="Organization ID")
    deliverable_id: int = Field(..., description="Protocol deliverable ID")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "deliverable_id": 1
            }
        }
    }


class UserDetail(BaseModel):
    """Basic user information"""
    email: str
    name: str
    profile_photo_thumbnail_url: Optional[str] = None


class TeamMemberDetail(BaseModel):
    """Team member details in protocol response"""
    user_id: int
    details: UserDetail
    role: str
    can_edit: bool
    can_manage_team: bool
    created_at: str


class ProtocolDetailResponse(BaseModel):
    """Response model for protocol details"""
    id: int
    protocol_uq_id: str
    org_id: int
    trial_id: str
    protocol_version_name: str
    status: str
    tags: list[str]
    notes: Optional[str] = None
    created_at: str
    updated_at: str
    
    # Trial information from MyTrialsInfo
    trial_title: Optional[str] = None
    conditions: Optional[list[str]] = None
    
    # Trial contexts from MyTrialsDeliverablesTrialContext
    trial_context: List[Dict[str, Any]] = Field(default_factory=list, description="Trial context information")
    
    # Team members
    team_members: List[TeamMemberDetail] = Field(default_factory=list, description="Protocol team members")


async def get_trial_team_members(db_session: DBSession, my_trials_id: int) -> List[MyTrialsTeamMember]:
    """Get all team members for a trial"""
    stmt = select(MyTrialsTeamMember).where(
        MyTrialsTeamMember.my_trials_id == my_trials_id
    ).order_by(MyTrialsTeamMember.created_at)
    
    result = await db_session.execute(stmt)
    return result.scalars().all()


async def handler(form: ProtocolDetailForm, db: DBSession):
    try:
        # Query protocol deliverable directly with trial info
        query = select(
            MyTrials.id.label('trial_id'),
            MyTrials.my_trials_uq_id,
            MyTrials.org_id,
            MyTrials.trial_id.label('trial_nct_id'),
            MyTrials.my_trials_version_name,
            MyTrialsInfo.trial_title,
            MyTrialsInfo.conditions,
            MyTrialsDeliverables.id.label('deliverable_id'),
            MyTrialsDeliverables.status.label('deliverable_status'),
            MyTrialsDeliverables.name.label('deliverable_name'),
            MyTrialsDeliverables.tags.label('deliverable_tags'),
            MyTrialsDeliverables.notes.label('deliverable_notes'),
            MyTrialsDeliverables.created_at.label('deliverable_created_at'),
            MyTrialsDeliverables.updated_at.label('deliverable_updated_at'),
        ).join(
            MyTrials, MyTrialsDeliverables.my_trials_id == MyTrials.id
        ).outerjoin(
            MyTrialsInfo, MyTrials.id == MyTrialsInfo.my_trials_id
        ).where(
            MyTrialsDeliverables.id == form.deliverable_id,
            MyTrialsDeliverables.org_id == form.org_id,
            MyTrialsDeliverables.deliverable_uq_id == 'full_protocol'
        )
        
        result = await db.execute(query)
        row = result.first()
        
        if not row:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Protocol deliverable not found or access denied",
                data=None
            )
        
        # Get trial contexts for this protocol deliverable
        context_query = select(MyTrialsDeliverablesTrialContext).where(
            MyTrialsDeliverablesTrialContext.deliverable_id == row.deliverable_id
        ).order_by(MyTrialsDeliverablesTrialContext.created_at)
        
        context_result = await db.execute(context_query)
        trial_context = context_result.scalars().all()
        
        # Build trial contexts list
        trial_context_list = [
            {
                "context_type": ctx.context_type,
                "trial_info": ctx.trial_info,
                "source": ctx.source,
                "notes": ctx.notes,
                "tags": ctx.tags or [],
                "updated_at": ctx.updated_at.isoformat()
            }
            for ctx in trial_context
        ]
        
        # Get team members (from the trial level)
        team_members = await get_trial_team_members(db, row.trial_id)
        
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
        response = ProtocolDetailResponse(
            id=row.trial_id,
            protocol_uq_id=row.my_trials_uq_id,
            org_id=row.org_id,
            trial_id=row.trial_nct_id,
            protocol_version_name=row.my_trials_version_name,
            status=row.deliverable_status.value,
            tags=row.deliverable_tags or [],
            notes=row.deliverable_notes,
            created_at=row.deliverable_created_at.isoformat(),
            updated_at=row.deliverable_updated_at.isoformat(),
            trial_title=row.trial_title,
            conditions=row.conditions,
            trial_context=trial_context_list,
            team_members=team_member_details
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Protocol details retrieved successfully",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error retrieving protocol details: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving protocol details: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    request = ProtocolDetailForm(
        user_id=1,
        org_id=149,
        deliverable_id=1
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)