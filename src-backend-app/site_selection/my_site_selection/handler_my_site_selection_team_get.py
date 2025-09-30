import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select
from datetime import date

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.site_selection.my_site_selection import MySiteSelection, SiteSelectionTeamMember
from common.sqlalchemy_models.user.user import User, UserProfile, UserContact
from common.utils.config_settings import get_settings


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

# Get application settings
settings = get_settings()


class GetTeamMembersForm(BaseModel):
    """Request model for getting team members from a site selection"""
    site_selection_id: Optional[int] = Field(None, description="Site Selection ID to get team members from")

    model_config = {
        "json_schema_extra": {
            "example": {
                "site_selection_id": 123
            }
        }
    }


class UserDetail(BaseModel):
    """Basic user information"""
    email: str
    name: str
    profile_photo_original_url: Optional[str] = None
    profile_photo_thumbnail_url: Optional[str] = None
    profile_photo_medium_url: Optional[str] = None
    date_of_birth: Optional[date] = None
    company_name: Optional[str] = None
    phone_primary: Optional[str] = None
    address_line1: Optional[str] = None
    address_line2: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    postal_code: Optional[str] = None
    country: Optional[str] = None


class TeamMemberDetail(BaseModel):
    """Team member details in response"""
    id: int
    user_id: int
    details: UserDetail
    role: str
    can_edit: bool
    can_manage_team: bool
    created_at: str
    updated_at: str


class GetTeamMembersResponse(BaseModel):
    """Response model for getting team members"""
    site_selection_id: int
    team_members: List[TeamMemberDetail] = Field(default_factory=list, description="Site Selection team members")
    total_members: int = Field(description="Total number of team members")


async def handler(form: GetTeamMembersForm, db: DBSession):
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
        
        # Get team members for the site selection 
        team_members_query = select(SiteSelectionTeamMember).where(
            SiteSelectionTeamMember.site_selection_id == form.site_selection_id
        ).order_by(SiteSelectionTeamMember.created_at)

        result = await db.execute(team_members_query)
        team_members = result.scalars().all()
        
        # Get unique user IDs from team members
        user_ids = [member.user_id for member in team_members]
        
        # Fetch all users, profiles, and contacts at once
        users_query = select(User).where(User.id.in_(user_ids))
        profiles_query = select(UserProfile).where(UserProfile.user_id.in_(user_ids))
        contacts_query = select(UserContact).where(UserContact.user_id.in_(user_ids))
        
        users_result = await db.execute(users_query)
        profiles_result = await db.execute(profiles_query)
        contacts_result = await db.execute(contacts_query)
        
        users = users_result.scalars().all()
        profiles = profiles_result.scalars().all()
        contacts = contacts_result.scalars().all()
        
        # Create mappings for quick lookup
        user_map = {user.id: user for user in users}
        profile_map = {profile.user_id: profile for profile in profiles}
        contact_map = {contact.user_id: contact for contact in contacts}
        
        # Prepare response data with full user details
        team_member_details = []
        for member in team_members:
            user = user_map.get(member.user_id)
            profile = profile_map.get(member.user_id)
            contact = contact_map.get(member.user_id)
            
            if not user:
                logger.warning(f"User {member.user_id} not found for team member {member.id}")
                continue
            
            user_detail = UserDetail(
                email=user.email,
                name=user.name,
                profile_photo_original_url=(
                    settings.s3_key_to_datastore_url(user.profile_photo_original_url)
                    if user.profile_photo_original_url else None
                ),
                profile_photo_thumbnail_url=(
                    settings.s3_key_to_datastore_url(user.profile_photo_thumbnail_url)
                    if user.profile_photo_thumbnail_url else None
                ),
                profile_photo_medium_url=(
                    settings.s3_key_to_datastore_url(user.profile_photo_medium_url)
                    if user.profile_photo_medium_url else None
                ),
                date_of_birth=profile.date_of_birth if profile else None,
                company_name=profile.company_name if profile else None,
                phone_primary=contact.phone_primary if contact else None,
                address_line1=contact.address_line1 if contact else None,
                address_line2=contact.address_line2 if contact else None,
                city=contact.city if contact else None,
                state=contact.state if contact else None,
                postal_code=contact.postal_code if contact else None,
                country=contact.country if contact else None
            )
            
            team_member_details.append(
                TeamMemberDetail(
                    id=member.id,
                    user_id=member.user_id,
                    details=user_detail,
                    role=member.role,
                    can_edit=member.can_edit,
                    can_manage_team=member.can_manage_team,
                    created_at=member.created_at.isoformat(),
                    updated_at=member.updated_at.isoformat()
                )
            )
        
        response = GetTeamMembersResponse(
            site_selection_id=form.site_selection_id,
            team_members=team_member_details,
            total_members=len(team_member_details)
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(team_member_details)} team members for site selection {form.site_selection_id}",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error getting team members for site selection {form.site_selection_id}: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error getting team members: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    request = GetTeamMembersForm(
        site_selection_id=1
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Get team members result:", result)