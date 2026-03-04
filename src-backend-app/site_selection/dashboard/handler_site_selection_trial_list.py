"""
Site Selection Dashboard – Trial List Handler

Returns a paginated list of trials in which the requesting user has ANY access
to the Site Selection module (VIEW, MEMBER, or ADMIN) at any level of the
hierarchy (trial → module → deliverable).

This implements the "ModuleViewer" context: the user only sees trials they are
authorised to work on inside Site Selection.
"""

import logging
from typing import List, Optional

from pydantic import BaseModel, Field
from sqlalchemy import select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession

from common.models.api_models import StandardResponse, ResponseStatus, PaginationRequest
from common.utils.pagination import get_pagination_dict
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrial
from common.sqlalchemy_models.my_trials._main.enum import TrialStatus, ModuleType
from common.permissions.permission_checker import PermissionChecker
from common.permissions.utils_permissions import fetch_trial_module_map

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Request model
# ---------------------------------------------------------------------------

class SiteSelectionTrialListForm(BaseModel):
    """
    Parameters for the Site Selection trial list endpoint.

    user_id / org_id come from the authenticated JWT.
    is_kitsa_admin is True when the caller has org_type == 'kitsa' and
    role in ['admin', 'superadmin'] – they see every trial.
    """
    user_id: int
    org_id: int
    is_kitsa_admin: bool = False

    # Optional filters
    search: Optional[str] = Field(None, description="Search in trial title or display ID")
    status: Optional[List[str]] = Field(None, description="Filter by TrialStatus values")
    tags: Optional[List[str]] = Field(None, description="Filter by tags")

    pagination: PaginationRequest = Field(default_factory=PaginationRequest)

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 1,
                "org_id": 1,
                "is_kitsa_admin": False,
                "search": "COMPASS",
                "status": ["active"],
                "pagination": {"page": 0, "limit": 20, "sort_by": "updated_at", "sort_dir": "desc"},
            }
        }
    }


# ---------------------------------------------------------------------------
# Main handler
# ---------------------------------------------------------------------------

async def handler(form: SiteSelectionTrialListForm, db: AsyncSession) -> StandardResponse:
    """
    1. Use PermissionChecker to resolve the set of trial IDs the user can access
       via the Site Selection module.
    2. Query MyTrial rows for those IDs, applying any optional filters.
    3. Return paginated results with basic trial info + Site Selection module metadata.
    """
    try:
        # ------------------------------------------------------------------
        # Step 1: Resolve accessible trial IDs through permission system
        # ------------------------------------------------------------------
        checker = PermissionChecker(db)

        # Get all trials user has access to
        all_accessible_trial_ids = await checker.get_accessible_trial_ids(
            user_id=form.user_id,
            org_id=form.org_id,
            is_kitsa_admin=form.is_kitsa_admin,
        )

        if not all_accessible_trial_ids:
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="No Site Selection trials found for this user",
                data={
                    "trials": [],
                    "pagination": get_pagination_dict(
                        total_count=0,
                        page=form.pagination.page,
                        limit=form.pagination.limit,
                    ),
                },
            )

        # Filter to trials that have Site Selection module
        module_map = await fetch_trial_module_map(db, all_accessible_trial_ids, ModuleType.SITE_SELECTION)
        accessible_trial_ids = list(module_map.keys())

        if not accessible_trial_ids:
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="No Site Selection trials found for this user",
                data={
                    "trials": [],
                    "pagination": get_pagination_dict(
                        total_count=0,
                        page=form.pagination.page,
                        limit=form.pagination.limit,
                    ),
                },
            )

        # ------------------------------------------------------------------
        # Step 2: Build filtered trial query
        # ------------------------------------------------------------------
        query = select(MyTrial).where(MyTrial.id.in_(accessible_trial_ids))

        if form.search:
            query = query.where(
                or_(
                    MyTrial.trial_title.ilike(f"%{form.search}%"),
                    MyTrial.trial_display_id.ilike(f"%{form.search}%"),
                    MyTrial.trial_uq_id.ilike(f"%{form.search}%"),
                )
            )

        if form.status:
            status_enums = []
            for s in form.status:
                try:
                    status_enums.append(TrialStatus(s))
                except ValueError:
                    logger.warning(f"Unknown trial status filter value: {s!r}")
            if status_enums:
                query = query.where(MyTrial.status.in_(status_enums))

        if form.tags:
            query = query.where(MyTrial.tags.overlap(form.tags))

        # ------------------------------------------------------------------
        # Step 3: Count, sort, paginate
        # ------------------------------------------------------------------
        count_result = await db.execute(select(func.count()).select_from(query.subquery()))
        total = count_result.scalar() or 0

        sort_by = form.pagination.sort_by or "updated_at"
        sort_dir = form.pagination.sort_dir or "desc"
        sort_field = getattr(MyTrial, sort_by, MyTrial.updated_at)
        query = query.order_by(
            sort_field.asc() if sort_dir.lower() == "asc" else sort_field.desc()
        )

        page = form.pagination.page
        limit = form.pagination.limit
        query = query.offset(page * limit).limit(limit)

        result = await db.execute(query)
        trials = result.scalars().unique().all()

        # ------------------------------------------------------------------
        # Step 4: Attach Site Selection module metadata in a single batch query
        # ------------------------------------------------------------------
        trial_ids_on_page = [t.id for t in trials]
        module_map = await fetch_trial_module_map(db, trial_ids_on_page, ModuleType.SITE_SELECTION)

        trials_data = []
        for trial in trials:
            site_selection_module = module_map.get(trial.id, {})
            trials_data.append({
                "id": trial.id,
                "trial_uq_id": trial.trial_uq_id,
                "trial_display_id": trial.trial_display_id,
                "trial_title": trial.trial_title,
                "phase": trial.phase,
                "status": trial.status.value if trial.status else None,
                "conditions": trial.conditions or [],
                "tags": trial.tags or [],
                "site_selection_module": site_selection_module,
            })

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Trials retrieved successfully",
            data={
                "trials": trials_data,
                "pagination": get_pagination_dict(
                    total_count=total,
                    page=page,
                    limit=limit,
                ),
            },
        )

    except Exception as e:
        logger.error(f"Error retrieving Site Selection trial list: {e}", exc_info=True)
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message="An error occurred while retrieving trials",
            data=None,
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = SiteSelectionTrialListForm(
        user_id=1,
        org_id=1,
        is_kitsa_admin=True,
        search=None,
        status=None,
        tags=None,
        pagination={"page": 0, "limit": 20},
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
