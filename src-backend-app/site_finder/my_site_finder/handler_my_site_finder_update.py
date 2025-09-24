import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus

from common.sqlalchemy_models.site_finder.my_site_finder import MySiteFinder, SiteFinderTrialInfo, MySiteFinderSites
from common.sqlalchemy_models.site_finder.enum import SiteFinderStatus, SiteStatus


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class UpdateSiteFinderForm(BaseModel):
    """Request model for updating a site finder"""
    site_finder_id  : Optional[int] = Field(None, description="Site Finder ID to update")
    org_id          : Optional[int] = Field(None, description="Organization ID")
    tags            : Optional[List[str]] = Field(None, description="Tags to update")
    status          : Optional[str] = Field(None, description="Site Finder status to update")
    notes           : Optional[str] = Field(None, description="Notes to update")

    model_config = {
        "json_schema_extra": {
            "example": {
                "site_finder_id": 1,
                "tags": ["oncology", "phase-3", "updated"],
                "status": "in_progress",
                "notes": "Updated site finder with new requirements"
            }
        }
    }


async def handler(form: UpdateSiteFinderForm, db: DBSession):
    try:
        # Find the site finder by ID and org_id
        query = select(MySiteFinder).where(
            MySiteFinder.id == form.site_finder_id,
            MySiteFinder.org_id == form.org_id
        )
        
        result = await db.execute(query)
        site_finder = result.scalar_one_or_none()
        
        if not site_finder:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site finder not found or access denied",
                data=None
            )
        
        # Update tags if provided
        if form.tags is not None:
            # Convert tags to set to remove duplicates, then back to list
            site_finder.tags = list(set(form.tags))
        
        # Update status if provided
        if form.status is not None:
            site_finder.status = form.status
        
        # Update notes if provided
        if form.notes is not None:
            site_finder.notes = form.notes
        
        # Commit changes
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Site finder updated successfully.",
            data=None
        )
        
    except Exception as e:
        logger.error(f"Error updating site finder: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating site finder: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    request = UpdateSiteFinderForm(
        org_id=1,
        site_finder_id=2,
        tags=["oncology", "phase-3"],
        status="in_progress",
        notes="Updated site finder with additional requirements"
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)