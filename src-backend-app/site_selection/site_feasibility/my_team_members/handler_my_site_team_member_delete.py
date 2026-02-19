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

class DeleteMySiteTeamMemberForm(BaseModel):
    """Request model for deleting team member(s) from a site"""
    site_id         : int = Field(..., description="Site ID")
    team_member_ids : List[int] = Field(..., description="List of Team Member IDs to delete")
    
    org_id          : Optional[int] = Field(None, description="Organization ID")
    user_id         : Optional[int] = Field(None, description="User ID performing the deletion")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "site_id": 123,
                "team_member_ids": [456, 789],
                "org_id": 1,
                "user_id": 55
            }
        }
    }


class DeletedMySiteTeamMemberInfo(BaseModel):
    """Information about a deleted team member"""
    team_member_id: int
    name: str
    role: str


class DeleteMySiteTeamMemberResponse(BaseModel):
    """Response model for deleting team members"""
    site_id: int
    deleted_members: List[DeletedMySiteTeamMemberInfo] = Field(default_factory=list)
    not_found_ids: List[int] = Field(default_factory=list)
    total_deleted: int


# ============================================
# HANDLER
# ============================================

async def handler(form: DeleteMySiteTeamMemberForm, db: DBSession = None):
    """Main handler for deleting site team members"""
    try:
        if not form.team_member_ids:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="No team member IDs provided for deletion",
                data=None
            )
        
        # Find all team members to delete
        team_members_query = select(MySiteTeamMember).where(
            MySiteTeamMember.id.in_(form.team_member_ids),
            MySiteTeamMember.site_id == form.site_id
        )
        
        if form.org_id:
            team_members_query = team_members_query.where(
                MySiteTeamMember.org_id == form.org_id
            )
        
        result = await db.execute(team_members_query)
        team_members = result.scalars().all()
        
        # Track found and not found IDs
        found_ids = {member.id for member in team_members}
        not_found_ids = [tid for tid in form.team_member_ids if tid not in found_ids]
        
        if not team_members:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="No team members found with the provided IDs",
                data={
                    "not_found_ids": not_found_ids
                }
            )
        
        # Prepare response data before deletion
        deleted_members_info = []
        for member in team_members:
            deleted_members_info.append(
                DeletedMySiteTeamMemberInfo(
                    team_member_id=member.id,
                    name=member.full_name,
                    role=member.role
                )
            )
            
            # Log CV file reference if exists (not deleting from S3)
            if member.cv_url:
                logger.info(f"Team member {member.id} has CV file: {member.cv_url}")
        
        # Delete team members from database
        for member in team_members:
            await db.delete(member)
        
        await db.commit()
        
        # Prepare response
        response_data = DeleteMySiteTeamMemberResponse(
            site_id=form.site_id,
            deleted_members=deleted_members_info,
            not_found_ids=not_found_ids,
            total_deleted=len(deleted_members_info)
        )
        
        message = f"Successfully deleted {len(deleted_members_info)} team member(s)"
        if not_found_ids:
            message += f". {len(not_found_ids)} team member(s) not found: {not_found_ids}"
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data=response_data.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error deleting team members: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error deleting team members: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = DeleteMySiteTeamMemberForm(
        site_id=2265,
        team_member_ids=[1],
        org_id=1,
        user_id=41
    )
    
    print("Testing delete site team members:")
    result = test_handler(handler, request, stage='dev')
    print(result)
