"""
Handler: Set Permissions (Batch)
Accepts the full component hierarchy — same shape returned by handler_permissions_scope —
with updated access_level values, and applies all changes in a single transaction.

Workflow:
  1. Frontend calls handler_permissions_scope → gets the full component list
  2. User edits access levels on the UI (Cancel = no API call, changes discarded)
  3. User clicks Save → frontend POSTs the modified component list back here
  4. Backend applies all changes atomically

- access_level: "view" | "member" | "admin" | "deny"  (null = revoke / no explicit permission)
- Provide (target_user_id + target_org_id) for user permissions
- Provide target_team_id for team permissions
"""

from pydantic import BaseModel, Field
from typing import Optional, Literal
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_

from common.models.api_models import StandardResponse, ResponseStatus
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials._main.my_trial_user_access import (
    MyTrialUser,
    MyTrialUserTrialAccess,
    MyTrialUserModuleAccess,
    MyTrialUserDeliverableAccess,
    MyTrialUserSectionAccess,
)
from common.sqlalchemy_models.my_trials._main.my_trial_team_access import (
    MyTrialTeamTrialAccess,
    MyTrialTeamModuleAccess,
    MyTrialTeamDeliverableAccess,
    MyTrialTeamSectionAccess,
)


ComponentType = Literal["trial", "module", "deliverable", "section"]
AccessLevelType = Literal["view", "member", "admin", "deny"]


class PermissionComponent(BaseModel):
    """
    A single row from the scope hierarchy — same shape as handler_permissions_scope output.
    The frontend passes back the full list with updated access_level values.
    """
    component_type: ComponentType
    component_id: int
    access_level: Optional[AccessLevelType] = Field(
        None, description="Desired access level. Pass null to revoke any explicit permission."
    )
    parent_id: Optional[int] = Field(
        None,
        description=(
            "Parent component ID (from scope output). "
            "Required for deliverable (parent = module_id) and section (parent = deliverable_id). "
            "Used to derive FK columns without extra DB queries."
        )
    )


