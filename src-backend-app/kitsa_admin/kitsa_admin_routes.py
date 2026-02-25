from fastapi import APIRouter, Query
from typing import List, Optional


from common.db.multi_db_dependencies import WebsiteDB, PortalDB
from common.auth.dependencies   import KitsaAdminContext, KitsaViewerContext



# My Trials Handlers
from kitsa_admin.my_trials.handler_my_trials_manage_add                                 import handler as add_my_trials_handler, CreateMyTrialsForm
from kitsa_admin.my_trials.handler_my_trials_manage_delete                              import handler as delete_my_trials_handler, DeleteMyTrialsForm
from my_trials.admin_dashboard.handler_my_trials_list                                      import handler as list_my_trials_handler, TrialListForm as MyTrialsListForm
from my_trials.admin_dashboard.handler_my_trials_edit                                      import handler as edit_trial_handler, EditMyTrialsForm
from my_trials.admin_dashboard.handler_my_trials_update                                    import handler as update_trial_handler, UpdateMyTrialsForm
from my_trials.admin_dashboard.handler_my_trials_detail                                    import handler as get_trial_detail_handler, MyTrialsDetailForm

# Import component router
from kitsa_admin.component_routes import component_router

# Import the access router
from kitsa_admin.access_routes import access_router

# Create router with prefix and tag
kitsa_admin_router = APIRouter()

# Include component routes
kitsa_admin_router.include_router(component_router, prefix="/components", tags=["Components"])

# Include the access router
kitsa_admin_router.include_router(access_router, prefix="/access", tags=["Access"])


# ------------------------------------------------
# My Trials Management APIs
# ------------------------------------------------
@kitsa_admin_router.post("/my-trials/add")
async def add_my_trial(
    trial_data: CreateMyTrialsForm,
    user_context: KitsaAdminContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Create a new my trial"""
    return await add_my_trials_handler(trial_data, db_t)


@kitsa_admin_router.delete("/my-trials/delete/{trial_id}")
async def delete_my_trial(
    trial_id: int,
    user_context: KitsaAdminContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """Delete a my_trial by its ID"""
    form = DeleteMyTrialsForm(
        my_trials_id=trial_id,
        user_id=user_context['user_id']
    )
    return await delete_my_trials_handler(form, db_t)


@kitsa_admin_router.get("/my-trials/list")
async def list_my_trials(
    user_context: KitsaViewerContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: Optional[str] = Query(None, description="Filter by trial ID (exact match)"),
    status: Optional[List[str]] = Query(None, description="Filter by trial statuses", alias="status[]"),
    tags: Optional[List[str]] = Query(None, description="Filter by tags", alias="tags[]"),
    notes: Optional[str] = Query(None, description="Search in notes"),
    page: int = Query(0, description="Page number (0-based)"),
    limit: int = Query(20, description="Max number of results"),
    sort_by: str = Query("created_at", description="Sort field"),
    sort_dir: str = Query("desc", description="Sort direction (asc/desc)")
):
    """Get my-trials with optional filtering and pagination"""
    form = MyTrialsListForm(
        user_id=user_context['user_id'],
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
    return await list_my_trials_handler(form, db_t)


@kitsa_admin_router.get("/my-trials/detail/{my_trials_id}")
async def get_trial_detail(
    my_trials_id: int,
    user_context: KitsaViewerContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Get detailed information for a specific trial
    
    - **my_trials_id**: Trial ID to retrieve details for
    """
    
    # Create the form object with the request parameters
    form = MyTrialsDetailForm(
        user_id=user_context['user_id'],
        my_trials_id=my_trials_id
    )
    
    return await get_trial_detail_handler(form, db_t)


@kitsa_admin_router.put("/my-trials/edit/{my_trials_id}")
async def edit_trial(
    edit_data: EditMyTrialsForm,
    my_trials_id: int,
    user_context: KitsaAdminContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Edit comprehensive trial details
    
    - **my_trials_id**: Trial ID to edit
    - **edit_data**: Trial data to update (all trial fields)
    """
    
    # Ensure the my_trials_id from the path is used
    edit_data.my_trials_id = my_trials_id
    edit_data.user_id = user_context['user_id']
    
    return await edit_trial_handler(edit_data, db_t)


@kitsa_admin_router.put("/my-trials/update/{my_trials_id}")
async def update_trial(
    update_data: UpdateMyTrialsForm,
    my_trials_id: int,
    user_context: KitsaAdminContext,
    db_m: WebsiteDB,
    db_t: PortalDB
):
    """
    Update simple trial fields (tags, status, notes)
    
    - **my_trials_id**: Trial ID to update
    - **update_data**: Trial data to update (tags, status, notes only)
    """
    
    # Ensure the my_trials_id from the path is used
    update_data.my_trials_id = my_trials_id
    update_data.user_id = user_context['user_id']
    
    return await update_trial_handler(update_data, db_t)


# # ------------------------------------------------
# # My Trials Team Management APIs
# # ------------------------------------------------
# @manage_router.get("/my-trials/team/{org_id}/{my_trials_id}")
# async def get_my_trials_team_members(
#     org_id: int,
#     my_trials_id: int,
#     user_context: KitsaViewerContext,
#     db: DBSession
# ):
#     """Get team members for a trial"""
#     form = GetMyTrialsTeamMembersForm(my_trials_id=my_trials_id)
#     return await get_my_trials_team_members_handler(form, db)


# @manage_router.post("/my-trials/team/{org_id}/{my_trials_id}/add")
# async def add_my_trials_team_members(
#     org_id: int,
#     my_trials_id: int,
#     team_data: AddMyTrialsTeamMembersForm,
#     user_context: KitsaAdminContext,
#     db: DBSession
# ):
#     """Add team members to a trial"""
#     # Override the my_trials_id from the URL path
#     team_data.my_trials_id = my_trials_id
#     team_data.user_id = user_context['user_id']
#     team_data.org_id = org_id

#     return await add_my_trials_team_members_handler(team_data, db)


# @manage_router.put("/my-trials/team/{org_id}/{my_trials_id}/update")
# async def update_my_trials_team_members(
#     org_id: int,
#     my_trials_id: int,
#     team_data: UpdateMyTrialsTeamMembersForm,
#     user_context: KitsaAdminContext,
#     db: DBSession
# ):
#     """Update team members for a trial"""
#     # Override the my_trials_id from the URL path
#     team_data.my_trials_id = my_trials_id
#     team_data.user_id = user_context['user_id']
#     team_data.org_id = org_id

#     return await update_my_trials_team_members_handler(team_data, db)


# @manage_router.put("/my-trials/team/{org_id}/{my_trials_id}/delete")
# async def delete_my_trials_team_members(
#     org_id: int,
#     my_trials_id: int,
#     team_data: DeleteMyTrialsTeamMembersForm,
#     user_context: KitsaAdminContext,
#     db: DBSession
# ):
#     """Remove team members from a trial"""
#     # Override the my_trials_id from the URL path
#     team_data.my_trials_id = my_trials_id

#     return await delete_my_trials_team_members_handler(team_data, db)


# @manage_router.delete("/my-trials/team/{org_id}/{my_trials_id}/members/{user_id_to_delete}")
# async def delete_single_my_trials_team_member(
#     org_id: int,
#     my_trials_id: int,
#     user_id_to_delete: int,
#     user_context: KitsaAdminContext,
#     db: DBSession
# ):
#     """Remove a single team member from a trial"""
#     form = DeleteMyTrialsTeamMembersForm(
#         my_trials_id=my_trials_id,
#         user_ids=[user_id_to_delete]
#     )
    
#     return await delete_my_trials_team_members_handler(form, db)
