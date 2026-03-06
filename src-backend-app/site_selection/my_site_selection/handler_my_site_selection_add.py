import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker

from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import MySiteSelectionSites
from common.sqlalchemy_models.my_trials.site_selection.enum import SiteStatus


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class AddSiteToSiteSelectionForm(BaseModel):
    """Request model for adding sites to a site selection module"""
    user_id         : int = Field(..., description="ID of the user making the request")
    org_id          : int = Field(..., description="Organization ID")
    trial_id        : int = Field(..., description="Trial ID")
    module_id       : int = Field(..., description="Site Selection module ID")
    is_kitsa_admin  : bool = Field(False, description="Whether the user is a Kitsa admin")
    site_ids        : List[int] = Field(..., description="List of Site IDs to add")
    status          : Optional[str] = Field("shortlisted", description="Initial status for the sites")

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 1,
                "org_id": 1,
                "trial_id": 10,
                "module_id": 20,
                "site_ids": [4082, 4083, 4084],
                "status": "shortlisted"
            }
        }
    }


class AddedSiteResponse(BaseModel):
    """Response model for an added site"""
    id          : int
    trial_id    : int
    module_id   : int
    site_id     : int
    status      : str
    tags        : List[str]
    notes       : Optional[str] = None
    created_at  : str
    updated_at  : str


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

        # ── Deduplicate input ────────────────────────────────────────────
        unique_site_ids = list(set(form.site_ids))
        if not unique_site_ids:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="No site IDs provided",
                data=None,
            )

        # ── Validate status ──────────────────────────────────────────────
        try:
            status_enum = SiteStatus(form.status) if form.status else SiteStatus.SHORTLISTED
        except ValueError:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Invalid status: {form.status}",
                data=None,
            )

        # ── Find already-added sites for this trial/module ───────────────
        existing_result = await db.execute(
            select(MySiteSelectionSites).where(
                MySiteSelectionSites.trial_id == form.trial_id,
                MySiteSelectionSites.module_id == form.module_id,
                MySiteSelectionSites.site_id.in_(unique_site_ids),
            )
        )
        existing_site_ids = {row.site_id for row in existing_result.scalars().all()}
        sites_to_add = [sid for sid in unique_site_ids if sid not in existing_site_ids]

        if not sites_to_add:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"All {len(existing_site_ids)} site(s) are already added to this module",
                data=None,
            )

        # ── Insert new records ───────────────────────────────────────────
        added_sites = []
        for site_id in sites_to_add:
            record = MySiteSelectionSites(
                trial_id=form.trial_id,
                module_id=form.module_id,
                site_id=site_id,
                status=status_enum,
            )
            db.add(record)
            await db.flush()

            added_sites.append(AddedSiteResponse(
                id=record.id,
                trial_id=record.trial_id,
                module_id=record.module_id,
                site_id=record.site_id,
                status=record.status.value,
                tags=record.tags or [],
                notes=record.notes,
                created_at=record.created_at.isoformat(),
                updated_at=record.updated_at.isoformat(),
            ))

        await db.commit()

        message = f"{len(added_sites)} site(s) added successfully"
        if existing_site_ids:
            message += f"; {len(existing_site_ids)} site(s) were already present and skipped"

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data=[s.model_dump() for s in added_sites],
        )

    except Exception as e:
        logger.error(f"Error adding sites: {e}", exc_info=True)
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error adding sites: {str(e)}",
            data=None,
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = AddSiteToSiteSelectionForm(
        user_id=1,
        org_id=1,
        trial_id=1,
        module_id=1,
        site_ids=[4082, 4083],
    )

    result = test_handler(handler, request, stage='dev',db='t')
    print("Add sites result:", result)