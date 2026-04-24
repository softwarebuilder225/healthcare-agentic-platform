"""
Access Management Routes (Kitsa Admin)

Thin router — all logic lives in individual handler files.
Covers:
  - Users:        list users with trial access
  - Teams:        create / list / detail / update / delete
  - Team members: add / remove
  - Permissions:  get scope table / set permission at any hierarchy level

Auth contexts:
  - GET (read) APIs        → KitsaViewerContext
  - Write APIs             → KitsaMemberContext
  - User management APIs   → KitsaAdminContext
"""

from typing import Optional

from fastapi import APIRouter, Query

from common.db.multi_db_dependencies import WebsiteDB, PortalDB
from common.auth.dependencies import KitsaAdminContext, KitsaMemberContext, KitsaViewerContext ,is_kitsa_admin

# ── User handlers ─────────────────────────────────────────────────────────────
from my_trials.admin_access.users.handler_user_list   import handler as list_users_handler,   ListUsersForm
from my_trials.admin_access.users.handler_user_add    import handler as add_user_handler,      AddUserForm
from my_trials.admin_access.users.handler_user_remove import handler as remove_user_handler,   RemoveUserForm

# ── Team handlers ─────────────────────────────────────────────────────────────
from my_trials.admin_access.teams.handler_team_create import handler as create_team_handler,   CreateTeamForm
from my_trials.admin_access.teams.handler_team_list   import handler as list_teams_handler,    ListTeamsForm
from my_trials.admin_access.teams.handler_team_detail import handler as get_team_handler,      TeamDetailForm
from my_trials.admin_access.teams.handler_team_update import handler as update_team_handler,   UpdateTeamForm
from my_trials.admin_access.teams.handler_team_delete import handler as delete_team_handler,   DeleteTeamForm

# ── Team member handlers ──────────────────────────────────────────────────────
from my_trials.admin_access.team_members.handler_team_member_add    import handler as add_team_member_handler,    AddTeamMemberForm
from my_trials.admin_access.team_members.handler_team_member_remove import handler as remove_team_member_handler, RemoveTeamMemberForm

# ── Permission handlers ───────────────────────────────────────────────────────
from my_trials.admin_access.components.handler_access_components_scope_get import handler as permissions_scope_handler, PermissionsScopeForm
from my_trials.admin_access.components.handler_access_components_scope_set import handler as set_permission_handler,    SetPermissionsForm

# ── Workflow handlers ─────────────────────────────────────────────────────────
from my_trials.admin_access.workflows.handler_workflow_stages_scope        import handler as workflow_stages_scope_handler,        WorkflowStagesScopeForm
from my_trials.admin_access.workflows.handler_workflow_stage_member_add    import handler as workflow_stage_member_add_handler,    WorkflowStageMemberAddForm
from my_trials.admin_access.workflows.handler_workflow_stage_member_remove    import handler as workflow_stage_member_remove_handler,    WorkflowStageMemberRemoveForm
from my_trials.admin_access.workflows.handler_workflow_stage_member_bulk_add    import handler as workflow_stage_member_bulk_add_handler,    WorkflowStageMemberBulkAddForm
from my_trials.admin_access.workflows.handler_workflow_stage_member_bulk_remove import handler as workflow_stage_member_bulk_remove_handler, WorkflowStageMemberBulkRemoveForm


access_router = APIRouter()


# ============================================================
# USER ROUTES  (User Management → KitsaAdminContext)
# ============================================================

@access_router.get("/users/list")
async def list_users(
    user_context: KitsaViewerContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID to list users for"),
):
    """
    List all users who have been granted individual access to a trial.

    - **trial_id**: Trial ID to list users for
    """
    form = ListUsersForm(
        trial_id=trial_id,
        user_id=user_context["user_id"],
        org_id=user_context["active_org_id"],
    )
    return await list_users_handler(form, db_t)


