"""
Handler: Get Permissions by Scope
Returns the full component hierarchy (Trial → Module → Deliverable → Section)
with the current permission level for a target user OR team.

This powers the "Permissions by Scope" table shown in the Access screen.

Performance: uses bulk queries (one per permission table) instead of N+1 queries.
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import aliased

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import (
    MyTrialModule,
    MyTrialDeliverable,
    MyTrialSection,
)
from common.sqlalchemy_models.my_trials._main.my_trial_user_access import (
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


class PermissionsScopeForm(BaseModel):
    """
    Form for fetching permissions-by-scope table.
    Provide either (target_user_id + target_org_id) OR target_team_id — not both.
    """
    trial_id: int = Field(..., description="Trial ID")

    # Target: user or team
    target_user_id: Optional[int] = Field(None, description="User ID whose permissions to retrieve")
    target_org_id: Optional[int] = Field(None, description="Org ID of the target user (required when target_user_id is set)")
    target_team_id: Optional[int] = Field(None, description="Team ID whose permissions to retrieve")

    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: PermissionsScopeForm, db: AsyncSession) -> StandardResponse:
    """
    Build the full permissions-by-scope table for a user or team.

    Returns a flat list of components ordered by hierarchy:
      - Entire Trial  (depth=0)
      - Module        (depth=1)
      - Deliverable   (depth=2)
      - Section       (depth=3)

    Each component includes the current access_level (or null if no explicit permission).

    Uses bulk queries — fetches all components and all permission rows in a
    small fixed number of queries regardless of trial size.

    Args:
        form: Permissions scope form data
        db: Database session

    Returns:
        StandardResponse with list of scope elements and permissions
    """
    if not form.target_user_id and not form.target_team_id:
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message="Either target_user_id or target_team_id must be provided",
            data=None
        )

    is_team = form.target_team_id is not None

    try:
        # ── QUERY 1: single LEFT JOIN for the full component hierarchy ─────────
        Deliverable = aliased(MyTrialDeliverable, flat=True)
        Section     = aliased(MyTrialSection,     flat=True)

        rows = (await db.execute(
            select(MyTrialModule, Deliverable, Section)
            .join(Deliverable, Deliverable.module_id      == MyTrialModule.id, isouter=True)
            .join(Section,     Section.deliverable_id     == Deliverable.id,   isouter=True)
            .where(MyTrialModule.trial_id == form.trial_id)
            .order_by(
                MyTrialModule.sequence_order.nullslast(),  MyTrialModule.module_name,
                Deliverable.sequence_order.nullslast(),    Deliverable.deliverable_name,
                Section.sequence_order.nullslast(),        Section.section_name,
            )
        )).all()

        # Deduplicate parent rows and build child-index dicts in one pass
        seen_modules:      set = set()
        seen_deliverables: set = set()
        seen_sections:     set = set()
        modules_ordered:      list = []
        deliverables_by_module:  dict[int, list] = {}
        sections_by_deliverable: dict[int, list] = {}

        for module, deliverable, section in rows:
            if module.id not in seen_modules:
                seen_modules.add(module.id)
                modules_ordered.append(module)
            if deliverable is not None and deliverable.id not in seen_deliverables:
                seen_deliverables.add(deliverable.id)
                deliverables_by_module.setdefault(module.id, []).append(deliverable)
            if section is not None and section.id not in seen_sections:
                seen_sections.add(section.id)
                sections_by_deliverable.setdefault(deliverable.id, []).append(section)

        module_ids      = list(seen_modules)
        deliverable_ids = list(seen_deliverables)
        section_ids     = list(seen_sections)

        # ── QUERIES 2–5: permission rows for this user/team ───────────────────
        if is_team:
            tid = form.target_team_id

            trial_perm_row = (await db.execute(
                select(MyTrialTeamTrialAccess).where(
                    MyTrialTeamTrialAccess.trial_id == form.trial_id,
                    MyTrialTeamTrialAccess.team_id == tid,
                    MyTrialTeamTrialAccess.is_active == True
                )
            )).scalar_one_or_none()
            trial_access = trial_perm_row.access_level.value if trial_perm_row and trial_perm_row.access_level else None

            module_access_map: dict = {}
            if module_ids:
                module_access_map = {
                    r.module_id: r.access_level.value
                    for r in (await db.execute(
                        select(MyTrialTeamModuleAccess).where(
                            MyTrialTeamModuleAccess.team_id == tid,
                            MyTrialTeamModuleAccess.module_id.in_(module_ids),
                            MyTrialTeamModuleAccess.is_active == True
                        )
                    )).scalars().all()
                    if r.access_level
                }

            deliverable_access_map: dict = {}
            if deliverable_ids:
                deliverable_access_map = {
                    r.deliverable_id: r.access_level.value
                    for r in (await db.execute(
                        select(MyTrialTeamDeliverableAccess).where(
                            MyTrialTeamDeliverableAccess.team_id == tid,
                            MyTrialTeamDeliverableAccess.deliverable_id.in_(deliverable_ids),
                            MyTrialTeamDeliverableAccess.is_active == True
                        )
                    )).scalars().all()
                    if r.access_level
                }

            section_access_map: dict = {}
            if section_ids:
                section_access_map = {
                    r.section_id: r.access_level.value
                    for r in (await db.execute(
                        select(MyTrialTeamSectionAccess).where(
                            MyTrialTeamSectionAccess.team_id == tid,
                            MyTrialTeamSectionAccess.section_id.in_(section_ids),
                            MyTrialTeamSectionAccess.is_active == True
                        )
                    )).scalars().all()
                    if r.access_level
                }

        else:
            uid = form.target_user_id
            oid = form.target_org_id

            trial_perm_row = (await db.execute(
                select(MyTrialUserTrialAccess).where(
                    MyTrialUserTrialAccess.trial_id == form.trial_id,
                    MyTrialUserTrialAccess.user_id == uid,
                    MyTrialUserTrialAccess.org_id == oid,
                    MyTrialUserTrialAccess.is_active == True
                )
            )).scalar_one_or_none()
            trial_access = trial_perm_row.access_level.value if trial_perm_row and trial_perm_row.access_level else None

            module_access_map = {}
            if module_ids:
                module_access_map = {
                    r.module_id: r.access_level.value
                    for r in (await db.execute(
                        select(MyTrialUserModuleAccess).where(
                            MyTrialUserModuleAccess.user_id == uid,
                            MyTrialUserModuleAccess.org_id == oid,
                            MyTrialUserModuleAccess.module_id.in_(module_ids),
                            MyTrialUserModuleAccess.is_active == True
                        )
                    )).scalars().all()
                    if r.access_level
                }

            deliverable_access_map = {}
            if deliverable_ids:
                deliverable_access_map = {
                    r.deliverable_id: r.access_level.value
                    for r in (await db.execute(
                        select(MyTrialUserDeliverableAccess).where(
                            MyTrialUserDeliverableAccess.user_id == uid,
                            MyTrialUserDeliverableAccess.org_id == oid,
                            MyTrialUserDeliverableAccess.deliverable_id.in_(deliverable_ids),
                            MyTrialUserDeliverableAccess.is_active == True
                        )
                    )).scalars().all()
                    if r.access_level
                }

            section_access_map = {}
            if section_ids:
                section_access_map = {
                    r.section_id: r.access_level.value
                    for r in (await db.execute(
                        select(MyTrialUserSectionAccess).where(
                            MyTrialUserSectionAccess.user_id == uid,
                            MyTrialUserSectionAccess.org_id == oid,
                            MyTrialUserSectionAccess.section_id.in_(section_ids),
                            MyTrialUserSectionAccess.is_active == True
                        )
                    )).scalars().all()
                    if r.access_level
                }

        # ── BUILD FLAT HIERARCHY ──────────────────────────────────────────────
        components = []

        # Trial row
        components.append({
            "component_type": "trial",
            "component_id": form.trial_id,
            "component_name": "Entire Trial",
            "parent_id": None,
            "depth": 0,
            "access_level": trial_access
        })

        for module in modules_ordered:
            components.append({
                "component_type": "module",
                "component_id": module.id,
                "component_name": module.module_name,
                "parent_id": form.trial_id,
                "depth": 1,
                "access_level": module_access_map.get(module.id)
            })

            for deliverable in deliverables_by_module.get(module.id, []):
                components.append({
                    "component_type": "deliverable",
                    "component_id": deliverable.id,
                    "component_name": deliverable.deliverable_name,
                    "parent_id": module.id,
                    "depth": 2,
                    "access_level": deliverable_access_map.get(deliverable.id)
                })

                for section in sections_by_deliverable.get(deliverable.id, []):
                    components.append({
                        "component_type": "section",
                        "component_id": section.id,
                        "component_name": section.section_name,
                        "parent_id": deliverable.id,
                        "depth": 3,
                        "access_level": section_access_map.get(section.id)
                    })

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved permissions scope with {len(components)} component(s)",
            data={
                "trial_id": form.trial_id,
                "target_user_id": form.target_user_id,
                "target_org_id": form.target_org_id,
                "target_team_id": form.target_team_id,
                "components": components,
                "total": len(components)
            }
        )

    except Exception as e:
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to get permissions scope: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    # Example: get permissions for a specific user
    request = PermissionsScopeForm(
        trial_id=1,
        target_user_id=2,
        target_org_id=1,
        user_id=1,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
