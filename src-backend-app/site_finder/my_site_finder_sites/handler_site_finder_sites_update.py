import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus

from common.sqlalchemy_models.site_finder.my_site_finder import MySiteFinder, MySiteFinderSites
from common.sqlalchemy_models.site_finder.enum import SiteStatus


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class UpdateSiteFinderSiteForm(BaseModel):
    """Request model for updating a site finder site"""
    site_finder_id      : int = Field(..., description="Site Finder ID")
    site_finder_site_id : int = Field(..., description="Site Finder Site ID to update")
    org_id              : Optional[int] = Field(None, description="Organization ID")
    user_id             : Optional[int] = Field(None, description="User ID of the requester")
    tags                : Optional[List[str]] = Field(None, description="Tags to update")
    status              : Optional[str] = Field(None, description="Site status to update")
    notes               : Optional[str] = Field(None, description="Notes to update")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "user_id": 1,
                "site_finder_id": 789,
                "site_finder_site_id": 101,
                "tags": ["oncology", "phase-3", "updated"],
                "status": "active",
                "notes": "Updated site with new requirements"
            }
        }
    }


async def handler(form: UpdateSiteFinderSiteForm, db: DBSession):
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
        
        # Find the site finder site by ID and site_finder_id
        site_finder_site_query = select(MySiteFinderSites).where(
            MySiteFinderSites.id == form.site_finder_site_id,
            MySiteFinderSites.site_finder_id == form.site_finder_id
        )
        
        site_finder_site_result = await db.execute(site_finder_site_query)
        site_finder_site = site_finder_site_result.scalar_one_or_none()
        
        if not site_finder_site:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site finder site not found or access denied",
                data=None
            )
        
        # Update tags if provided
        if form.tags is not None:
            # Convert tags to set to remove duplicates, then back to list
            site_finder_site.tags = list(set(form.tags))
        
        # Update status if provided
        if form.status is not None:
            try:
                # Validate status enum
                status_enum = SiteStatus(form.status)
                site_finder_site.status = status_enum
            except ValueError:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Invalid status provided: {form.status}",
                    data=None
                )
        
        # Update notes if provided
        if form.notes is not None:
            site_finder_site.notes = form.notes
        
        # Commit changes
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Site finder site updated successfully.",
            data=None
        )
        
    except Exception as e:
        logger.error(f"Error updating site finder site: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating site finder site: {str(e)}",
            data=None
        )

if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test update by site finder site ID
    request = UpdateSiteFinderSiteForm(
        org_id=1,
        user_id=1,
        site_finder_id=2,
        site_finder_site_id=1,
        tags=["oncology", "phase-3", "updated"],
        status="active",
        notes="Updated site with additional requirements"
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Update site finder site result:", result)