@access_router.post("/users/add")
async def add_user(
    user_data: AddUserForm,
    user_context: KitsaAdminContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """
    Grant a user individual access to a trial.
    Reactivates access if the user was previously removed.

    - **trial_id**: Trial ID
    - **target_user_id**: User ID to grant access to
    - **target_org_id**: Organization ID of the user
    - **access_level**: view | member | admin | deny
    - **role**: Optional role label
    - **is_owner**: Whether to make this user a trial owner
    """
    user_data.user_id = user_context["user_id"]
    user_data.org_id = user_context["active_org_id"]
    return await add_user_handler(user_data, db_t)


@access_router.delete("/users/remove")
async def remove_user(
    user_data: RemoveUserForm,
    user_context: KitsaAdminContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """
    Revoke a user's individual access to a trial (soft delete).

    - **trial_id**: Trial ID
    - **target_user_id**: User ID to revoke
    - **target_org_id**: Organization ID of the user
    """
    user_data.user_id = user_context["user_id"]
    user_data.org_id = user_context["active_org_id"]
    return await remove_user_handler(user_data, db_t)


# ============================================================
# TEAM ROUTES  (Write → KitsaMemberContext, Read → KitsaViewerContext)
# ============================================================

@access_router.post("/teams/create")
async def create_team(
    team_data: CreateTeamForm,
    user_context: KitsaMemberContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """
    Create a new team for a trial.

    - **trial_id**: Trial ID
    - **name**: Team name (unique within the trial)
    - **description**: Optional description
    """
    team_data.user_id = user_context["user_id"]
    team_data.org_id = user_context["active_org_id"]
    return await create_team_handler(team_data, db_t)


@access_router.get("/teams/list")
async def list_teams(
    user_context: KitsaViewerContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID to list teams for"),
    include_members: bool = Query(False, description="Include member list in each team"),
):
    """
    List all teams for a trial.

    - **trial_id**: Trial ID
    - **include_members**: Whether to include each team's member list
    """
    form = ListTeamsForm(
        trial_id=trial_id,
        include_members=include_members,
        user_id=user_context["user_id"],
        org_id=user_context["active_org_id"],
    )
    return await list_teams_handler(form, db_t)


@access_router.get("/teams/{team_id}")
async def get_team(
    team_id: int,
    user_context: KitsaViewerContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID"),
):
    """
    Get a team with its full member list.

    - **team_id**: Team ID
    - **trial_id**: Trial ID
    """
    form = TeamDetailForm(
        trial_id=trial_id,
        team_id=team_id,
        user_id=user_context["user_id"],
        org_id=user_context["active_org_id"],
    )
    return await get_team_handler(form, db_t)


@access_router.put("/teams/{team_id}")
async def update_team(
    team_id: int,
    team_data: UpdateTeamForm,
    user_context: KitsaMemberContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """
    Update team name and/or description.

    - **team_id**: Team ID
    - **name**: Optional new name
    - **description**: Optional new description
    """
    team_data.team_id = team_id
    team_data.user_id = user_context["user_id"]
    team_data.org_id = user_context["active_org_id"]
    return await update_team_handler(team_data, db_t)


@access_router.delete("/teams/{team_id}")
async def delete_team(
    team_id: int,
    user_context: KitsaMemberContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID"),
):
    """
    Soft-delete a team.

    - **team_id**: Team ID to delete
    - **trial_id**: Trial ID
    """
    form = DeleteTeamForm(
        trial_id=trial_id,
        team_id=team_id,
        user_id=user_context["user_id"],
        org_id=user_context["active_org_id"],
    )
    return await delete_team_handler(form, db_t)


# ============================================================
# TEAM MEMBER ROUTES  (Write → KitsaMemberContext)
# ============================================================

@access_router.post("/teams/{team_id}/members/add")
async def add_team_member(
    team_id: int,
    member_data: AddTeamMemberForm,
    user_context: KitsaMemberContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """
    Add a user to a team.

    - **team_id**: Team ID
    - **trial_id**: Trial ID
    - **target_user_id**: User ID to add
    - **target_org_id**: Organization ID of the user being added
    """
    member_data.team_id = team_id
    member_data.user_id = user_context["user_id"]
    member_data.org_id = user_context["active_org_id"]
    return await add_team_member_handler(member_data, db_t)


@access_router.delete("/teams/{team_id}/members/remove")
async def remove_team_member(
    team_id: int,
    member_data: RemoveTeamMemberForm,
    user_context: KitsaMemberContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """
    Remove a user from a team.

    - **team_id**: Team ID
    - **trial_id**: Trial ID
    - **target_user_id**: User ID to remove
    - **target_org_id**: Organization ID of the user being removed
    """
    member_data.team_id = team_id
    member_data.user_id = user_context["user_id"]
    member_data.org_id = user_context["active_org_id"]
    return await remove_team_member_handler(member_data, db_t)


# ============================================================
# PERMISSIONS ROUTES  (Read → KitsaViewerContext, Write → KitsaMemberContext)
# ============================================================

@access_router.get("/permissions/scope")
async def get_permissions_scope(
    user_context: KitsaViewerContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID"),
    target_user_id: Optional[int] = Query(None, description="User ID whose permissions to view"),
    target_org_id: Optional[int] = Query(None, description="Org ID of the target user"),
    target_team_id: Optional[int] = Query(None, description="Team ID whose permissions to view"),
):
    """
    Get the full permissions-by-scope table for a user or team.
    Returns the hierarchy: Entire Trial → Module → Deliverable → Section,
    each with the currently assigned access level (VIEW/MEMBER/ADMIN/DENY/null).

    Provide either **target_user_id + target_org_id** OR **target_team_id**.

    - **trial_id**: Trial ID
    - **target_user_id**: User ID to inspect
    - **target_org_id**: Org ID of that user
    - **target_team_id**: Team ID to inspect
    """
    form = PermissionsScopeForm(
        trial_id=trial_id,
        target_user_id=target_user_id,
        target_org_id=target_org_id,
        target_team_id=target_team_id,
        user_id=user_context["user_id"],
        org_id=user_context["active_org_id"],
    )
    return await permissions_scope_handler(form, db_t)


@access_router.post("/permissions/set")
async def set_permission(
    permission_data: SetPermissionsForm,
    user_context: KitsaMemberContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """
    Batch-update permissions for a user or team across all hierarchy levels in one transaction.
    Pass the full component list returned by GET /permissions/scope with updated access_level values.
    Set **access_level=null** on any component to revoke its permission.

    - **trial_id**: Trial ID
    - **components**: List of components with desired access levels (same shape as scope response)
    - **target_user_id** + **target_org_id**: for user permissions
    - **target_team_id**: for team permissions
    """
    permission_data.user_id = user_context["user_id"]
    permission_data.org_id = user_context["active_org_id"]
    permission_data.caller_is_kitsa_admin = is_kitsa_admin(user_context)
    return await set_permission_handler(permission_data, db_t)


# ============================================================
# WORKFLOW STAGE ROUTES
# ============================================================

@access_router.get("/workflows/stages")
async def get_workflow_stages_scope(
    user_context: KitsaViewerContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    trial_id: int = Query(..., description="Trial ID"),
    module_ids: Optional[list[int]] = Query(None, description="Filter by module IDs"),
    deliverable_ids: Optional[list[int]] = Query(None, description="Filter by deliverable IDs"),
    section_ids: Optional[list[int]] = Query(None, description="Filter by section IDs"),
    stage_ids: Optional[list[int]] = Query(None, description="Filter by stage IDs"),
):
    """
    List all workflow stages for a trial with their full hierarchy context
    (Module → Deliverable → Section → Stage) and currently assigned members.

    - **trial_id**: Trial ID
    """
    form = WorkflowStagesScopeForm(
        trial_id=trial_id,
        user_id=user_context["user_id"],
        org_id=user_context["active_org_id"],
        module_ids=module_ids,
        deliverable_ids=deliverable_ids,
        section_ids=section_ids,
        stage_ids=stage_ids,
    )
    return await workflow_stages_scope_handler(form, db_t)


@access_router.post("/workflows/stages/{stage_id}/members/add")
async def add_workflow_stage_member(
    stage_id: int,
    member_data: WorkflowStageMemberAddForm,
    user_context: KitsaMemberContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """
    Assign one or more users to a workflow stage.
    Reactivates prior assignments if a user was previously removed.

    - **stage_id**: Stage ID (path param)
    - **trial_id**: Trial ID
    - **members**: List of `{ user_id, org_id }` objects
    """
    member_data.stage_id = stage_id
    member_data.user_id = user_context["user_id"]
    member_data.org_id = user_context["active_org_id"]
    return await workflow_stage_member_add_handler(member_data, db_t)


@access_router.delete("/workflows/stages/{stage_id}/members/remove")
async def remove_workflow_stage_member(
    stage_id: int,
    member_data: WorkflowStageMemberRemoveForm,
    user_context: KitsaMemberContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """
    Remove one or more users from a workflow stage (soft delete).

    - **stage_id**: Stage ID (path param)
    - **trial_id**: Trial ID
    - **members**: List of `{ user_id, org_id }` objects to remove
    """
    member_data.stage_id = stage_id
    member_data.user_id = user_context["user_id"]
    member_data.org_id = user_context["active_org_id"]
    return await workflow_stage_member_remove_handler(member_data, db_t)


@access_router.post("/workflows/stages/members/bulk-add")
async def bulk_add_workflow_stage_member(
    member_data: WorkflowStageMemberBulkAddForm,
    user_context: KitsaMemberContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """
    Assign multiple users to multiple workflow stages at once.
    Reactivates prior assignments if a user was previously removed.

    - **trial_id**: Trial ID
    - **stage_ids**: List of stage IDs to assign members to
    - **members**: List of `{ user_id, org_id }` objects to assign
    """
    member_data.user_id = user_context["user_id"]
    member_data.org_id = user_context["active_org_id"]
    return await workflow_stage_member_bulk_add_handler(member_data, db_t)


@access_router.delete("/workflows/stages/members/bulk-remove")
async def bulk_remove_workflow_stage_member(
    member_data: WorkflowStageMemberBulkRemoveForm,
    user_context: KitsaMemberContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
):
    """
    Remove multiple users from multiple workflow stages at once (soft delete).

    - **trial_id**: Trial ID
    - **stage_ids**: List of stage IDs to remove members from
    - **members**: List of `{ user_id, org_id }` objects to remove
    """
    member_data.user_id = user_context["user_id"]
    member_data.org_id = user_context["active_org_id"]
    return await workflow_stage_member_bulk_remove_handler(member_data, db_t)
