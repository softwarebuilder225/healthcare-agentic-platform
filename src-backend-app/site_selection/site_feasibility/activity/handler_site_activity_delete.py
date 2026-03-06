import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, delete

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker

from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import (
    MySiteSelectionSites,
    SiteSelectionActivity,
    SiteSelectionActivityDocument
)
from common.utils.utils_documents import list_document_objects, delete_s3_objects, get_site_activity_prefix

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class DeleteSiteSelectionActivityForm(BaseModel):
    """Request model for deleting a site selection activity"""
    
    site_selection_site_id      : int = Field(..., description="Site Selection Site ID")
    activity_id                 : int = Field(..., description="Activity ID to delete")

    user_id                     : Optional[int] = Field(None, description="ID of the user requesting the deletion")
    org_id                      : Optional[int] = Field(None, description="Organization ID")
    trial_id                    : int = Field(..., description="Trial ID (for permission check)")
    module_id                   : int = Field(..., description="Site Selection module ID (for permission check)")
    is_kitsa_admin              : bool = Field(False, description="Whether the user is a Kitsa admin")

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
        if not form.org_id:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Organization ID is required",
                data=None
            )
        
        # ── Permission check ─────────────────────────────────────────────
        if not form.is_kitsa_admin:
            checker = PermissionChecker(db)
            has_access, _ = await checker.check_module_access(
                user_id=form.user_id,
                org_id=form.org_id,
                trial_id=form.trial_id,
                module_id=form.module_id,
                required_level=AccessLevel.MEMBER,
            )
            if not has_access:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="Access denied: insufficient permissions to delete site activities",
                    data=None,
                )

        # Verify the site selection site exists
        site_query = select(MySiteSelectionSites).where(
            MySiteSelectionSites.id == form.site_selection_site_id,
            MySiteSelectionSites.trial_id == form.trial_id,
            MySiteSelectionSites.module_id == form.module_id,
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
        
        # check if the activity has associated documents and delete them if any
        doc_query = select(SiteSelectionActivityDocument).where(
            SiteSelectionActivityDocument.activity_id == activity.id
        )
        doc_result = await db.execute(doc_query)
        documents = doc_result.scalars().all()
        
        # Delete files from S3 if any documents exist
        if documents:
            logger.info(f"Found {len(documents)} documents to delete from S3 for activity {form.activity_id}")
            
            # Get S3 prefix for this activity
            s3_prefix = get_site_activity_prefix(
                trial_id=site_selection_site.trial_id,
                module_id=site_selection_site.module_id,
                site_id=site_selection_site.site_id,
                activity_id=form.activity_id
            )
            
            logger.info(f"Listing objects with prefix: {s3_prefix}")
            
            # List all objects with this prefix
            s3_objects = list_document_objects(s3_prefix)
            
            if s3_objects:
                logger.info(f"Deleting {len(s3_objects)} objects from S3")
                # Delete all S3 objects
                delete_s3_objects(s3_objects)
                logger.info("S3 objects deleted successfully")
            else:
                logger.info("No S3 objects found to delete")
        else:
            logger.info(f"No documents found for activity {form.activity_id}")

        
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
    # request = DeleteSiteSelectionActivityForm(
    #     user_id=61,
    #     org_id=1,
    #     trial_id=5,
    #     module_id=18,
    #     site_selection_site_id=3,
    #     activity_id=4
    # )
    
    # result = test_handler(handler, request, stage='dev',db="t")
    # print(result)

    # # Test 2: Try to delete non-existent activity
    request_nonexistent = DeleteSiteSelectionActivityForm(
        user_id=61,
        org_id=1,
        trial_id=5,
        module_id=18,
        site_selection_site_id=3,
        activity_id=99999
    )
    
    print("\nTesting non-existent activity:")
    result2 = test_handler(handler, request_nonexistent, stage='dev', db="t")
    print(result2)