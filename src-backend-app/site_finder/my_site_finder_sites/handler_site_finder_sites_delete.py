import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, delete

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus

from common.sqlalchemy_models.site_finder.my_site_finder import MySiteFinder, MySiteFinderSites
from common.sqlalchemy_models.sites.site import KitsaSite, KitsaSiteNameLocation


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class DeleteSiteFinderSiteForm(BaseModel):
    """Request model for deleting a site finder site"""
    user_id                 : int = Field(..., description="ID of the user requesting the deletion")
    org_id                  : int = Field(..., description="Organization ID")
    site_finder_id          : int = Field(..., description="Site Finder ID")
    site_finder_site_id     : int = Field(..., description="Site Finder Site ID to delete")

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "site_finder_id": 789,
                "site_finder_site_id": 101
            }
        }
    }


async def handler(form: DeleteSiteFinderSiteForm, db: DBSession):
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
        
        # Find the site finder site by ID and site_finder_id, with site details for response
        site_finder_site_query = select(
            MySiteFinderSites,
            KitsaSiteNameLocation.name
        ).join(
            KitsaSite, MySiteFinderSites.site_id == KitsaSite.id
        ).join(
            KitsaSiteNameLocation, 
            KitsaSite.id == KitsaSiteNameLocation.site_id
        ).where(
            MySiteFinderSites.id == form.site_finder_site_id,
            MySiteFinderSites.site_finder_id == form.site_finder_id
        )
        
        site_finder_site_result = await db.execute(site_finder_site_query)
        site_result = site_finder_site_result.first()
        
        if not site_result:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site finder site not found or access denied",
                data=None
            )
        
        site_finder_site, site_name = site_result
        
        # Store site info for response
        site_status = site_finder_site.status.value if hasattr(site_finder_site.status, 'value') else str(site_finder_site.status)
        site_id = site_finder_site.site_id
            
        # Delete the site finder site directly without relying on cascade
        # This avoids issues with missing related tables
        delete_site_finder_site_stmt = delete(MySiteFinderSites).where(
            MySiteFinderSites.id == form.site_finder_site_id,
            MySiteFinderSites.site_finder_id == form.site_finder_id
        )
        
        await db.execute(delete_site_finder_site_stmt)
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Site '{site_name}' ({site_status}) removed from site finder successfully",
            data={
                "deleted_site_finder_site_id": form.site_finder_site_id,
                "deleted_site_id": site_id,
                "deleted_site_name": site_name,
                "deleted_site_status": site_status
            }
        )
        
    except Exception as e:
        logger.error(f"Error deleting site finder site: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error deleting site finder site: {str(e)}",
            data=None
        )

if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test deletion by site finder site ID
    request = DeleteSiteFinderSiteForm(
        user_id=1,
        org_id=1,
        site_finder_id=2,
        site_finder_site_id=1
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Delete site finder site result:", result)