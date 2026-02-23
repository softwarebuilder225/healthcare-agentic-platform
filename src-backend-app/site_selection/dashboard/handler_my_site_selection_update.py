import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus

from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import MySiteSelection, SiteSelectionTrialInfo, MySiteSelectionSites
from common.sqlalchemy_models.my_trials.site_selection.enum import SiteSelectionStatus, SiteStatus


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class UpdateSiteSelectionForm(BaseModel):
    """Request model for updating a site selection"""
    site_selection_id   : Optional[int] = Field(None, description="Site Selection ID to update")
    org_id              : Optional[int] = Field(None, description="Organization ID")
    tags                : Optional[List[str]] = Field(None, description="Tags to update")
    status              : Optional[str] = Field(None, description="Site Selection status to update")
    notes               : Optional[str] = Field(None, description="Notes to update")

    model_config = {
        "json_schema_extra": {
            "example": {
                "site_selection_id": 1,
                "tags": ["oncology", "phase-3", "updated"],
                "status": "in_progress",
                "notes": "Updated site selection with new requirements"
            }
        }
    }


async def handler(form: UpdateSiteSelectionForm, db: DBSession):
    try:
        # Find the site selection by ID and org_id
        query = select(MySiteSelection).where(
            MySiteSelection.id == form.site_selection_id,
            MySiteSelection.org_id == form.org_id
        )
        
        result = await db.execute(query)
        site_selection = result.scalar_one_or_none()

        if not site_selection:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site selection not found or access denied",
                data=None
            )
        
        # Update tags if provided
        if form.tags is not None:
            # Convert tags to set to remove duplicates, then back to list
            site_selection.tags = list(set(form.tags))
        
        # Update status if provided
        if form.status is not None:
            site_selection.status = form.status

        # Update notes if provided
        if form.notes is not None:
            site_selection.notes = form.notes

        # Commit changes
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Site selection updated successfully.",
            data=None
        )
        
    except Exception as e:
        logger.error(f"Error updating site selection: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating site selection: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler

    request = UpdateSiteSelectionForm(
        org_id=1,
        site_selection_id=1,
        tags=["oncology", "phase-3"],
        status="in_progress",
        notes="Updated site selection with additional requirements"
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)