class SetPermissionsForm(BaseModel):
    """
    Batch permission update form.
    Pass the same component list returned by handler_permissions_scope, with updated access_level fields.
    Provide either (target_user_id + target_org_id) OR target_team_id.
    """
    trial_id: int = Field(..., description="Trial ID")
    components: list[PermissionComponent] = Field(..., description="Full component hierarchy with desired access levels")

    # Target: user or team
    target_user_id: Optional[int] = Field(None, description="User ID to update permissions for")
    target_org_id: Optional[int] = Field(None, description="Org ID of the target user")
    target_team_id: Optional[int] = Field(None, description="Team ID to update permissions for")

    # Set by the route from JWT — not sent by the client
    caller_is_kitsa_admin: bool = False

    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: SetPermissionsForm, db: AsyncSession) -> StandardResponse:
    """
    Apply a batch of permission changes in a single transaction.

    For each component in the list:
    - access_level is set     → upsert the permission record (create or update)
    - access_level is null    → revoke (delete or soft-delete) the permission record

    Parent IDs from the component list are used to derive the required FK columns
    (module_id for deliverables, deliverable_id + module_id for sections),
    so no extra DB lookups are needed.

    Args:
        form: Batch permission form with full component list
        db: Database session

    Returns:
        StandardResponse with a summary of changes applied
    """
    if not form.target_user_id and not form.target_team_id:
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message="Either target_user_id or target_team_id must be provided",
            data=None
        )

    if not form.components:
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message="components list is empty — nothing to update",
            data=None
        )

    is_team = form.target_team_id is not None

    # Guard: user must already be an active member of the trial before receiving any access
    if not is_team and form.target_user_id:
        member_result = await db.execute(
            select(MyTrialUser).where(
                MyTrialUser.trial_id == form.trial_id,
                MyTrialUser.user_id == form.target_user_id,
                MyTrialUser.org_id == form.target_org_id,
                MyTrialUser.is_active == True,
            )
        )
        if member_result.scalar_one_or_none() is None:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="User is not an active member of this trial. Add them via the user registry first.",
                data=None
            )

    # ── DENY-removal guard ────────────────────────────────────────────────────
    # DENY is a hard lock. Only Kitsa admins are allowed to remove it.
    # Pre-check: find any component being changed AWAY from DENY (new value != "deny")
    # that currently holds an active DENY in the DB.
    if not form.caller_is_kitsa_admin:
        blocked = await _find_deny_removals(form, is_team, db)
        if blocked:
            component_list = ", ".join(f"{t}:{cid}" for t, cid in blocked)
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=(
                    f"Only Kitsa admins can remove a DENY permission. "
                    f"Blocked components (type:id): {component_list}"
                ),
                data=None,
            )
    # ── End DENY-removal guard ────────────────────────────────────────────────

    # Build parent-ID lookup maps from the components list so we can derive
    # module_id / deliverable_id for deeper levels without extra DB queries.
    # Keep separate maps to avoid ID collisions between component types.
    deliverable_parent_map: dict[int, Optional[int]] = {
        c.component_id: c.parent_id
        for c in form.components
        if c.component_type == "deliverable"
    }
    section_parent_map: dict[int, Optional[int]] = {
        c.component_id: c.parent_id
        for c in form.components
        if c.component_type == "section"
    }

    granted = 0
    revoked = 0

    try:
        for component in form.components:
            ctype = component.component_type
            cid = component.component_id
            access_level = component.access_level

            if ctype == "trial":
                await _upsert_or_revoke(
                    db=db,
                    is_team=is_team,
                    access_level=access_level,
                    user_model=MyTrialUserTrialAccess,
                    team_model=MyTrialTeamTrialAccess,
                    user_filter=lambda m, uid=form.target_user_id, oid=form.target_org_id: (
                        m.trial_id == form.trial_id,
                        m.user_id == uid,
                        m.org_id == oid,
                    ),
                    team_filter=lambda m, tid=form.target_team_id: (
                        m.trial_id == form.trial_id,
                        m.team_id == tid,
                    ),
                    create_user_kwargs=dict(
                        trial_id=form.trial_id,
                        user_id=form.target_user_id,
                        org_id=form.target_org_id,
                        access_level=access_level,
                        granted_by_user_id=form.user_id,
                        is_active=True,
                    ),
                    create_team_kwargs=dict(
                        trial_id=form.trial_id,
                        team_id=form.target_team_id,
                        access_level=access_level,
                        granted_by_user_id=form.user_id,
                        is_active=True,
                    ),
                )

            elif ctype == "module":
                await _upsert_or_revoke(
                    db=db,
                    is_team=is_team,
                    access_level=access_level,
                    user_model=MyTrialUserModuleAccess,
                    team_model=MyTrialTeamModuleAccess,
                    user_filter=lambda m, uid=form.target_user_id, oid=form.target_org_id: (
                        m.module_id == cid,
                        m.user_id == uid,
                        m.org_id == oid,
                    ),
                    team_filter=lambda m, tid=form.target_team_id: (
                        m.module_id == cid,
                        m.team_id == tid,
                    ),
                    create_user_kwargs=dict(
                        trial_id=form.trial_id,
                        module_id=cid,
                        user_id=form.target_user_id,
                        org_id=form.target_org_id,
                        access_level=access_level,
                        granted_by_user_id=form.user_id,
                        is_active=True,
                    ),
                    create_team_kwargs=dict(
                        trial_id=form.trial_id,
                        module_id=cid,
                        team_id=form.target_team_id,
                        access_level=access_level,
                        granted_by_user_id=form.user_id,
                        is_active=True,
                    ),
                )

            elif ctype == "deliverable":
                module_id = deliverable_parent_map.get(cid)  # parent_id of a deliverable = module_id
                await _upsert_or_revoke(
                    db=db,
                    is_team=is_team,
                    access_level=access_level,
                    user_model=MyTrialUserDeliverableAccess,
                    team_model=MyTrialTeamDeliverableAccess,
                    user_filter=lambda m, uid=form.target_user_id, oid=form.target_org_id: (
                        m.deliverable_id == cid,
                        m.user_id == uid,
                        m.org_id == oid,
                    ),
                    team_filter=lambda m, tid=form.target_team_id: (
                        m.deliverable_id == cid,
                        m.team_id == tid,
                    ),
                    create_user_kwargs=dict(
                        trial_id=form.trial_id,
                        module_id=module_id,
                        deliverable_id=cid,
                        user_id=form.target_user_id,
                        org_id=form.target_org_id,
                        access_level=access_level,
                        granted_by_user_id=form.user_id,
                        is_active=True,
                    ),
                    create_team_kwargs=dict(
                        trial_id=form.trial_id,
                        module_id=module_id,
                        deliverable_id=cid,
                        team_id=form.target_team_id,
                        access_level=access_level,
                        granted_by_user_id=form.user_id,
                        is_active=True,
                    ),
                )

            elif ctype == "section":
                deliverable_id = section_parent_map.get(cid)              # parent_id of a section = deliverable_id
                module_id = deliverable_parent_map.get(deliverable_id)    # parent_id of that deliverable = module_id
                await _upsert_or_revoke(
                    db=db,
                    is_team=is_team,
                    access_level=access_level,
                    user_model=MyTrialUserSectionAccess,
                    team_model=MyTrialTeamSectionAccess,
                    user_filter=lambda m, uid=form.target_user_id, oid=form.target_org_id: (
                        m.section_id == cid,
                        m.user_id == uid,
                        m.org_id == oid,
                    ),
                    team_filter=lambda m, tid=form.target_team_id: (
                        m.section_id == cid,
                        m.team_id == tid,
                    ),
                    create_user_kwargs=dict(
                        trial_id=form.trial_id,
                        module_id=module_id,
                        deliverable_id=deliverable_id,
                        section_id=cid,
                        user_id=form.target_user_id,
                        org_id=form.target_org_id,
                        access_level=access_level,
                        granted_by_user_id=form.user_id,
                        is_active=True,
                    ),
                    create_team_kwargs=dict(
                        trial_id=form.trial_id,
                        module_id=module_id,
                        deliverable_id=deliverable_id,
                        section_id=cid,
                        team_id=form.target_team_id,
                        access_level=access_level,
                        granted_by_user_id=form.user_id,
                        is_active=True,
                    ),
                )

            if access_level:
                granted += 1
            else:
                revoked += 1

        await db.commit()

        # Invalidate stale Redis cache so permission changes take effect immediately
        checker = PermissionChecker(db)
        if form.target_user_id and form.target_org_id:
            await checker.invalidate_user_cache(form.target_user_id, form.target_org_id, trial_id=form.trial_id)
            await checker.invalidate_org_cache(form.target_org_id)
        elif form.target_team_id:
            await checker.invalidate_team_cache(form.target_team_id, trial_id=form.trial_id)

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Permissions updated: {granted} granted/updated, {revoked} revoked",
            data={
                "trial_id": form.trial_id,
                "target_user_id": form.target_user_id,
                "target_org_id": form.target_org_id,
                "target_team_id": form.target_team_id,
                "granted": granted,
                "revoked": revoked,
                "total": granted + revoked,
            }
        )

    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to update permissions: {str(e)}",
            data=None
        )


