import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker

from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import MySiteSelection, MySiteSelectionSites
from common.sqlalchemy_models.my_trials.site_selection.enum import SiteStatus

from common.sqlalchemy_models.sites.site import KitsaSite, KitsaSiteNameLocation


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

class AddSiteToSiteSelectionForm(BaseModel):
    """Request model for adding sites to a site selection"""
    user_id                 : int = Field(..., description="ID of the user making the request")
    org_id                  : int = Field(..., description="Organization ID")
    trial_id                : int = Field(..., description="Trial ID (for permission check)")
    module_id               : int = Field(..., description="Site Selection module ID (for permission check)")
    is_kitsa_admin          : bool = Field(False, description="Whether the user is a Kitsa admin")
    site_selection_id       : int = Field(..., description="Site Selection ID")
    site_ids                : List[int] = Field(..., description="List of Site IDs to add")
    status                  : Optional[str] = Field("shortlisted", description="Initial status for the sites")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "site_selection_id": 789,
                "site_ids": [4082, 4083, 4084],
                "status": "shortlisted"
            }
        }
    }


class AddedSiteResponse(BaseModel):
    """Response model for added site"""
    id: int
    site_selection_id: int
    site_id: int
    status: str
    tags: List[str]
    notes: Optional[str] = None
    created_at: str
    updated_at: str
    
    # Site details
    site_name: str
    site_profile_id: str


async def handler(form: AddSiteToSiteSelectionForm, db: AsyncSession):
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
                    message="Access denied: insufficient permissions to add sites",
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
        
        # Remove duplicate site_ids from input
        unique_site_ids = list(set(form.site_ids))
        
        if not unique_site_ids:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="No site IDs provided",
                data=None
            )
        
        # Verify all sites exist and get site details
        site_query = select(
            KitsaSite,
            KitsaSiteNameLocation.name
        ).join(
            KitsaSiteNameLocation, 
            KitsaSite.id == KitsaSiteNameLocation.site_id
        ).where(
            KitsaSite.id.in_(unique_site_ids)
        )
        
        site_result = await db.execute(site_query)
        sites_data = site_result.all()
        
        # Create a mapping of site_id to site data
        sites_map = {site.id: (site, site_name) for site, site_name in sites_data}
        
        # Check for missing sites
        missing_site_ids = set(unique_site_ids) - set(sites_map.keys())
        if missing_site_ids:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Sites not found: {', '.join(map(str, sorted(missing_site_ids)))}",
                data=None
            )
        
        # Check for sites already added to this site selection
        existing_sites_query = select(MySiteSelectionSites).where(
            MySiteSelectionSites.site_selection_id == form.site_selection_id,
            MySiteSelectionSites.site_id.in_(unique_site_ids)
        )
        
        existing_sites_result = await db.execute(existing_sites_query)
        existing_sites = existing_sites_result.scalars().all()
        
        existing_site_ids = {site.site_id for site in existing_sites}
        sites_to_add = [sid for sid in unique_site_ids if sid not in existing_site_ids]
        
        if not sites_to_add:
            existing_names = [sites_map[sid][1] for sid in existing_site_ids]
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"All sites are already added to this site selection: {', '.join(existing_names)}",
                data=None
            )
        
        # Validate status if provided
        status_enum = SiteStatus.SHORTLISTED  # Default status
        if form.status:
            try:
                status_enum = SiteStatus(form.status)
            except ValueError:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Invalid status provided: {form.status}",
                    data=None
                )

        # Create new site selection site records for all sites to add
        added_sites = []
        for site_id in sites_to_add:
            site, site_name = sites_map[site_id]
            new_site_selection_site = MySiteSelectionSites(
                site_selection_id=form.site_selection_id,
                site_id=site_id,
                status=status_enum
            )
            db.add(new_site_selection_site)
            await db.flush()  # Flush to get the ID
            
            added_sites.append(AddedSiteResponse(
                id=new_site_selection_site.id,
                site_selection_id=new_site_selection_site.site_selection_id,
                site_id=new_site_selection_site.site_id,
                status=new_site_selection_site.status.value,
                tags=new_site_selection_site.tags or [],
                notes=new_site_selection_site.notes,
                created_at=new_site_selection_site.created_at.isoformat(),
                updated_at=new_site_selection_site.updated_at.isoformat(),
                site_name=site_name,
                site_profile_id=site.profile_id
            ))
        
        # Commit all changes
        await db.commit()
        
        # Prepare response message
        added_count = len(added_sites)
        skipped_count = len(existing_site_ids)
        
        message_parts = [f"{added_count} site(s) added successfully"]
        if skipped_count > 0:
            skipped_names = [sites_map[sid][1] for sid in existing_site_ids]
            message_parts.append(f"{skipped_count} site(s) were already added: {', '.join(skipped_names)}")
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=". ".join(message_parts),
            data=[site.model_dump() for site in added_sites]
        )
        
    except Exception as e:
        logger.error(f"Error adding site to site selection: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error adding site to site selection: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler

    # Test adding sites to site selection
    request = AddSiteToSiteSelectionForm(
        user_id=1,
        org_id=1,
        site_selection_id=4,
        site_ids=[4082, 4083],
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Add sites to site selection result:", result)