from fastapi import APIRouter, Query
from typing import Optional

from common.db.multi_db_dependencies import WebsiteDB, PortalDB
from common.auth.dependencies   import CurrentUserContext

# Import handlers
from general.filter_values.handler_general_filter_values import handler as handler_general_filter_values, GeneralFilterValuesForm

general_router = APIRouter()


def _is_kitsa_admin(user_context: dict) -> bool:
    """Return True when the caller is a Kitsa platform admin."""
    return (
        user_context.get("org_type") == "kitsa"
        and user_context.get("role") in ("admin", "superadmin")
    )


# Filter Values Route
@general_router.get("/filter_values", summary="Get filter values for various modules")
async def get_filter_values(
    db_m: WebsiteDB,
    db_t: PortalDB,
    user_context: CurrentUserContext,
    module: str = Query(..., description="Module name to get filter values for"),
    deliverable_id: Optional[int] = Query(None, description="Deliverable ID to get filter values for"),
):
    """
    Get filter values for different modules based on organization and module type
    
    - **module**: Module name to get filter values for (required) - e.g., "my_protocol_dashboard", "my_trials_dashboard", "site_selection", "site_selection_dashboard"
    - **org_id**: Organization ID (optional)
    - **active_org_id**: Currently active organization ID (optional)
    - **active_org_type**: Type of the active organization (optional) - e.g., "kitsa", "sponsor", "site"
    
    Returns different filter values based on the module:
    - **my_trials_dashboard**: Returns unique tags and statuses for trials
    - **site_selection**: Returns unique tags and statuses for site selections
    - **site_selection_dashboard**: Returns unique tags and statuses for sites within site selections
    - **sections_dashboard**: Returns unique tags and statuses for protocol sections (requires deliverable_id)
    
    Example usage:
    - GET /filter_values?module=my_trials_dashboard
    - GET /filter_values?module=site_selection
    - GET /filter_values?module=site_selection_dashboard
    - GET /filter_values?module=sections_dashboard&deliverable_id=123
    """
    # Create the form object from query parameters
    form = GeneralFilterValuesForm(
        module=module,
        active_org_id=user_context['active_org_id'],
        user_id=user_context['user_id'],
        is_kitsa_admin=_is_kitsa_admin(user_context),
        deliverable_id=deliverable_id
    )
    
    return await handler_general_filter_values(form, db_m, db_t)
