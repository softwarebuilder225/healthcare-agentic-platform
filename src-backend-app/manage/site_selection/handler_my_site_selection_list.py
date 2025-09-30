import logging
from typing import List, Dict, Any, Optional
from datetime import date
from pydantic import BaseModel, Field
from sqlalchemy import select, func, and_, or_, desc, any_
from sqlalchemy.orm import joinedload, selectinload

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus, PaginationRequest
from common.utils.pagination import get_pagination_dict

from common.sqlalchemy_models.site_selection.my_site_selection import MySiteSelection, SiteSelectionTrialInfo, MySiteSelectionSites, SiteSelectionTeamMember
from common.sqlalchemy_models.site_selection.enum import SiteSelectionStatus, SiteStatus

from site_selection.utils.utils_site_selection import _get_user_details

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class SiteSelectionListForm(BaseModel):
    """Request model for retrieving a list of site selections"""
    user_id             : Optional[int]                 = Field(None, description="User ID")
    
    org_id              : Optional[int]                 = Field(None, description="Organization ID filter")
    trial_id            : Optional[str]                 = Field(None, description="Trial ID filter")
    status              : Optional[List[str]]           = Field(None, description="List of site selection statuses to filter by")
    tags                : Optional[List[str]]           = Field(None, description="List of tags to filter by")
    notes               : Optional[str]                 = Field(None, description="Search notes field")

    pagination          : PaginationRequest             = Field(default_factory=PaginationRequest, description="Pagination parameters")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 456,
                "status": ["in_progress", "completed"],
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
    """Team member details in site selection response"""
    user_id: int
    details: UserDetail
    role: str
    can_edit: bool
    can_manage_team: bool
    created_at: str


class SiteSelectionListItemResponse(BaseModel):
    """Response model for a site selection list item"""
    id: int
    site_selection_uq_id: str
    org_id: int
    trial_id: str
    version_name: str
    status: str
    tags: List[str]
    notes: Optional[str] = None
    created_at: str
    updated_at: str
    
    # Optional trial info
    trial_info              : Optional[Dict[str, Any]] = None

    # Related counts
    sites_count             : int = 0
    
    # Team members
    team_members            : List[TeamMemberDetail] = Field(default_factory=list, description="Site selection team members")


async def get_site_selection_team_members(db: DBSession, site_selection_ids: List[int]) -> Dict[int, List[SiteSelectionTeamMember]]:
    """Get team members for site selections"""
    if not site_selection_ids:
        return {}
    
    # Query to get all team members for the site selections
    team_query = select(SiteSelectionTeamMember).where(
        SiteSelectionTeamMember.site_selection_id.in_(site_selection_ids)
    ).order_by(SiteSelectionTeamMember.created_at)
    
    result = await db.execute(team_query)
    team_members = result.scalars().all()
    
    # Group by site_selection_id
    site_selection_teams = {}
    for member in team_members:
        if member.site_selection_id not in site_selection_teams:
            site_selection_teams[member.site_selection_id] = []
        site_selection_teams[member.site_selection_id].append(member)
    
    # Ensure all site selection IDs have lists (even if empty)
    for site_selection_id in site_selection_ids:
        if site_selection_id not in site_selection_teams:
            site_selection_teams[site_selection_id] = []
    
    return site_selection_teams


