import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, or_, func

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus, PaginationRequest
from common.utils.pagination import get_pagination_dict

from common.sqlalchemy_models.sites.site import KitsaSite, KitsaSiteNameLocation
from common.sqlalchemy_models.sites.metrics import SiteStatistics


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class SearchSitesForm(BaseModel):
    """Request model for searching sites"""
    user_id: int = Field(..., description="ID of the user making the request")
    org_id: int = Field(..., description="Organization ID")
    
    # Search filters
    site_name: Optional[str] = Field(None, description="Filter by site name (partial match)")
    kitsa_id: Optional[str] = Field(None, description="Filter by Kitsa ID (partial match)")
    profile_id: Optional[str] = Field(None, description="Filter by Profile ID (partial match)")
    city: Optional[str] = Field(None, description="Filter by city (partial match)")
    state: Optional[str] = Field(None, description="Filter by state (partial match)")
    country: Optional[str] = Field(None, description="Filter by country (partial match)")
    zip: Optional[str] = Field(None, description="Filter by zip code (partial match)")
    is_verified: Optional[bool] = Field(None, description="Filter by verification status")
    is_ehr_connected: Optional[bool] = Field(None, description="Filter by EHR connection status")
    is_parent: Optional[bool] = Field(None, description="Filter by parent status")
    
    # Pagination
    pagination: PaginationRequest = Field(default_factory=PaginationRequest, description="Pagination parameters")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "site_name": "Clinical",
                "city": "Boston",
                "is_verified": True,
                "pagination": {
                    "page": 0,
                    "limit": 50,
                    "sort_by": "site_name",
                    "sort_dir": "asc"
                }
            }
        }
    }


class SiteSearchResponse(BaseModel):
    """Response model for a single site in search results"""
    site_id: int
    kitsa_id: str
    profile_id: str
    site_name: str
    city: Optional[str] = None
    state: Optional[str] = None
    zip: Optional[str] = None
    country: Optional[str] = None
    is_verified: bool
    is_ehr_connected: bool
    is_parent: bool
    active_trials_count: int = 0
    total_trials_count: int = 0


class SiteSearchListResponse(BaseModel):
    """Response model for site search results"""
    sites: List[SiteSearchResponse]
    pagination: dict


async def handler(form: SearchSitesForm, db: DBSession):
    try:
        # Build the base query joining KitsaSite with KitsaSiteNameLocation and SiteStatistics
        query = select(
            KitsaSite.id,
            KitsaSite.kitsa_id,
            KitsaSite.profile_id,
            KitsaSite.is_verified,
            KitsaSite.is_ehr_connected,
            KitsaSite.is_parent,
            KitsaSiteNameLocation.name,
            KitsaSiteNameLocation.city,
            KitsaSiteNameLocation.state,
            KitsaSiteNameLocation.zip,
            KitsaSiteNameLocation.country,
            SiteStatistics.active_trials_count,
            SiteStatistics.total_trials_count
        ).join(
            KitsaSiteNameLocation,
            KitsaSite.id == KitsaSiteNameLocation.site_id
        ).outerjoin(
            SiteStatistics,
            KitsaSite.id == SiteStatistics.site_id
        ).where(
            KitsaSite.is_active == True
        )
        
        # Apply filters
        if form.site_name:
            query = query.where(
                KitsaSiteNameLocation.name.ilike(f"%{form.site_name}%")
            )
        
        if form.kitsa_id:
            query = query.where(
                KitsaSite.kitsa_id.ilike(f"%{form.kitsa_id}%")
            )
        
        if form.profile_id:
            query = query.where(
                KitsaSite.profile_id.ilike(f"%{form.profile_id}%")
            )
        
        if form.city:
            query = query.where(
                KitsaSiteNameLocation.city.ilike(f"%{form.city}%")
            )
        
        if form.state:
            query = query.where(
                KitsaSiteNameLocation.state.ilike(f"%{form.state}%")
            )
        
        if form.country:
            query = query.where(
                KitsaSiteNameLocation.country.ilike(f"%{form.country}%")
            )
        
        if form.zip:
            query = query.where(
                KitsaSiteNameLocation.zip.ilike(f"%{form.zip}%")
            )
        
        if form.is_verified is not None:
            query = query.where(KitsaSite.is_verified == form.is_verified)
        
        if form.is_ehr_connected is not None:
            query = query.where(KitsaSite.is_ehr_connected == form.is_ehr_connected)
        
        if form.is_parent is not None:
            query = query.where(KitsaSite.is_parent == form.is_parent)
        
        # Get total count before pagination
        count_query = select(func.count()).select_from(query.subquery())
        count_result = await db.execute(count_query)
        total_count = count_result.scalar()
        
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
        elif sort_by == "kitsa_id":
            sort_column = KitsaSite.kitsa_id
        elif sort_by == "profile_id":
            sort_column = KitsaSite.profile_id
        else:
            sort_column = KitsaSiteNameLocation.name  # Default sort by name
        
        if sort_dir.lower() == "desc":
            from sqlalchemy import desc
            sort_column = desc(sort_column)
        
        query = query.order_by(sort_column)
        
        # Apply pagination
        page = form.pagination.page
        limit = form.pagination.limit
        query = query.offset(page * limit).limit(limit)
        
        # Execute query
        result = await db.execute(query)
        sites_data = result.all()
        
        # Format response
        sites = []
        for site_data in sites_data:
            site = SiteSearchResponse(
                site_id=site_data.id,
                kitsa_id=site_data.kitsa_id,
                profile_id=site_data.profile_id,
                site_name=site_data.name,
                city=site_data.city,
                state=site_data.state,
                zip=site_data.zip,
                country=site_data.country,
                is_verified=site_data.is_verified or False,
                is_ehr_connected=site_data.is_ehr_connected or False,
                is_parent=site_data.is_parent or False,
                active_trials_count=site_data.active_trials_count or 0,
                total_trials_count=site_data.total_trials_count or 0
            )
            sites.append(site)
        
        # Get pagination metadata
        pagination = get_pagination_dict(
            total_count=total_count,
            page=page,
            limit=limit
        )
        
        response = SiteSearchListResponse(
            sites=sites,
            pagination=pagination
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Found {total_count} site(s) matching the criteria",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error searching sites: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error searching sites: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler

    # Test searching sites
    request = SearchSitesForm(
        user_id=19,
        org_id=1,
        site_name="Adult",
        pagination={
            "page": 0,
            "limit": 10,
            "sort_by": "site_name",
            "sort_dir": "asc"
        }
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Search sites result:", result)
