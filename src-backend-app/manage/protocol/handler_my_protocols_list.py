import logging
from typing import List, Dict, Any, Optional
from datetime import date
from pydantic import BaseModel, Field
from sqlalchemy import select, func, and_, or_, desc
from sqlalchemy.orm import joinedload, selectinload

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus, PaginationRequest
from common.utils.pagination import get_pagination_dict

from common.sqlalchemy_models.protocol.my_protocol import MyProtocol, ProtocolTrialInfo, ProtocolTeamMember
from common.sqlalchemy_models.protocol.my_protocol import ProtocolStatus
from common.utils.utils_user_details import _get_user_details

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class ProtocolListForm(BaseModel):
    """Request model for retrieving a list of protocols"""
    user_id             : Optional[int]                 = Field(None, description="User ID")
    
    org_id              : Optional[int]                 = Field(None, description="Organization ID filter")
    trial_id            : Optional[str]                 = Field(None, description="Trial ID filter")
    status              : Optional[List[str]]           = Field(None, description="List of protocol statuses to filter by")
    tags                : Optional[List[str]]           = Field(None, description="List of tags to filter by")
    notes               : Optional[str]                 = Field(None, description="Search notes field")

    pagination          : PaginationRequest             = Field(default_factory=PaginationRequest, description="Pagination parameters")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "status": ["draft", "in_progress"],
                "trial_id": "NCT",
                "tags": ["oncology", "phase-3"],
                "notes": "primary endpoint",
                "pagination": {
                    "page": 0,
                    "limit": 20,
                    "sort_by": "created_at",
                    "sort_dir": "desc"
                }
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
    """Team member details in protocol response"""
    user_id: int
    details: UserDetail
    role: str
    can_edit: bool
    can_manage_team: bool
    created_at: str
    

class ProtocolListItemResponse(BaseModel):
    """Response model for a protocol list item"""
    id: int
    protocol_uq_id: str
    org_id: int
    trial_id: str
    protocol_version_name: str
    status: str
    tags: List[str]
    notes: Optional[str] = None
    created_at: str
    updated_at: str
    
    # Optional trial info
    trial_info              : Optional[Dict[str, Any]] = None

    # Team members
    team_members            : List[TeamMemberDetail] = Field(default_factory=list, description="Protocol team members")


async def get_protocol_team_members(db: DBSession, protocol_ids: List[int]) -> Dict[int, List[ProtocolTeamMember]]:
    """Get team members for protocols"""
    if not protocol_ids:
        return {}
    
    # Query to get all team members for the protocols
    team_query = select(ProtocolTeamMember).where(
        ProtocolTeamMember.protocol_id.in_(protocol_ids)
    ).order_by(ProtocolTeamMember.created_at)
    
    result = await db.execute(team_query)
    team_members = result.scalars().all()
    
    # Group by protocol_id
    protocol_teams = {}
    for member in team_members:
        if member.protocol_id not in protocol_teams:
            protocol_teams[member.protocol_id] = []
        protocol_teams[member.protocol_id].append(member)
    
    # Ensure all protocol IDs have lists (even if empty)
    for protocol_id in protocol_ids:
        if protocol_id not in protocol_teams:
            protocol_teams[protocol_id] = []
    
    return protocol_teams


