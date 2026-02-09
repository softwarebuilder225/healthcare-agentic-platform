import logging
from typing     import List, Optional
from pydantic   import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies                                     import DBSession
from common.models.api_models                                   import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials.site_selection.my_site_selection  import MySiteTeamMember

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


# ============================================
# PYDANTIC MODELS
# ============================================

class UpdateMySiteTeamMemberForm(BaseModel):
    """Request model for updating a site team member (partial updates)"""
    site_id         : int = Field(..., description="Site ID")
    team_member_id  : int = Field(..., description="Team Member ID to update")
    
    org_id          : Optional[int] = Field(None, description="Organization ID")
    user_id         : Optional[int] = Field(None, description="User ID performing the update")
    
    # Fields that can be updated
    is_active       : Optional[bool] = Field(None, description="Update active status")
    tags            : Optional[List[str]] = Field(None, description="Update tags")
    notes           : Optional[str] = Field(None, description="Update notes")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "site_id": 123,
                "team_member_id": 456,
                "is_active": False,
                "tags": ["on-leave", "returning-2025"],
                "notes": "Team member on sabbatical leave"
            }
        }
    }


# ============================================
# HANDLER
# ============================================

async def handler(form: UpdateMySiteTeamMemberForm, db: DBSession = None):
    """Main handler for updating site team members"""
    try:
        # Find the team member by ID and site_id
        team_member_query = select(MySiteTeamMember).where(
            MySiteTeamMember.id == form.team_member_id,
            MySiteTeamMember.site_id == form.site_id
        )
        
        if form.org_id:
            team_member_query = team_member_query.where(
                MySiteTeamMember.org_id == form.org_id
            )
        
        result = await db.execute(team_member_query)
        team_member = result.scalar_one_or_none()
        
        if not team_member:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Team member not found or does not belong to this site",
                data=None
            )
        
        # Track what was updated
        updated_fields = []
        
        # Update is_active if provided
        if form.is_active is not None:
            team_member.is_active = form.is_active
            updated_fields.append("is_active")
        
        # Update tags if provided
        if form.tags is not None:
            # Convert tags to set to remove duplicates, then back to list
            team_member.tags = list(set(form.tags))
            updated_fields.append("tags")
        
        # Update notes if provided
        if form.notes is not None:
            team_member.notes = form.notes
            updated_fields.append("notes")
        
        # Check if anything was updated
        if not updated_fields:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="No fields to update provided",
                data=None
            )
        
        # Commit changes
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Team member updated successfully. Updated fields: {', '.join(updated_fields)}",
            data={
                "team_member_id": team_member.id,
                "updated_fields": updated_fields
            }
        )
        
    except Exception as e:
        logger.error(f"Error updating team member: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating team member: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = UpdateMySiteTeamMemberForm(
        site_id=2265,
        team_member_id=2,
        org_id=1,
        user_id=41,
        is_active=False,
        tags=["on-leave", "returning-2025"],
        notes="Team member on sabbatical leave"
    )
    
    print("Testing update site team member:")
    result = test_handler(handler, request, stage='dev')
    print(result)
