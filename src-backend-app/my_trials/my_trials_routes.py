import os
from typing import Annotated, Optional, List

from fastapi import APIRouter, Depends, Query
from common.models.api_models import StandardResponse, ResponseStatus

# Set default TYPE for my_trials routes
# os.environ.setdefault("TYPE", "portal")

from common.db.dependencies import DBSession
from common.auth.dependencies import CurrentUserContext, KitsaAdminContext

# Import handlers
from my_trials._general.dashboard.handler_my_trials_get import handler as get_trials_handler, TrialListForm
from my_trials._general.dashboard.handler_my_trials_detail import handler as get_trial_detail_handler, MyTrialsDetailForm
from my_trials._general.dashboard.handler_my_trials_edit import handler as edit_trial_handler, EditMyTrialsForm
from my_trials._general.dashboard.handler_my_trials_update import handler as update_trial_handler, UpdateMyTrialsForm
from my_trials._general.dashboard.handler_my_trials_team_update import handler as update_team_members_handler, UpdateTeamMembersForm

# Import deliverables handlers
from my_trials._general.deliverables.handler_my_trials_deliverables_list import handler as get_deliverables_handler, MyTrialsDeliverablesListForm
from my_trials._general.deliverables.handler_my_trials_deliverables_update import handler as update_deliverables_handler, UpdateMyTrialsDeliverablesForm


my_trials_router = APIRouter()

# ------------------------------------------------
# My Trials APIs
# ------------------------------------------------

@my_trials_router.get("/list")
async def get_trials(
    user_context: CurrentUserContext,
    db: DBSession,
    trial_id: Optional[str] = Query(None, description="Filter by trial ID"),
    status: Optional[List[str]] = Query(None, description="Filter by trial statuses", alias="status[]"),
    tags: Optional[List[str]] = Query(None, description="Filter by tags", alias="tags[]"),
    notes: Optional[str] = Query(None, description="Search in notes"),
    page: int = Query(0, description="Page number (0-based)"),
    limit: int = Query(20, description="Max number of results"),
    sort_by: str = Query("updated_at", description="Sort field"),
    sort_dir: str = Query("desc", description="Sort direction (asc/desc)"),
):
    """Get trials for an organization with optional filtering"""
    form = TrialListForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        trial_id=trial_id,
        status=status,
        tags=tags,
        notes=notes,
        pagination={
            "page": page,
            "limit": limit,
            "sort_by": sort_by,
            "sort_dir": sort_dir
        }
    )
    return await get_trials_handler(form, db)


@my_trials_router.get("/detail/{my_trials_id}")
async def get_trial_detail(
    my_trials_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Get detailed information for a specific trial
    
    - **my_trials_id**: Trial ID to retrieve details for
    """
    
    # Create the form object with the request parameters
    form = MyTrialsDetailForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        my_trials_id=my_trials_id
    )
    
    return await get_trial_detail_handler(form, db)


@my_trials_router.put("/edit/{my_trials_id}")
async def edit_trial(
    edit_data: EditMyTrialsForm,
    my_trials_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Edit comprehensive trial details including trial info
    
    - **my_trials_id**: Trial ID to edit
    - **edit_data**: Trial data to update
    """
    
    # Ensure the my_trials_id from the path is used
    edit_data.my_trials_id = my_trials_id
    edit_data.user_id = user_context['user_id']
    edit_data.org_id = user_context['active_org_id']
    
    return await edit_trial_handler(edit_data, db)


@my_trials_router.put("/update/{my_trials_id}")
async def update_trial(
    update_data: UpdateMyTrialsForm,
    my_trials_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Update simple trial fields (tags, status, notes)
    
    - **my_trials_id**: Trial ID to update
    - **update_data**: Trial data to update (tags, status, notes only)
    """
    
    # Ensure the my_trials_id from the path is used
    update_data.my_trials_id = my_trials_id
    update_data.user_id = user_context['user_id']
    update_data.org_id = user_context['active_org_id']
    
    return await update_trial_handler(update_data, db)


# ------------------------------------------------
# Team Member APIs
# ------------------------------------------------

@my_trials_router.put("/team/{my_trials_id}")
async def update_team_members(
    update_data: UpdateTeamMembersForm,
    my_trials_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Sync team members for a trial - adds new members, updates existing ones, and removes those not in the list
    
    - **my_trials_id**: Trial ID to update team members for
    - **update_data**: Complete list of team members (will add new, update existing, remove others)
    """
    
    # Ensure the my_trials_id from the path is used
    update_data.my_trials_id = my_trials_id
    update_data.user_id = user_context['user_id']
    update_data.org_id = user_context['active_org_id']
    
    return await update_team_members_handler(update_data, db)


# ------------------------------------------------
# Deliverables APIs
# ------------------------------------------------

@my_trials_router.get("/deliverables/{my_trials_id}")
async def get_deliverables(
    my_trials_id: int,
    user_context: CurrentUserContext,
    db: DBSession
):
    """
    Get all deliverables for a trial
    
    - **my_trials_id**: Trial ID to get deliverables for
    """
    
    form = MyTrialsDeliverablesListForm(
        user_id=user_context['user_id'],
        org_id=user_context['active_org_id'],
        my_trials_id=my_trials_id
    )
    
    return await get_deliverables_handler(form, db)


@my_trials_router.put("/deliverables/{my_trials_id}")
async def update_deliverables(
    my_trials_id: int,
    update_data: UpdateMyTrialsDeliverablesForm,
    user_context: KitsaAdminContext,
    db: DBSession
):
    """
    Update deliverables for a trial (Kitsa Admin only)
    
    - **my_trials_id**: Trial ID to update deliverables for
    - **update_data**: List of deliverable unique IDs to keep (others will be removed)
    """
    
    # Ensure the my_trials_id from the path is used
    update_data.my_trials_id = my_trials_id
    update_data.user_id = user_context['user_id']
    update_data.org_id = user_context['active_org_id']
    
    return await update_deliverables_handler(update_data, db)