async def handler(form: ProtocolListForm, db: DBSession):
    try:
        # Build base query with trial info
        query = select(MyProtocol, ProtocolTrialInfo).outerjoin(
            ProtocolTrialInfo, MyProtocol.id == ProtocolTrialInfo.protocol_id
        )
        
        # Apply additional filters
        filters = []
        
        # Organization filter
        if form.org_id is not None:
            filters.append(MyProtocol.org_id == form.org_id)

        # Status filter
        if form.status:
            try:
                status_enums = [ProtocolStatus(status) for status in form.status]
                filters.append(MyProtocol.status.in_(status_enums))
            except ValueError as e:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Invalid status provided: {str(e)}",
                    data=None
                )
        
        # Trial ID filter
        if form.trial_id:
            filters.append(MyProtocol.trial_id.ilike(f'%{form.trial_id.lower()}%'))
        
        # Tags filter (any tag matches) - case insensitive
        if form.tags:
            tag_conditions = []
            for tag in form.tags:
                # Use array_to_string and ILIKE for case-insensitive matching
                tag_conditions.append(
                    func.array_to_string(MyProtocol.tags, ',').ilike(f'%{tag.lower()}%')
                )
            if tag_conditions:
                filters.append(or_(*tag_conditions))
        
        # Notes filter (search in notes field)
        if form.notes:
            filters.append(MyProtocol.notes.ilike(f"%{form.notes}%"))
        
        # Apply all filters
        if filters:
            query = query.where(and_(*filters))
        
        # Get total count for pagination
        count_query = select(func.count()).select_from(query.subquery())
        total_result = await db.execute(count_query)
        total_protocols = total_result.scalar() or 0
        
        # Apply sorting
        sort_by = form.pagination.sort_by
        sort_dir = form.pagination.sort_dir
        
        if sort_by == "trial_id":
            sort_column = MyProtocol.trial_id
        elif sort_by == "protocol_version_name":
            sort_column = MyProtocol.protocol_version_name
        elif sort_by == "status":
            sort_column = MyProtocol.status
        elif sort_by == "org_id":
            sort_column = MyProtocol.org_id
        elif sort_by == "created_at":
            sort_column = MyProtocol.created_at
        elif sort_by == "updated_at":
            sort_column = MyProtocol.updated_at
        else:
            sort_column = MyProtocol.created_at  # Default sort by created_at
        
        if sort_dir.lower() == "desc":
            sort_column = desc(sort_column)
        
        query = query.order_by(sort_column)
        
        # Apply pagination
        page = form.pagination.page
        limit = form.pagination.limit
        query = query.offset(page * limit).limit(limit)
        
        # Execute query
        result = await db.execute(query)
        protocol_rows = result.all()
        
        if not protocol_rows:
            # Get pagination metadata for empty results
            pagination = get_pagination_dict(
                total_count=0,
                page=page,
                limit=limit
            )
            
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="No protocols found",
                data={
                    "protocols": [],
                    "pagination": pagination
                }
            )
        
        # Get team members for all protocols
        protocol_ids = [row[0].id for row in protocol_rows]  # row[0] is the MyProtocol object
        protocol_teams = await get_protocol_team_members(db, protocol_ids)
        
        # Collect all unique user IDs from all team members
        all_user_ids = set()
        for team_members in protocol_teams.values():
            for member in team_members:
                all_user_ids.add(member.user_id)
        
        # Get user details for all team members at once
        user_details = await _get_user_details(db, list(all_user_ids))
        
        # Build response
        protocol_responses = []
        for row in protocol_rows:
            protocol = row[0]  # MyProtocol object
            trial_info = row[1]  # ProtocolTrialInfo object (may be None)
            
            # Build trial info dict if trial info exists
            trial_info_dict = None
            if trial_info:
                trial_info_dict = {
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
            
            # Build team members list with user details
            team_members = protocol_teams.get(protocol.id, [])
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
            
            protocol_item = ProtocolListItemResponse(
                id=protocol.id,
                protocol_uq_id=protocol.protocol_uq_id,
                org_id=protocol.org_id,
                trial_id=protocol.trial_id,
                protocol_version_name=protocol.protocol_version_name,
                status=protocol.status.value if hasattr(protocol.status, 'value') else protocol.status,
                tags=protocol.tags or [],
                notes=protocol.notes,
                created_at=protocol.created_at.isoformat(),
                updated_at=protocol.updated_at.isoformat(),
                trial_info=trial_info_dict,
                team_members=team_member_details
            )
            
            protocol_responses.append(protocol_item.model_dump())
        
        # Get pagination metadata
        pagination = get_pagination_dict(
            total_count=total_protocols,
            page=page,
            limit=limit
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Protocols retrieved successfully",
            data={
                "protocols": protocol_responses,
                "pagination": pagination
            }
        )
        
    except Exception as e:
        logger.error(f"Error retrieving protocols: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving protocols: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test full featured handler
    request = ProtocolListForm(
        user_id=55,
        org_id=1,
        status=["draft","in_progress"],
        # trial_id="NCT04567890",
        tags=["diabetes"],
        # notes="primary endpoint",
        pagination={
            "page": 0,
            "limit": 10,
            "sort_by": "created_at",
            "sort_dir": "desc"
        }
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Protocol list result:", result)