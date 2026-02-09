import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import MySiteSelection, SiteSelectionTeamMember
from common.sqlalchemy_models.user.user import User


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class TeamMemberInput(BaseModel):
    """Individual team member input"""
    user_id: int = Field(..., description="User ID to update")
    role: str = Field(..., description="Role name for the team member")
    can_edit: bool = Field(default=False, description="Whether the user can edit the Site Selection")
    can_manage_team: bool = Field(default=False, description="Whether the user can manage team members")


class UpdateTeamMembersForm(BaseModel):
    """Request model for updating team members in a site selection"""
    site_selection_id: Optional[int] = Field(None, description="Site Selection ID to update team members")
    team_members: List[TeamMemberInput] = Field(..., description="List of team members to update")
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
    updated_at: str


class UpdateTeamMembersResponse(BaseModel):
    """Response model for updating team members"""
    site_selection_id: int
    updated_members: List[TeamMemberDetail] = Field(default_factory=list, description="Successfully updated team members")
    not_found_members: List[Dict[str, Any]] = Field(default_factory=list, description="Members that don't exist in the team")
    invalid_members: List[Dict[str, Any]] = Field(default_factory=list, description="Members that don't exist in the system")
    total_updated: int = Field(description="Total number of members updated")
    total_not_found: int = Field(description="Total number of members not found in team")
    total_invalid: int = Field(description="Total number of invalid members")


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
        
        # Get all user IDs from the request
        requested_user_ids = [member.user_id for member in form.team_members]
        
        # Verify all users exist in the User table
        users_query = select(User.id).where(User.id.in_(requested_user_ids))
        users_result = await db.execute(users_query)
        valid_user_ids = {user_id for (user_id,) in users_result.fetchall()}
        
        # Get existing team members
        existing_members_query = select(SiteSelectionTeamMember).where(
            SiteSelectionTeamMember.site_selection_id == form.site_selection_id
        )
        existing_result = await db.execute(existing_members_query)
        existing_members = existing_result.scalars().all()
        existing_user_map = {member.user_id: member for member in existing_members}
        
        updated_members = []
        not_found_members = []
        invalid_members = []
        
        # Process each team member
        for member_input in form.team_members:
            # Check if user exists in User table
            if member_input.user_id not in valid_user_ids:
                invalid_members.append({
                    "user_id": member_input.user_id,
                    "reason": "User does not exist in the system"
                })
                logger.warning(f"User {member_input.user_id} does not exist - cannot update in Site Selection {form.site_selection_id}")
                continue
            
            # Check if user is a team member
            if member_input.user_id not in existing_user_map:
                not_found_members.append({
                    "user_id": member_input.user_id,
                    "reason": "User is not a team member of this Site Selection"
                })
                logger.info(f"User {member_input.user_id} is not a team member of Site Selection {form.site_selection_id}")
                continue
            
            # Update existing team member
            member = existing_user_map[member_input.user_id]
            member.role = member_input.role
            member.can_edit = member_input.can_edit
            member.can_manage_team = member_input.can_manage_team

            updated_members.append(member)
            logger.info(f"Updating user {member_input.user_id} with role '{member_input.role}' in Site Selection {form.site_selection_id}")

        # Commit changes if any updates were made
        if updated_members:
            await db.commit()
            # Refresh all updated members to ensure we have latest data
            for member in updated_members:
                await db.refresh(member)
        
        # Prepare response data
        updated_member_details = [
            TeamMemberDetail(
                user_id=member.user_id,
                role=member.role,
                can_edit=member.can_edit,
                can_manage_team=member.can_manage_team,
                created_at=member.created_at.isoformat(),
                updated_at=member.updated_at.isoformat()
            )
            for member in updated_members
        ]
        
        response = UpdateTeamMembersResponse(
            site_selection_id=form.site_selection_id,
            updated_members=updated_member_details,
            not_found_members=not_found_members,
            invalid_members=invalid_members,
            total_updated=len(updated_members),
            total_not_found=len(not_found_members),
            total_invalid=len(invalid_members)
        )

        message = f"Successfully processed team members for Site Selection {form.site_selection_id}. Updated: {len(updated_members)}, Not Found: {len(not_found_members)}, Invalid: {len(invalid_members)}"

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error updating team members for Site Selection {form.site_selection_id}: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating team members: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    request = UpdateTeamMembersForm(
        site_selection_id=1,
        team_members=[
            {
                "user_id": 5,
                "role": "admin",
                "can_edit": True,
                "can_manage_team": True
            },
            {
                "user_id": 100,
                "role": "contributor",
                "can_edit": True,
                "can_manage_team": False
            },
            {
                "user_id": 200,
                "role": "reviewer",
                "can_edit": False,
                "can_manage_team": False
            }
        ]
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Update team members result:", result)