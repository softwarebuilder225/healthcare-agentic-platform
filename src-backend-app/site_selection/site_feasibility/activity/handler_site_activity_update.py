import logging
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker

from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import MySiteSelectionSites, SiteSelectionActivity
from common.sqlalchemy_models.my_trials.site_selection.enum import PriorityType


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class UpdateSiteSelectionActivityForm(BaseModel):
    """Request model for updating a site selection activity"""
    activity_id             : int = Field(..., description="Activity ID to update")
    site_selection_site_id  : int = Field(..., description="Site Selection Site ID")

    org_id                  : Optional[int] = Field(None, description="Organization ID")
    user_id                 : Optional[int] = Field(None, description="User ID performing the update")
    trial_id                : int = Field(..., description="Trial ID (for permission check)")
    module_id               : int = Field(..., description="Site Selection module ID (for permission check)")
    is_kitsa_admin          : bool = Field(False, description="Whether the user is a Kitsa admin")

    # Fields that can be updated
    priority                : Optional[str] = Field(None, description="Activity priority level")
    tags                    : Optional[List[str]] = Field(None, description="Tags for categorization")
    notes                   : Optional[str] = Field(None, description="Additional notes")

    model_config = {
        "json_schema_extra": {
            "example": {
                "activity_id": 1,
                "site_selection_site_id": 789,
                "priority": "high",
                "tags": ["updated", "important"],
                "notes": "Activity has been updated with new information"
            }
        }
    }


async def handler(form: UpdateSiteSelectionActivityForm, db: DBSession = None):
    try:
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
                    message="Access denied: insufficient permissions to update site activities",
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
        
        # Update priority if provided
        if form.priority is not None:
            try:
                priority_enum = PriorityType(form.priority)
                activity.priority = priority_enum
            except ValueError:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Invalid priority: {form.priority}. Valid priorities: {[e.value for e in PriorityType]}",
                    data=None
                )
        
        # Update tags if provided
        if form.tags is not None:
            # Convert tags to set to remove duplicates, then back to list
            activity.tags = list(set(form.tags))
        
        # Update notes if provided
        if form.notes is not None:
            activity.notes = form.notes

        # Commit changes
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Activity updated successfully",
            data=None
        )
        
    except Exception as e:
        logger.error(f"Error updating activity: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating activity: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler

    request = UpdateSiteSelectionActivityForm(
        activity_id=3,
        site_selection_site_id=3,
        org_id=1,
        user_id=61,
        trial_id=5,
        module_id=18,
        priority="high",
        tags=["updated", "important"],
        notes="Activity has been updated with new information"
    )
    
    print("Testing update activity:")
    result = test_handler(handler, request, stage='dev', db="t")
    print(result)