import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus

from common.sqlalchemy_models.site_selection.my_site_selection import MySiteSelection, SiteSelectionTeamMember


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class TeamMemberInput(BaseModel):
    """Individual team member input"""
    user_id: int = Field(..., description="User ID to add to the team")
    role: str = Field(..., description="Role name for the team member")
    can_edit: bool = Field(default=False, description="Whether the user can edit the protocol")
    can_manage_team: bool = Field(default=False, description="Whether the user can manage team members")


class UpdateTeamMembersForm(BaseModel):
    """Request model for adding team members to a site selection"""
    site_selection_id: Optional[int] = Field(None, description="Site Selection ID to add team members to")
    team_members: List[TeamMemberInput] = Field(..., description="List of team members to add")
    user_id: Optional[int] = Field(None, description='USER ID')
    org_id: Optional[int] = Field(None, description='Active Organization ID')

    model_config = {
        "json_schema_extra": {
            "example": {
                "site_selection_id": 123,
                "team_members": [
                    {
                        "user_id": 456,
                        "role": "reviewer",
                        "can_edit": True,
                        "can_manage_team": False
                    },
                    {
                        "user_id": 789,
                        "role": "contributor",
                        "can_edit": True,
                        "can_manage_team": False
                    },
                    {
                        "user_id": 101,
                        "role": "admin",
                        "can_edit": True,
                        "can_manage_team": True
                    }
                ]
            }
        }
    }


class TeamMemberDetail(BaseModel):
    """Team member details in response"""
    user_id: int
    role: str
    can_edit: bool
    can_manage_team: bool
    created_at: str


class UpdateTeamMembersResponse(BaseModel):
    """Response model for adding team members"""
    site_selection_id: int
    updated_members: List[TeamMemberDetail] = Field(default_factory=list, description="Successfully updated team members")
    skipped_members: List[Dict[str, Any]] = Field(default_factory=list, description="Members that were skipped (already exist)")
    total_updated: int = Field(description="Total number of members updated")
    total_skipped: int = Field(description="Total number of members skipped")


async def handler(form: UpdateTeamMembersForm, db: DBSession):
    try:
        # First, verify the site selection exists
        site_selection_query = select(MySiteSelection).where(MySiteSelection.id == form.site_selection_id)
        site_selection_result = await db.execute(site_selection_query)
        site_selection = site_selection_result.scalar_one_or_none()

        if not site_selection:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Site Selection with ID {form.site_selection_id} not found",
                data=None
            )
        
        # Get existing team members to avoid duplicates
        existing_members_query = select(SiteSelectionTeamMember).where(
            SiteSelectionTeamMember.site_selection_id == form.site_selection_id
        )
        existing_result = await db.execute(existing_members_query)
        existing_members = existing_result.scalars().all()
        existing_user_ids = {member.user_id: member for member in existing_members}
        
        updated_members = []
        skipped_members = []
        
        # Process each team member
        for member_input in form.team_members:
            # Skip if user is already a team member
            if member_input.user_id in existing_user_ids:
                member = existing_user_ids[member_input.user_id]
                member.role = member_input.role
                member.can_edit = member_input.can_edit
                member.can_manage_team = member_input.can_manage_team

                updated_members.append(member)
                logger.info(f"Updating user {member_input.user_id} with role '{member_input.role}' to site selection {form.site_selection_id}")
            else:
                skipped_members.append({
                    "user_id": member_input.user_id,
                    "reason": "User doesn't exist"
                })
                logger.info(f"Skipping user {member_input.user_id} - doesn't exist")
                continue

        if updated_members:
            await db.commit()
        
        # Prepare response data
        updated_member_details = [
            TeamMemberDetail(
                user_id=member.user_id,
                role=member.role,
                can_edit=member.can_edit,
                can_manage_team=member.can_manage_team,
                created_at=member.created_at.isoformat()
            )
            for member in updated_members
        ]
        
        response = UpdateTeamMembersResponse(
            site_selection_id=form.site_selection_id,
            updated_members=updated_member_details,
            skipped_members=skipped_members,
            total_updated=len(updated_members),
            total_skipped=len(skipped_members)
        )

        message = f"Successfully processed team members for site selection {form.site_selection_id}. Added: {len(updated_members)}, Skipped: {len(skipped_members)}"

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error adding team members to site selection {form.site_selection_id}: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error adding team members: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    request = UpdateTeamMembersForm(
        site_selection_id=2,
        team_members=[
            {
                "user_id": 10,
                "role": "reviewer",
                "can_edit": True,
                "can_manage_team": False
            },
            {
                "user_id": 11,
                "role": "contributor",
                "can_edit": True,
                "can_manage_team": False
            },
            {
                "user_id": 12,
                "role": "observer",
                "can_edit": False,
                "can_manage_team": False
            }
        ]
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Add team members result:", result)
