import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, func, and_, or_, desc
from sqlalchemy.orm import joinedload, selectinload

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus, PaginationRequest
from common.utils.pagination import get_pagination_dict

from common.sqlalchemy_models.site_finder.my_site_finder import MySiteFinder, MySiteFinderSites
from common.sqlalchemy_models.site_finder.enum import SiteStatus

from common.sqlalchemy_models.sites.site import KitsaSite, KitsaSiteNameLocation
from common.sqlalchemy_models.sites.metrics import SiteStatistics


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class SiteFinderSitesListForm(BaseModel):
    """Request model for retrieving sites for a site finder"""
    user_id         : int                           = Field(..., description="User ID")
    org_id          : int                           = Field(..., description="Organization ID")
    site_finder_id  : int                           = Field(..., description="Site Finder ID")
    status          : Optional[List[str]]           = Field(None, description="List of site statuses to filter by")
    tags            : Optional[List[str]]           = Field(None, description="List of tags to filter by")
    notes           : Optional[str]                 = Field(None, description="Search notes field")
    city            : Optional[str]                 = Field(None, description="Filter by city")
    state           : Optional[str]                 = Field(None, description="Filter by state")
    country         : Optional[str]                 = Field(None, description="Filter by country")
    conditions      : Optional[List[str]]           = Field(None, description="Filter by medical conditions")
    sponsors        : Optional[List[str]]           = Field(None, description="Filter by sponsors")
    facility_name   : Optional[str]                 = Field(None, description="Filter by facility name")
    pagination      : PaginationRequest             = Field(default_factory=PaginationRequest, description="Pagination parameters")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "site_finder_id": 789,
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


class SiteResponse(BaseModel):
    """Response model for site details"""
    id: int
    name: str
    profile_id: str
    location: SiteLocationResponse
    statistics: SiteStatisticsResponse


class SiteFinderSiteResponse(BaseModel):
    """Response model for site finder site item"""
    id: int
    site_id: int
    site: SiteResponse
    tags: List[str]
    notes: Optional[str] = None
    created_at: str
    updated_at: str


async def handler(form: SiteFinderSitesListForm, db: DBSession):
    try:
        # First verify site finder exists and belongs to organization
        site_finder_query = select(MySiteFinder).where(
            MySiteFinder.id == form.site_finder_id,
            MySiteFinder.org_id == form.org_id
        )
        site_finder_result = await db.execute(site_finder_query)
        site_finder = site_finder_result.scalar_one_or_none()
        
        if not site_finder:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site finder not found or access denied",
                data=None
            )
        
        # Build base query for site finder sites with joins
        query = select(
            MySiteFinderSites,
            KitsaSite,
            KitsaSiteNameLocation,
            SiteStatistics
        ).join(
            KitsaSite, MySiteFinderSites.site_id == KitsaSite.id
        ).join(
            KitsaSiteNameLocation, KitsaSite.id == KitsaSiteNameLocation.site_id
        ).outerjoin(
            SiteStatistics, KitsaSite.id == SiteStatistics.site_id
        ).where(
            MySiteFinderSites.site_finder_id == form.site_finder_id
        )
        
        # Apply additional filters
        filters = []
        
        # Status filter
        if form.status:
            try:
                status_enums = [SiteStatus(status) for status in form.status]
                filters.append(MySiteFinderSites.status.in_(status_enums))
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
                    func.array_to_string(MySiteFinderSites.tags, ',').ilike(f'%{tag.lower()}%')
                )
            if tag_conditions:
                filters.append(or_(*tag_conditions))
        
        # Search query filter (search in notes)
        if form.notes:
            filters.append(
                MySiteFinderSites.notes.ilike(f"%{form.notes}%")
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


         # Get total count for pagination
        count_query = select(func.count()).select_from(query.subquery())
        total_result = await db.execute(count_query)
        total_sites = total_result.scalar() or 0
        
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
            sort_column = MySiteFinderSites.status
        elif sort_by == "created_at":
            sort_column = MySiteFinderSites.created_at
        elif sort_by == "updated_at":
            sort_column = MySiteFinderSites.updated_at
        else:
            sort_column = MySiteFinderSites.created_at  # Default sort by created_at
        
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
            site_finder_site, kitsa_site, site_location, site_statistics = row
            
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
            site_response = SiteResponse(
                id=kitsa_site.id,
                name=site_location.name,
                profile_id=kitsa_site.profile_id,
                location=location_response,
                statistics=statistics_response
            )
            
            # Build site finder site response
            site_finder_site_response = SiteFinderSiteResponse(
                id=site_finder_site.id,
                site_id=site_finder_site.site_id,
                site=site_response,
                tags=site_finder_site.tags or [],
                notes=site_finder_site.notes,
                created_at=site_finder_site.created_at.isoformat(),
                updated_at=site_finder_site.updated_at.isoformat()
            )
            
            site_responses.append(site_finder_site_response.model_dump())
        
        # Get pagination metadata
        pagination = get_pagination_dict(
            total_count=total_sites,
            page=page,
            limit=limit
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Sites retrieved successfully",
            data={
                "sites": site_responses,
                "filters": {},  # Can be enhanced to return applied filters
                "pagination": pagination
            }
        )
        
    except Exception as e:
        logger.error(f"Error retrieving site finder sites: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving site finder sites: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test handler
    request = SiteFinderSitesListForm(
        user_id=1,
        org_id=1,
        site_finder_id=2,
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
    print("Site finder sites result:", result)