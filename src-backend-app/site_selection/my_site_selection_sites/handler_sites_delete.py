import logging
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker

from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import MySiteSelection, SiteSelectionTrialInfo, MySiteSelectionSites
from common.sqlalchemy_models.sites.site import KitsaSite, KitsaSiteNameLocation


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class DeleteSiteSelectionSitesForm(BaseModel):
    """Request model for deleting site selection sites"""
    user_id                     : int = Field(..., description="ID of the user requesting the deletion")
    org_id                      : int = Field(..., description="Organization ID")
    trial_id                    : int = Field(..., description="Trial ID (for permission check)")
    module_id                   : int = Field(..., description="Site Selection module ID (for permission check)")
    is_kitsa_admin              : bool = Field(False, description="Whether the user is a Kitsa admin")
    site_selection_id           : int = Field(..., description="Site Selection ID")
    site_selection_site_ids     : List[int] = Field(..., description="List of Site Selection Site IDs to delete", min_length=1)

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "site_selection_id": 789,
                "site_selection_site_ids": [101, 102, 103]
            }
        }
    }


class DeletedSiteInfo(BaseModel):
    """Information about a deleted site"""
    site_selection_site_id: int
    site_id: int
    site_name: str
    site_status: str


class DeleteSiteSelectionSitesResponse(BaseModel):
    """Response model for bulk site deletion"""
    deleted_sites: List[DeletedSiteInfo]
    total_deleted: int
    not_found_ids: List[int] = Field(default_factory=list, description="IDs that were not found")


async def handler(form: DeleteSiteSelectionSitesForm, db: AsyncSession):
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
                    message="Access denied: insufficient permissions to delete sites",
                    data=None,
                )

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

        # Find all site selection sites by IDs, with site details for response
        site_selection_sites_query = select(
            MySiteSelectionSites,
            KitsaSiteNameLocation.name
        ).join(
            KitsaSite, MySiteSelectionSites.site_id == KitsaSite.id
        ).join(
            KitsaSiteNameLocation, 
            KitsaSite.id == KitsaSiteNameLocation.site_id
        ).where(
            MySiteSelectionSites.id.in_(form.site_selection_site_ids),
            MySiteSelectionSites.site_selection_id == form.site_selection_id
        )

        site_selection_sites_result = await db.execute(site_selection_sites_query)
        site_results = site_selection_sites_result.all()
        
        if not site_results: 
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="No site selection sites found with the provided IDs",
                data=None
            )

        # Collect information about sites to be deleted
        deleted_sites_info = []
        found_ids = set()
        
        for site_selection_site, site_name in site_results:
            found_ids.add(site_selection_site.id)
            site_status = site_selection_site.status.value if hasattr(site_selection_site.status, 'value') else str(site_selection_site.status)
            
            deleted_sites_info.append(DeletedSiteInfo(
                site_selection_site_id=site_selection_site.id,
                site_id=site_selection_site.site_id,
                site_name=site_name,
                site_status=site_status
            ))

        # Identify IDs that were not found
        not_found_ids = [sid for sid in form.site_selection_site_ids if sid not in found_ids]

        # Delete all site selection sites in bulk
        delete_site_selection_sites_stmt = delete(MySiteSelectionSites).where(
            MySiteSelectionSites.id.in_(list(found_ids)),
            MySiteSelectionSites.site_selection_id == form.site_selection_id
        )

        await db.execute(delete_site_selection_sites_stmt)
        await db.commit()
        
        response_data = DeleteSiteSelectionSitesResponse(
            deleted_sites=deleted_sites_info,
            total_deleted=len(deleted_sites_info),
            not_found_ids=not_found_ids
        )
        
        # Create appropriate message
        if not_found_ids:
            message = f"Successfully deleted {len(deleted_sites_info)} site(s) from site selection. {len(not_found_ids)} ID(s) were not found."
        else:
            message = f"Successfully deleted {len(deleted_sites_info)} site(s) from site selection"
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data=response_data.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error deleting site selection sites: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error deleting site selection sites: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler

    # Test bulk deletion by site selection site IDs
    request = DeleteSiteSelectionSitesForm(
        user_id=1,
        org_id=1,
        site_selection_id=1,
        site_selection_site_ids=[3, 4]
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Delete site selection sites result:", result)