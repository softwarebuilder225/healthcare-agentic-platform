import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, delete

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus

from common.sqlalchemy_models.site_selection.my_site_selection import MySiteSelection, SiteSelectionTrialInfo, MySiteSelectionSites
from common.sqlalchemy_models.sites.site import KitsaSite, KitsaSiteNameLocation


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class DeleteSiteSelectionSiteForm(BaseModel):
    """Request model for deleting a site selection site"""
    user_id                 : int = Field(..., description="ID of the user requesting the deletion")
    org_id                  : int = Field(..., description="Organization ID")
    site_selection_id       : int = Field(..., description="Site Selection ID")
    site_selection_site_id  : int = Field(..., description="Site Selection Site ID to delete")

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "site_selection_id": 789,
                "site_selection_site_id": 101
            }
        }
    }


async def handler(form: DeleteSiteSelectionSiteForm, db: DBSession):
    try:
        # First, verify the site selection exists and belongs to the organization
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

        # Find the site selection site by ID and site_selection_id, with site details for response
        site_selection_site_query = select(
            MySiteSelectionSites,
            KitsaSiteNameLocation.name
        ).join(
            KitsaSite, MySiteSelectionSites.site_id == KitsaSite.id
        ).join(
            KitsaSiteNameLocation, 
            KitsaSite.id == KitsaSiteNameLocation.site_id
        ).where(
            MySiteSelectionSites.id == form.site_selection_site_id,
            MySiteSelectionSites.site_selection_id == form.site_selection_id
        )

        site_selection_site_result = await db.execute(site_selection_site_query)
        site_result = site_selection_site_result.first()
        
        if not site_result: 
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site selection site not found or access denied",
                data=None
            )

        site_selection_site, site_name = site_result

        # Store site info for response
        site_status = site_selection_site.status.value if hasattr(site_selection_site.status, 'value') else str(site_selection_site.status)
        site_id = site_selection_site.site_id

        # Delete the site selection site directly without relying on cascade
        # This avoids issues with missing related tables
        delete_site_selection_site_stmt = delete(MySiteSelectionSites).where(
            MySiteSelectionSites.id == form.site_selection_site_id,
            MySiteSelectionSites.site_selection_id == form.site_selection_id
        )

        await db.execute(delete_site_selection_site_stmt)
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Site '{site_name}' ({site_status}) removed from site selection successfully",
            data={
                "deleted_site_selection_site_id": form.site_selection_site_id,
                "deleted_site_id": site_id,
                "deleted_site_name": site_name,
                "deleted_site_status": site_status
            }
        )
        
    except Exception as e:
        logger.error(f"Error deleting site selection site: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error deleting site selection site: {str(e)}",
            data=None
        )

if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler

    # Test deletion by site selection site ID
    request = DeleteSiteSelectionSiteForm(
        user_id=1,
        org_id=1,
        site_selection_id=2,
        site_selection_site_id=1
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Delete site selection site result:", result)