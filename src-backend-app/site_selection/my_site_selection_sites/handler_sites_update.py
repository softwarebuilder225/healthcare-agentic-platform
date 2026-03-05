import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker

from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import MySiteSelection, SiteSelectionTrialInfo, MySiteSelectionSites
from common.sqlalchemy_models.my_trials.site_selection.enum import SiteSelectionStatus, SiteStatus


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

class UpdateSiteSelectionSiteForm(BaseModel):
    """Request model for updating a site selection site"""
    site_selection_id               : int = Field(..., description="Site Selection ID")
    site_selection_site_id          : int = Field(..., description="Site Selection Site ID to update")
    org_id                          : Optional[int] = Field(None, description="Organization ID")
    user_id                         : Optional[int] = Field(None, description="User ID of the requester")
    trial_id                        : Optional[int] = Field(None, description="Trial ID (for permission check)")
    module_id                       : Optional[int] = Field(None, description="Site Selection module ID (for permission check)")
    is_kitsa_admin                  : bool = Field(False, description="Whether the user is a Kitsa admin")
    tags                            : Optional[List[str]] = Field(None, description="Tags to update")
    status                          : Optional[str] = Field(None, description="Site status to update")
    notes                           : Optional[str] = Field(None, description="Notes to update")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "user_id": 1,
                "site_selection_id": 789,
                "site_selection_site_id": 101,
                "tags": ["oncology", "phase-3", "updated"],
                "status": "active",
                "notes": "Updated site with new requirements"
            }
        }
    }


async def handler(form: UpdateSiteSelectionSiteForm, db: AsyncSession):
    try:
        # ── Permission check ─────────────────────────────────────────────
        if not form.is_kitsa_admin and form.trial_id and form.module_id:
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
                    message="Access denied: insufficient permissions to update sites",
                    data=None,
                )

        # First verify site selection exists and belongs to organization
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

        # Find the site selection site by ID and site_selection_id
        site_selection_site_query = select(MySiteSelectionSites).where(
            MySiteSelectionSites.id == form.site_selection_site_id,
            MySiteSelectionSites.site_selection_id == form.site_selection_id
        )

        site_selection_site_result = await db.execute(site_selection_site_query)
        site_selection_site = site_selection_site_result.scalar_one_or_none()

        if not site_selection_site:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site selection site not found or access denied",
                data=None
            )
        
        # Update tags if provided
        if form.tags is not None:
            # Convert tags to set to remove duplicates, then back to list
            site_selection_site.tags = list(set(form.tags))

        # Update status if provided
        if form.status is not None:
            try:
                # Validate status enum
                status_enum = SiteStatus(form.status)
                site_selection_site.status = status_enum
            except ValueError:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Invalid status provided: {form.status}",
                    data=None
                )
        
        # Update notes if provided
        if form.notes is not None:
            site_selection_site.notes = form.notes

        # Commit changes
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Site selection site updated successfully.",
            data=None
        )
        
    except Exception as e:
        logger.error(f"Error updating site selection site: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating site selection site: {str(e)}",
            data=None
        )

if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler

    # Test update by site selection site ID
    request = UpdateSiteSelectionSiteForm(
        org_id=1,
        user_id=1,
        site_selection_id=2,
        site_selection_site_id=1,
        tags=["oncology", "phase-3", "updated"],
        status="active",
        notes="Updated site with additional requirements"
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Update site selection site result:", result)