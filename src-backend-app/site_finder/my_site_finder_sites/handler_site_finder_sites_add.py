import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus

from common.sqlalchemy_models.site_finder.my_site_finder import MySiteFinder, MySiteFinderSites
from common.sqlalchemy_models.site_finder.enum import SiteStatus

from common.sqlalchemy_models.sites.site import KitsaSite, KitsaSiteNameLocation


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class AddSiteToSiteFinderForm(BaseModel):
    """Request model for adding a site to a site finder"""
    user_id                 : int = Field(..., description="ID of the user making the request")
    org_id                  : int = Field(..., description="Organization ID")
    site_finder_id          : int = Field(..., description="Site Finder ID")
    site_id                 : int = Field(..., description="Site ID to add")
    status                  : Optional[str] = Field("active", description="Initial status for the site")
    tags                    : Optional[List[str]] = Field(None, description="Tags for the site")
    notes                   : Optional[str] = Field(None, description="Notes for the site")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "site_finder_id": 789,
                "site_id": 4082,
                "status": "active",
                "tags": ["oncology", "phase-3"],
                "notes": "Potential site for enrollment"
            }
        }
    }


class AddedSiteResponse(BaseModel):
    """Response model for added site"""
    id: int
    site_finder_id: int
    site_id: int
    status: str
    tags: List[str]
    notes: Optional[str] = None
    created_at: str
    updated_at: str
    
    # Site details
    site_name: str
    site_profile_id: str


async def handler(form: AddSiteToSiteFinderForm, db: DBSession):
    try:
        # First, verify the site finder exists and belongs to the organization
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
        
        # Verify the site exists and get site details
        site_query = select(
            KitsaSite,
            KitsaSiteNameLocation.name
        ).join(
            KitsaSiteNameLocation, 
            KitsaSite.id == KitsaSiteNameLocation.site_id
        ).where(
            KitsaSite.id == form.site_id
        )
        
        site_result = await db.execute(site_query)
        site_data = site_result.first()
        
        if not site_data:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site not found",
                data=None
            )
        
        site, site_name = site_data
        
        # Check if the site is already added to this site finder
        existing_site_query = select(MySiteFinderSites).where(
            MySiteFinderSites.site_finder_id == form.site_finder_id,
            MySiteFinderSites.site_id == form.site_id
        )
        
        existing_site_result = await db.execute(existing_site_query)
        existing_site = existing_site_result.scalar_one_or_none()
        
        if existing_site:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Site '{site_name}' is already added to this site finder",
                data=None
            )
        
        # Validate status if provided
        status_enum = SiteStatus.ACTIVE  # Default status
        if form.status:
            try:
                status_enum = SiteStatus(form.status)
            except ValueError:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Invalid status provided: {form.status}",
                    data=None
                )
        
        # Remove duplicate tags if provided
        unique_tags = list(set(form.tags)) if form.tags else []
        
        # Create new site finder site record
        new_site_finder_site = MySiteFinderSites(
            site_finder_id=form.site_finder_id,
            site_id=form.site_id,
            status=status_enum,
            tags=unique_tags,
            notes=form.notes
        )
        
        db.add(new_site_finder_site)
        await db.flush()  # Flush to get the ID
        
        # Commit all changes
        await db.commit()
        
        # Prepare response
        response = AddedSiteResponse(
            id=new_site_finder_site.id,
            site_finder_id=new_site_finder_site.site_finder_id,
            site_id=new_site_finder_site.site_id,
            status=new_site_finder_site.status.value,
            tags=new_site_finder_site.tags or [],
            notes=new_site_finder_site.notes,
            created_at=new_site_finder_site.created_at.isoformat(),
            updated_at=new_site_finder_site.updated_at.isoformat(),
            site_name=site_name,
            site_profile_id=site.profile_id
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Site '{site_name}' added to site finder successfully",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error adding site to site finder: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error adding site to site finder: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test adding site to site finder
    request = AddSiteToSiteFinderForm(
        user_id=1,
        org_id=1,
        site_finder_id=2,
        site_id=3197,
        status="active",
        tags=["oncology", "phase-3"],
        notes="Potential site for enrollment"
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Add site to site finder result:", result)