# ── DENY-REMOVAL DETECTOR ─────────────────────────────────────────────────────

async def _find_deny_removals(
    form: "SetPermissionsForm",
    is_team: bool,
    db: AsyncSession,
) -> list[tuple[str, int]]:
    """
    Return a list of (component_type, component_id) tuples that currently hold
    an active DENY and are being set to something other than \"deny\" (or revoked).

    Only called when caller_is_kitsa_admin is False. Batches all lookups by
    component type to avoid N+1 queries.
    """
    # Split components being changed away from DENY by type
    candidates: dict[str, list[int]] = {
        "trial": [], "module": [], "deliverable": [], "section": []
    }
    for c in form.components:
        if c.access_level != "deny":  # being set to something else, or revoked (None)
            candidates[c.component_type].append(c.component_id)

    blocked: list[tuple[str, int]] = []

    async def _check_deny(model_user, model_team, id_col_user, id_col_team, ctype: str, ids: list[int]):
        if not ids:
            return
        if is_team:
            rows = (await db.execute(
                select(id_col_team).where(
                    id_col_team.in_(ids),
                    model_team.team_id == form.target_team_id,
                    model_team.access_level == "deny",
                    model_team.is_active == True,
                )
            )).scalars().all()
        else:
            rows = (await db.execute(
                select(id_col_user).where(
                    id_col_user.in_(ids),
                    model_user.user_id == form.target_user_id,
                    model_user.org_id == form.target_org_id,
                    model_user.access_level == "deny",
                    model_user.is_active == True,
                )
            )).scalars().all()
        blocked.extend((ctype, row) for row in rows)

    await _check_deny(
        MyTrialUserTrialAccess, MyTrialTeamTrialAccess,
        MyTrialUserTrialAccess.trial_id, MyTrialTeamTrialAccess.trial_id,
        "trial", candidates["trial"],
    )
    await _check_deny(
        MyTrialUserModuleAccess, MyTrialTeamModuleAccess,
        MyTrialUserModuleAccess.module_id, MyTrialTeamModuleAccess.module_id,
        "module", candidates["module"],
    )
    await _check_deny(
        MyTrialUserDeliverableAccess, MyTrialTeamDeliverableAccess,
        MyTrialUserDeliverableAccess.deliverable_id, MyTrialTeamDeliverableAccess.deliverable_id,
        "deliverable", candidates["deliverable"],
    )
    await _check_deny(
        MyTrialUserSectionAccess, MyTrialTeamSectionAccess,
        MyTrialUserSectionAccess.section_id, MyTrialTeamSectionAccess.section_id,
        "section", candidates["section"],
    )

    return blocked


