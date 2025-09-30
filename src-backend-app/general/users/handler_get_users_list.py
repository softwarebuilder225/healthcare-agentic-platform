import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select
from datetime import date

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus

from common.sqlalchemy_models.user.org import Organization, OrganizationMember, OrganizationRoleType
from common.utils.utils_user_details import _get_user_details


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class GetOrgMembersForm(BaseModel):
    """Request model for getting organization members"""
    org_id              : int = Field(..., description="Organization ID to get members from")
    include_inactive    : bool = Field(default=False, description="Include inactive members")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 123,
                "include_inactive": False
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


class OrgMemberDetail(BaseModel):
    """Organization member details in response"""
    id: int
    user_id: int
    details: UserDetail
    role: str
    permissions: Dict[str, Any]
    is_active: bool
    created_at: str
    updated_at: str


class GetOrgMembersResponse(BaseModel):
    """Response model for getting organization members"""
    org_id: int
    org_uq_id: str
    org_name: str
    members: List[OrgMemberDetail] = Field(default_factory=list, description="Organization members")
    total_members: int = Field(description="Total number of members")


async def handler(form: GetOrgMembersForm, db: DBSession):
    try:
        # First, verify the organization exists
        org_query = select(Organization).where(Organization.id == form.org_id)
        org_result = await db.execute(org_query)
        organization = org_result.scalar_one_or_none()

        if not organization:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Organization with ID {form.org_id} not found",
                data=None
            )
        
        # Get organization members
        members_query = select(OrganizationMember).where(
            OrganizationMember.org_id == form.org_id
        )
        
        # Filter by active status if requested
        if not form.include_inactive:
            members_query = members_query.where(OrganizationMember.is_active == True)
        
        members_query = members_query.order_by(OrganizationMember.created_at)
        
        result = await db.execute(members_query)
        org_members = result.scalars().all()
        
        # Get unique user IDs from members
        user_ids = [member.user_id for member in org_members]
        
        # Get user details using the utility function
        user_details = await _get_user_details(db, user_ids)
        
        # Prepare response data with full user details
        member_details = []
        for member in org_members:
            user_detail_dict = user_details.get(member.user_id)
            
            if not user_detail_dict:
                logger.warning(f"User {member.user_id} not found for organization member {member.id}")
                continue
            
            member_details.append(
                OrgMemberDetail(
                    id=member.id,
                    user_id=member.user_id,
                    details=user_detail_dict,
                    role=member.role.value if hasattr(member.role, 'value') else member.role,
                    permissions=member.permissions or {},
                    is_active=member.is_active,
                    created_at=member.created_at.isoformat(),
                    updated_at=member.updated_at.isoformat()
                )
            )
        
        response = GetOrgMembersResponse(
            org_id=form.org_id,
            org_uq_id=organization.org_uq_id,
            org_name=organization.name,
            members=member_details,
            total_members=len(member_details)
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(member_details)} members for organization {organization.name}",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error getting members for organization {form.org_id}: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error getting organization members: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    request = GetOrgMembersForm(
        org_id=1,
        include_inactive=True
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Get organization members result:", result)