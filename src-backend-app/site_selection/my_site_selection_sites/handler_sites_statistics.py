import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, func, case
from sqlalchemy.ext.asyncio import AsyncSession

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import MySiteSelection, MySiteSelectionSites
from common.sqlalchemy_models.my_trials.site_selection.enum import SiteStatus

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class SiteSelectionStatisticsForm(BaseModel):
    """Request model for retrieving site selection statistics"""
    user_id: int = Field(..., description="User ID")
    org_id: int = Field(..., description="Organization ID")
    trial_id: int = Field(..., description="Trial ID (for permission check)")
    module_id: int = Field(..., description="Site Selection module ID (for permission check)")
    is_kitsa_admin: bool = Field(False, description="Whether the user is a Kitsa admin")
    site_selection_id: int = Field(..., description="Site Selection ID")

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "site_selection_id": 789
            }
        }
    }


class SiteSelectionStatisticsResponse(BaseModel):
    """Response model for site selection statistics"""
    total_sites: int = 0
    inprogress_sites: int = 0
    qualified_sites: int = 0
    disqualified_sites: int = 0
    shortlisted_sites: int = 0
    archived_sites: int = 0


async def handler(form: SiteSelectionStatisticsForm, db: AsyncSession):
    """
    Handler to get real-time statistics for a site selection.
    This endpoint is optimized for quick statistics retrieval without fetching full site data.
    """
    try:
        # ── Permission check ─────────────────────────────────────────────
        if not form.is_kitsa_admin:
            checker = PermissionChecker(db)
            has_access, _ = await checker.check_module_access(
                user_id=form.user_id,
                org_id=form.org_id,
                trial_id=form.trial_id,
                module_id=form.module_id,
                required_level=AccessLevel.VIEW,
            )
            if not has_access:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="Access denied: insufficient permissions to view site statistics",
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

        # Build optimized statistics query
        stats_query = select(
            func.count(MySiteSelectionSites.id).label('total_sites'),
            func.count(
                case(
                    (MySiteSelectionSites.status == SiteStatus.IN_PROGRESS, MySiteSelectionSites.id),
                    else_=None
                )
            ).label('inprogress_sites'),
            func.count(
                case(
                    (MySiteSelectionSites.status == SiteStatus.QUALIFIED, MySiteSelectionSites.id),
                    else_=None
                )
            ).label('qualified_sites'),
            func.count(
                case(
                    (MySiteSelectionSites.status == SiteStatus.DISQUALIFIED, MySiteSelectionSites.id),
                    else_=None
                )
            ).label('disqualified_sites'),
            func.count(
                case(
                    (MySiteSelectionSites.status == SiteStatus.SHORTLISTED, MySiteSelectionSites.id),
                    else_=None
                )
            ).label('shortlisted_sites'),
            func.count(
                case(
                    (MySiteSelectionSites.status == SiteStatus.ARCHIVED, MySiteSelectionSites.id),
                    else_=None
                )
            ).label('archived_sites')
        ).where(
            MySiteSelectionSites.site_selection_id == form.site_selection_id
        )

        # Execute query
        stats_result = await db.execute(stats_query)
        stats_row = stats_result.first()

        # Build statistics response
        statistics = SiteSelectionStatisticsResponse(
            total_sites=stats_row.total_sites or 0,
            inprogress_sites=stats_row.inprogress_sites or 0,
            qualified_sites=stats_row.qualified_sites or 0,
            disqualified_sites=stats_row.disqualified_sites or 0,
            shortlisted_sites=stats_row.shortlisted_sites or 0,
            archived_sites=stats_row.archived_sites or 0
        )

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Statistics retrieved successfully",
            data=statistics.model_dump()
        )

    except Exception as e:
        logger.error(f"Error retrieving site selection statistics: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving site selection statistics: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler

    # Test handler
    request = SiteSelectionStatisticsForm(
        user_id=19,
        org_id=1,
        site_selection_id=2
    )

    result = test_handler(handler, request, stage='dev')
    print("Site selection statistics result:", result)