# ── SHARED UPSERT/REVOKE HELPER ───────────────────────────────────────────────

async def _upsert_or_revoke(
    db: AsyncSession,
    is_team: bool,
    access_level: Optional[str],
    user_model,
    team_model,
    user_filter,
    team_filter,
    create_user_kwargs: dict,
    create_team_kwargs: dict,
):
    """
    For a single component + principal (user or team):
    - access_level provided  → upsert (update if exists, create if not)
    - access_level is None   → revoke (soft-delete for users, hard-delete for teams)
    """
    if is_team:
        model = team_model
        filters = team_filter(model)
        create_kwargs = create_team_kwargs
    else:
        model = user_model
        filters = user_filter(model)
        create_kwargs = create_user_kwargs

    res = await db.execute(select(model).where(*filters))
    existing = res.scalar_one_or_none()

    if access_level is None:
        # Revoke
        if existing:
            if is_team:
                await db.delete(existing)
            else:
                existing.is_active = False
    else:
        # Grant / update
        if existing:
            existing.access_level = access_level
            existing.is_active = True
        else:
            db.add(model(**create_kwargs))


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    # Simulates frontend POSTing back the scope output after user edits
    request = SetPermissionsForm(
        trial_id=2,
        target_user_id=1,
        target_org_id=1,
        user_id=1,
        org_id=1,
        components=[
            PermissionComponent(component_type="trial",       component_id=2,  parent_id=None, access_level="admin"),
            # PermissionComponent(component_type="module",      component_id=15, parent_id=4,    access_level=None),
            # PermissionComponent(component_type="deliverable", component_id=19, parent_id=15,   access_level="deny"),
            # PermissionComponent(component_type="deliverable", component_id=18, parent_id=15,   access_level=None),
            # PermissionComponent(component_type="section",     component_id=17, parent_id=18,   access_level=None),
            # PermissionComponent(component_type="module",      component_id=16, parent_id=4,    access_level=None),
            # PermissionComponent(component_type="module",      component_id=14, parent_id=4,    access_level=None),
        ]
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
