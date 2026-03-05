import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, func, and_, or_, desc, case
from sqlalchemy.orm import joinedload, selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from common.models.api_models import StandardResponse, ResponseStatus, PaginationRequest
from common.utils.pagination import get_pagination_dict
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker

from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import MySiteSelection, SiteSelectionTrialInfo, MySiteSelectionSites
from common.sqlalchemy_models.my_trials.site_selection.enum import SiteSelectionStatus, SiteStatus

from common.sqlalchemy_models.sites.site import KitsaSite, KitsaSiteNameLocation, OrganizationSiteAssociation
from common.sqlalchemy_models.sites.metrics import SiteStatistics
from common.sqlalchemy_models.user.org import Organization


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

class SiteSelectionSitesListForm(BaseModel):
    """Request model for retrieving sites for a site selection"""
    user_id                 : int                           = Field(..., description="User ID")
    org_id                  : int                           = Field(..., description="Organization ID")
    trial_id                : int                           = Field(..., description="Trial ID (for permission check)")
    module_id               : int                           = Field(..., description="Site Selection module ID (for permission check)")
    is_kitsa_admin          : bool                          = Field(False, description="Whether the user is a Kitsa admin")
    site_selection_id       : int                           = Field(..., description="Site Selection ID")
    status                  : Optional[List[str]]           = Field(None, description="List of site statuses to filter by")
    tags                    : Optional[List[str]]           = Field(None, description="List of tags to filter by")
    notes                   : Optional[str]                 = Field(None, description="Search notes field")
    city                    : Optional[str]                 = Field(None, description="Filter by city")
    state                   : Optional[str]                 = Field(None, description="Filter by state")
    country                 : Optional[str]                 = Field(None, description="Filter by country")
    conditions              : Optional[List[str]]           = Field(None, description="Filter by medical conditions")
    sponsors                : Optional[List[str]]           = Field(None, description="Filter by sponsors")
    facility_name           : Optional[str]                 = Field(None, description="Filter by facility name")
    pagination              : PaginationRequest             = Field(default_factory=PaginationRequest, description="Pagination parameters")

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "site_selection_id": 789,
                "status": ["active"],
                "tags": ["oncology"],
                "notes": "research center",
                "city": "New York",
                "state": "New York",
                "country": "United States",
                "conditions": ["Breast Cancer", "Lung Cancer"],
                "sponsors": ["Pfizer", "Johnson & Johnson"],
                "facility_name": "Memorial Hospital",
                "pagination": {
                    "page": 0,
                    "limit": 20,
                    "sort_by": "created_at",
                    "sort_dir": "desc"
                }
            }
        }
    }


class SiteLocationResponse(BaseModel):
    """Response model for site location"""
    name: str
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    zip: Optional[str] = None
    country: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class SiteStatisticsResponse(BaseModel):
    """Response model for site statistics"""
    recruiting_trials_count: int = 0
    total_trials_count: int = 0
    unique_sponsors_count: int = 0
    unique_conditions_count: int = 0
    conditions: List[str] = []
    sponsors: List[str] = []


class OrganizationResponse(BaseModel):
    """Response model for organization info"""
    org_id: int
    org_uq_id: str
    org_name: str
    org_type: Optional[str] = None
    profile_id: Optional[str] = None


class SiteResponse(BaseModel):
    """Response model for site details"""
    id: int
    name: str
    kitsa_id: str
    profile_id: str
    location: SiteLocationResponse
    statistics: SiteStatisticsResponse
    organizations: List[OrganizationResponse] = []


class SiteSelectionSiteResponse(BaseModel):
    """Response model for site selection site item"""
    id: int
    site_id: int
    site: SiteResponse
    status: Optional[str] = None
    tags: List[str]
    notes: Optional[str] = None
    created_at: str
    updated_at: str


class SiteSelectionStatisticsResponse(BaseModel):
    """Response model for site selection statistics"""
    total_sites: int = 0
    inprogress_sites: int = 0
    qualified_sites: int = 0
    disqualified_sites: int = 0
    shortlisted_sites: int = 0
    archived_sites: int = 0


