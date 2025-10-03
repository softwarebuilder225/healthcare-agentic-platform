import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, delete

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus

from common.sqlalchemy_models.site_selection.my_site_selection import (
    MySiteSelectionSites,
    SiteSelectionActivity
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class DeleteSiteSelectionActivityForm(BaseModel):
    """Request model for deleting a site selection activity"""
    
    site_selection_site_id      : int = Field(..., description="Site Selection Site ID")
    activity_id                 : int = Field(..., description="Activity ID to delete")

    user_id                     : Optional[int] = Field(None, description="ID of the user requesting the deletion")
    org_id                      : Optional[int] = Field(None, description="Organization ID")

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "site_selection_site_id": 789,
                "activity_id": 101
            }
        }
    }


async def handler(form: DeleteSiteSelectionActivityForm, db: DBSession = None):
    try:
        # Verify the site selection site exists
        site_query = select(MySiteSelectionSites).where(
            MySiteSelectionSites.id == form.site_selection_site_id
        )
        
        site_result = await db.execute(site_query)
        site_selection_site = site_result.scalar_one_or_none()

        if not site_selection_site:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site selection site not found",
                data=None
            )

        # Find the activity by ID and site_selection_site_id
        activity_query = select(SiteSelectionActivity).where(
            SiteSelectionActivity.id == form.activity_id,
            SiteSelectionActivity.site_selection_site_id == form.site_selection_site_id
        )
        
        activity_result = await db.execute(activity_query)
        activity = activity_result.scalar_one_or_none()

        if not activity:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Activity not found or does not belong to the specified site",
                data=None
            )
        
        # Delete the activity directly
        delete_stmt = delete(SiteSelectionActivity).where(
            SiteSelectionActivity.id == form.activity_id,
            SiteSelectionActivity.site_selection_site_id == form.site_selection_site_id
        )
        
        await db.execute(delete_stmt)
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Activity deleted successfully",
            data=None
        )
        
    except Exception as e:
        logger.error(f"Error deleting activity: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error deleting activity: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler

    # Test 1: Delete an activity
    request = DeleteSiteSelectionActivityForm(
        user_id=55,
        org_id=1,
        site_selection_site_id=1,
        activity_id=2
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)

    # # Test 2: Try to delete non-existent activity
    # request_nonexistent = DeleteSiteSelectionActivityForm(
    #     user_id=55,
    #     org_id=1,
    #     site_selection_site_id=1,
    #     activity_id=99999
    # )
    
    # print("\nTesting non-existent activity:")
    # result2 = test_handler(handler, request_nonexistent, stage='dev')
    # print(result2)