async def handler(form: SiteSelectionListForm, db: DBSession):
    try:
        # Build base query with trial info
        query = select(MySiteSelection, SiteSelectionTrialInfo).outerjoin(
            SiteSelectionTrialInfo, MySiteSelection.id == SiteSelectionTrialInfo.site_selection_id
        )
        
        # Apply additional filters
        filters = []

        # Organization filter
        if form.org_id is not None:
            filters.append(MySiteSelection.org_id == form.org_id)

        # Status filter
        if form.status:
            try:
                status_enums = [SiteSelectionStatus(status) for status in form.status]
                filters.append(MySiteSelection.status.in_(status_enums))
            except ValueError as e:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Invalid status provided: {str(e)}",
                    data=None
                )

         # Trial ID filter
        if form.trial_id:
            filters.append(MySiteSelection.trial_id.ilike(f'%{form.trial_id.lower()}%'))

        # Tags filter (any tag matches) - case insensitive
        if form.tags:
            tag_conditions = []
            for tag in form.tags:
                # Use array_to_string and ILIKE for case-insensitive matching
                tag_conditions.append(
                    func.array_to_string(MySiteSelection.tags, ',').ilike(f'%{tag.lower()}%')
                )
            if tag_conditions:
                filters.append(or_(*tag_conditions))
        
        # Notes filter (search in notes field)
        if form.notes:
            filters.append(MySiteSelection.notes.ilike(f"%{form.notes}%"))

        # Apply all filters
        if filters:
            query = query.where(and_(*filters))

        # Get total count for pagination
        count_query = select(func.count()).select_from(query.subquery())
        total_result = await db.execute(count_query)
        total_site_selections = total_result.scalar() or 0

        # Apply sorting
        sort_by = form.pagination.sort_by
        sort_dir = form.pagination.sort_dir

        if sort_by == "trial_id":
            sort_column = MySiteSelection.trial_id
        elif sort_by == "version_name":
            sort_column = MySiteSelection.version_name
        elif sort_by == "status":
            sort_column = MySiteSelection.status
        elif sort_by == "org_id":
            sort_column = MySiteSelection.org_id
        elif sort_by == "created_at":
            sort_column = MySiteSelection.created_at
        elif sort_by == "updated_at":
            sort_column = MySiteSelection.updated_at
        else:
            sort_column = MySiteSelection.created_at  # Default sort by created_at

        if sort_dir.lower() == "desc":
            sort_column = desc(sort_column)
        
        query = query.order_by(sort_column)
        
        # Apply pagination
        page = form.pagination.page
        limit = form.pagination.limit
        query = query.offset(page * limit).limit(limit)
        
        # Execute query
        result = await db.execute(query)
        site_selections = result.all()

        if not site_selections:
            # Get pagination metadata for empty results
            pagination = get_pagination_dict(
                total_count=0,
                page=page,
                limit=limit
            )
            
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="No site selections found",
                data={
                    "site_selections": [],
                    "pagination": pagination
                }
            )

        # Get site selection IDs for counting related records
        site_selection_ids = [sf.id for sf, _ in site_selections]

        # Get counts for related sites
        sites_count_query = select(
            MySiteSelectionSites.site_selection_id,
            func.count(MySiteSelectionSites.id).label('sites_count')
        ).where(
            MySiteSelectionSites.site_selection_id.in_(site_selection_ids)
        ).group_by(MySiteSelectionSites.site_selection_id)

        sites_count_result = await db.execute(sites_count_query)
        sites_counts = {row.site_selection_id: row.sites_count for row in sites_count_result}

        # Get team members for all site selections
        site_selection_teams = await get_site_selection_team_members(db, site_selection_ids)
        
        # Collect all unique user IDs from all team members
        all_user_ids = set()
        for team_members in site_selection_teams.values():
            for member in team_members:
                all_user_ids.add(member.user_id)
        
        # Get user details for all team members at once
        user_details = await _get_user_details(db, list(all_user_ids))

        # Build response
        site_selection_responses = []
        for row in site_selections:
            site_selection = row[0]  # MySiteSelection object
            trial_info = row[1]  # SiteSelectionTrialInfo object (may be None)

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
            team_members = site_selection_teams.get(site_selection.id, [])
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

            site_selection_item = SiteSelectionListItemResponse(
                id=site_selection.id,
                site_selection_uq_id=site_selection.site_selection_uq_id,
                org_id=site_selection.org_id,
                trial_id=site_selection.trial_id,
                version_name=site_selection.version_name,
                status=site_selection.status.value,
                tags=site_selection.tags or [],
                notes=site_selection.notes,
                created_at=site_selection.created_at.isoformat(),
                updated_at=site_selection.updated_at.isoformat(),
                trial_info=trial_info_dict,
                sites_count=sites_counts.get(site_selection.id, 0),
                team_members=team_member_details
            )

            site_selection_responses.append(site_selection_item.model_dump())
        
        # Get pagination metadata
        pagination = get_pagination_dict(
            total_count=total_site_selections,
            page=page,
            limit=limit
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Site selections retrieved successfully",
            data={
                "site_selections": site_selection_responses,
                "pagination": pagination
            }
        )
        
    except Exception as e:
        logger.error(f"Error retrieving site selection list: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving site selection list: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    request = SiteSelectionListForm(
        org_id=1,
        status=["in_progress", "completed"],
        # trial_id="NCT04567890",
        # tags=["oncology"],
        pagination={
            "page": 0,
            "limit": 20,
            "sort_by": "updated_at",
            "sort_dir": "desc"
        }
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)