async def handler(form: SiteSelectionSitesListForm, db: AsyncSession):
    try:
        # ── Permission check ─────────────────────────────────────────────
        if not form.is_kitsa_admin:
            checker = PermissionChecker(db)
            has_access, _ = await checker.check_module_access(
                user_id=form.user_id,
                org_id=form.org_id,
                trial_id=form.trial_id,
                module_id=form.module_id,
                required_level=AccessLevel.VIEW,
            )
            if not has_access:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="Access denied: insufficient permissions to view sites",
                    data=None,
                )

        # First verify site selection exists and belongs to organization
        site_selection_query = select(MySiteSelection).where(
            MySiteSelection.id == form.site_selection_id,
            MySiteSelection.org_id == form.org_id
        )
        site_selection_result = await db.execute(site_selection_query)
        site_selection = site_selection_result.scalar_one_or_none()

        if not site_selection:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site selection not found or access denied",
                data=None
            )
        
        # Build base query for site selection sites with joins
        query = select(
            MySiteSelectionSites,
            KitsaSite,
            KitsaSiteNameLocation,
            SiteStatistics
        ).join(
            KitsaSite, MySiteSelectionSites.site_id == KitsaSite.id
        ).join(
            KitsaSiteNameLocation, KitsaSite.id == KitsaSiteNameLocation.site_id
        ).outerjoin(
            SiteStatistics, KitsaSite.id == SiteStatistics.site_id
        ).where(
            MySiteSelectionSites.site_selection_id == form.site_selection_id
        )

        # Eager-load organization associations to avoid N+1 queries
        query = query.options(
            selectinload(KitsaSite.organization_associations).selectinload(OrganizationSiteAssociation.organization)
        )
        
        # Apply additional filters
        filters = []
        
        # Status filter
        if form.status:
            try:
                status_enums = [SiteStatus(status) for status in form.status]
                filters.append(MySiteSelectionSites.status.in_(status_enums))
            except ValueError as e:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Invalid status provided: {str(e)}",
                    data=None
                )
        
        # Tags filter (any tag matches) - case insensitive
        if form.tags:
            tag_conditions = []
            for tag in form.tags:
                tag_conditions.append(
                    func.array_to_string(MySiteSelectionSites.tags, ',').ilike(f'%{tag.lower()}%')
                )
            if tag_conditions:
                filters.append(or_(*tag_conditions))
        
        # Search query filter (search in notes)
        if form.notes:
            filters.append(
                MySiteSelectionSites.notes.ilike(f"%{form.notes}%")
            )
        
        # Location filters
        if form.city:
            filters.append(KitsaSiteNameLocation.city.ilike(f"%{form.city}%"))
        
        if form.state:
            filters.append(KitsaSiteNameLocation.state.ilike(f"%{form.state}%"))
        
        if form.country:
            filters.append(KitsaSiteNameLocation.country.ilike(f"%{form.country}%"))

        # Facility name filter (search in site name)
        if form.facility_name:
            filters.append(KitsaSiteNameLocation.name.ilike(f"%{form.facility_name}%"))

        # Conditions filter (search in site statistics conditions)
        if form.conditions:
            condition_conditions = []
            for condition in form.conditions:
                # Use array_to_string and ILIKE for case-insensitive matching
                condition_conditions.append(
                    func.array_to_string(SiteStatistics.all_conditions, ',').ilike(f'%{condition.lower()}%')
                )
            if condition_conditions:
                filters.append(or_(*condition_conditions))

        # Sponsors filter (search in site statistics sponsors)
        if form.sponsors:
            sponsor_conditions = []
            for sponsor in form.sponsors:
                # Use array_to_string and ILIKE for case-insensitive matching
                sponsor_conditions.append(
                    func.array_to_string(SiteStatistics.all_sponsors, ',').ilike(f'%{sponsor.lower()}%')
                )
            if sponsor_conditions:
                filters.append(or_(*sponsor_conditions))
        
        # Apply all filters
        if filters:
            query = query.where(and_(*filters))

        # Get total count and statistics for all sites in site selection (before pagination)
        stats_subquery = query.subquery()
        
        stats_query = select(
            func.count(func.distinct(stats_subquery.c.id)).label('total_sites'),
            func.count(func.distinct(
                case(
                    (stats_subquery.c.status == SiteStatus.IN_PROGRESS, stats_subquery.c.id),
                    else_=None
                )
            )).label('inprogress_sites'),
            func.count(func.distinct(
                case(
                    (stats_subquery.c.status == SiteStatus.QUALIFIED, stats_subquery.c.id),
                    else_=None
                )
            )).label('qualified_sites'),
            func.count(func.distinct(
                case(
                    (stats_subquery.c.status == SiteStatus.DISQUALIFIED, stats_subquery.c.id),
                    else_=None
                )
            )).label('disqualified_sites'),
            func.count(func.distinct(
                case(
                    (stats_subquery.c.status == SiteStatus.SHORTLISTED, stats_subquery.c.id),
                    else_=None
                )
            )).label('shortlisted_sites'),
            func.count(func.distinct(
                case(
                    (stats_subquery.c.status == SiteStatus.ARCHIVED, stats_subquery.c.id),
                    else_=None
                )
            )).label('archived_sites')
        )
        
        stats_result = await db.execute(stats_query)
        stats_row = stats_result.first()
        
        # Build statistics response
        total_sites = stats_row.total_sites or 0
        selection_statistics = SiteSelectionStatisticsResponse(
            total_sites=total_sites,
            inprogress_sites=stats_row.inprogress_sites or 0,
            qualified_sites=stats_row.qualified_sites or 0,
            disqualified_sites=stats_row.disqualified_sites or 0,
            shortlisted_sites=stats_row.shortlisted_sites or 0,
            archived_sites=stats_row.archived_sites or 0
        )
        
        # Apply sorting
        sort_by = form.pagination.sort_by
        sort_dir = form.pagination.sort_dir
        
        if sort_by == "site_name":
            sort_column = KitsaSiteNameLocation.name
        elif sort_by == "city":
            sort_column = KitsaSiteNameLocation.city
        elif sort_by == "state":
            sort_column = KitsaSiteNameLocation.state
        elif sort_by == "country":
            sort_column = KitsaSiteNameLocation.country
        elif sort_by == "status":
            sort_column = MySiteSelectionSites.status
        elif sort_by == "created_at":
            sort_column = MySiteSelectionSites.created_at
        elif sort_by == "updated_at":
            sort_column = MySiteSelectionSites.updated_at
        else:
            sort_column = MySiteSelectionSites.created_at  # Default sort by created_at

        if sort_dir.lower() == "desc":
            sort_column = desc(sort_column)
        
        query = query.order_by(sort_column)
        
        # Apply pagination
        page = form.pagination.page
        limit = form.pagination.limit
        query = query.offset(page * limit).limit(limit)
        
        # Execute query
        result = await db.execute(query)
        site_rows = result.all()
        
        # Build response
        site_responses = []
        for row in site_rows:
            site_selection_site, kitsa_site, site_location, site_statistics = row

            # Build location response
            location_response = SiteLocationResponse(
                name=site_location.name,
                address=site_location.address,
                city=site_location.city,
                state=site_location.state,
                zip=site_location.zip,
                country=site_location.country,
                latitude=float(site_location.latitude) if site_location.latitude else None,
                longitude=float(site_location.longitude) if site_location.longitude else None
            )
            
            # Build statistics response
            statistics_response = SiteStatisticsResponse()
            if site_statistics:
                statistics_response = SiteStatisticsResponse(
                    recruiting_trials_count=site_statistics.recruiting_trials_count or 0,
                    total_trials_count=site_statistics.total_trials_count or 0,
                    unique_sponsors_count=site_statistics.unique_sponsors_count or 0,
                    unique_conditions_count=site_statistics.unique_conditions_count or 0,
                    conditions=site_statistics.all_conditions or [],
                    sponsors=site_statistics.all_sponsors or []
                )
            
            # Build site response
            organizations: List[OrganizationResponse] = []
            if getattr(kitsa_site, "organization_associations", None):
                for assoc in kitsa_site.organization_associations:
                    org = getattr(assoc, "organization", None)
                    if not org:
                        continue

                    org_type_value = None
                    if getattr(org, "org_type", None) is not None:
                        org_type_value = getattr(org.org_type, "value", None) or str(org.org_type)

                    organizations.append(
                        OrganizationResponse(
                            org_id=org.id,
                            org_uq_id=org.org_uq_id,
                            org_name=org.name,
                            org_type=org_type_value,
                            profile_id=getattr(org, "profile_id", None),
                        )
                    )

            site_response = SiteResponse(
                id=kitsa_site.id,
                name=site_location.name,
                kitsa_id=kitsa_site.kitsa_id,
                profile_id=kitsa_site.profile_id,
                location=location_response,
                statistics=statistics_response,
                organizations=organizations,
            )

            # Build site selection site response with status
            site_selection_site_response = SiteSelectionSiteResponse(
                id=site_selection_site.id,
                site_id=site_selection_site.site_id,
                site=site_response,
                status=site_selection_site.status.value if site_selection_site.status else None,
                tags=site_selection_site.tags or [],
                notes=site_selection_site.notes,
                created_at=site_selection_site.created_at.isoformat(),
                updated_at=site_selection_site.updated_at.isoformat()
            )

            site_responses.append(site_selection_site_response.model_dump())

        # Get pagination metadata
        pagination = get_pagination_dict(
            total_count=selection_statistics.total_sites,
            page=page,
            limit=limit
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Sites retrieved successfully",
            data={
                "sites": site_responses,
                "filters": {},  # Can be enhanced to return applied filters
                "statistics": selection_statistics.model_dump(),
                "pagination": pagination
            }
        )
        
    except Exception as e:
        logger.error(f"Error retrieving site selection sites: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving site selection sites: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test handler
    request = SiteSelectionSitesListForm(
        user_id=19,
        org_id=1,
        site_selection_id=2,
        # status=["active"],
        # city="New York",
        pagination={
            "page": 0,
            "limit": 10,
            "sort_by": "created_at",
            "sort_dir": "desc"
        }
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Site selection sites result:", result)