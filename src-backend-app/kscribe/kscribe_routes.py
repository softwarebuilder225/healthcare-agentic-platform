"""
KScribe Module Routes

All KScribe endpoints in one file.
Mounted at /kscribe in main.py.
"""

from typing import Optional, List

from fastapi import APIRouter, Query

from common.auth.dependencies import CurrentUserContext
from common.db.multi_db_dependencies import PortalDB
from common.models.api_models import StandardResponse

from kscribe.dashboard.handler_kscribe_trials_list          import handler as list_trials_handler, KScribeTrialListForm
from kscribe.deliverables.handler_kscribe_deliverables_list   import handler as list_deliverables_handler, KScribeDeliverableListForm
from kscribe.deliverables.handler_kscribe_deliverables_update import handler as update_deliverables_handler, KScribeDeliverableUpdateForm
from kscribe.sections.handler_kscribe_sections_list           import handler as list_sections_handler, KScribeSectionListForm
from kscribe.sections.handler_kscribe_sections_update         import handler as update_sections_handler, KScribeSectionUpdateForm


kscribe_router = APIRouter()


def _is_kitsa_admin(user_context: dict) -> bool:
    """Return True when the caller is a Kitsa platform admin."""
    return (
        user_context.get("org_type") == "kitsa"
        and user_context.get("role") in ("admin", "superadmin")
    )


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

@kscribe_router.get(
    "/dashboard/trials",
    summary="List KScribe trials for current user",
    description=(
        "Returns all trials in which the authenticated user has at least VIEW access "
        "to the KScribe module (directly, via a team, or through any child resource). "
        "Kitsa admins receive all trials that have a KScribe module."
    ),
)
async def get_kscribe_trial_list(
    user_context: CurrentUserContext,
    db: PortalDB,
    search: Optional[str] = Query(None, description="Search in trial title or display ID"),
    status: Optional[List[str]] = Query(None, alias="status[]", description="Filter by trial status"),
    tags: Optional[List[str]] = Query(None, alias="tags[]", description="Filter by tags"),
    page: int = Query(0, ge=0, description="Page number (0-based)"),
    limit: int = Query(20, gt=0, le=100, description="Results per page"),
    sort_by: str = Query("updated_at", description="Sort field"),
    sort_dir: str = Query("desc", description="Sort direction: asc | desc"),
) -> StandardResponse:
    form = KScribeTrialListForm(
        user_id=user_context["user_id"],
        org_id=user_context["active_org_id"],
        is_kitsa_admin=_is_kitsa_admin(user_context),
        search=search,
        status=status,
        tags=tags,
        pagination={
            "page": page,
            "limit": limit,
            "sort_by": sort_by,
            "sort_dir": sort_dir,
        },
    )
    return await list_trials_handler(form, db)


# ---------------------------------------------------------------------------
# Deliverables
# ---------------------------------------------------------------------------

@kscribe_router.get(
    "/trials/{trial_id}/modules/{module_id}/deliverables",
    summary="List deliverables for a KScribe module",
    description=(
        "Returns all deliverables in the module that the user can see. "
        "Visibility is granted via module-level access, direct deliverable access, "
        "or access to any section within the deliverable."
    ),
)
async def get_kscribe_deliverable_list(
    trial_id: int,
    module_id: int,
    user_context: CurrentUserContext,
    db: PortalDB,
) -> StandardResponse:
    form = KScribeDeliverableListForm(
        trial_id=trial_id,
        module_id=module_id,
        user_id=user_context["user_id"],
        org_id=user_context["active_org_id"],
        is_kitsa_admin=_is_kitsa_admin(user_context),
    )
    return await list_deliverables_handler(form, db)


@kscribe_router.patch(
    "/trials/{trial_id}/modules/{module_id}/deliverables/{deliverable_id}",
    summary="Update a KScribe deliverable",
    description=(
        "Partially updates the status, tags, and/or notes of a deliverable. "
        "Only fields included in the request body are modified. "
        "Requires MEMBER access at the deliverable level or above."
    ),
)
async def patch_kscribe_deliverable(
    trial_id: int,
    module_id: int,
    deliverable_id: int,
    update_data: KScribeDeliverableUpdateForm,
    user_context: CurrentUserContext,
    db: PortalDB,
) -> StandardResponse:
    update_data.trial_id = trial_id
    update_data.module_id = module_id
    update_data.deliverable_id = deliverable_id
    update_data.user_id = user_context["user_id"]
    update_data.org_id = user_context["active_org_id"]
    update_data.is_kitsa_admin = _is_kitsa_admin(user_context)
    return await update_deliverables_handler(update_data, db)


@kscribe_router.get(
    "/trials/{trial_id}/modules/{module_id}/deliverables/{deliverable_id}/sections",
    summary="List sections for a KScribe deliverable",
    description=(
        "Returns all sections in the deliverable that the user can see. "
        "Visibility is granted via module-level, deliverable-level, or direct section-level access."
    ),
)
async def get_kscribe_section_list(
    trial_id: int,
    module_id: int,
    deliverable_id: int,
    user_context: CurrentUserContext,
    db: PortalDB,
) -> StandardResponse:
    form = KScribeSectionListForm(
        trial_id=trial_id,
        module_id=module_id,
        deliverable_id=deliverable_id,
        user_id=user_context["user_id"],
        org_id=user_context["active_org_id"],
        is_kitsa_admin=_is_kitsa_admin(user_context),
    )
    return await list_sections_handler(form, db)


@kscribe_router.patch(
    "/trials/{trial_id}/modules/{module_id}/deliverables/{deliverable_id}/sections/{section_id}",
    summary="Update a KScribe section",
    description=(
        "Partially updates the status, tags, and/or notes of a section. "
        "Only fields included in the request body are modified. "
        "Requires MEMBER access at the section level or above."
    ),
)
async def patch_kscribe_section(
    trial_id: int,
    module_id: int,
    deliverable_id: int,
    section_id: int,
    update_data: KScribeSectionUpdateForm,
    user_context: CurrentUserContext,
    db: PortalDB,
) -> StandardResponse:
    update_data.trial_id = trial_id
    update_data.module_id = module_id
    update_data.deliverable_id = deliverable_id
    update_data.section_id = section_id
    update_data.user_id = user_context["user_id"]
    update_data.org_id = user_context["active_org_id"]
    update_data.is_kitsa_admin = _is_kitsa_admin(user_context)
    return await update_sections_handler(update_data, db)
