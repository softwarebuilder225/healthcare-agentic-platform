"""
Handler: Get Workflow Stages Scope
Returns all workflow stages for a trial with their full hierarchy
(Module → Deliverable → Section → Stage) and currently assigned members.

This powers the "Workflows" table shown in the Access screen, parallel to the
"Permissions by Scope" table on the Permissions tab.

Performance: 2 queries total —
  1. One LEFT JOIN across Stage / Section / Deliverable / Module
  2. One bulk fetch of all active stage-access rows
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
    MyTrialStage,
)
from common.sqlalchemy_models.my_trials._main.my_trial_user_access import (
    MyTrialUserStageAccess,
)
from common.sqlalchemy_models.user.user import User
from common.sqlalchemy_models.user.org import Organization


class WorkflowStagesScopeForm(BaseModel):
    """Form for fetching the workflow stages scope table for a trial."""
    trial_id: int = Field(..., description="Trial ID")
    user_id: Optional[int] = None
    org_id: Optional[int] = None
    module_ids: Optional[list[int]] = None
    deliverable_ids: Optional[list[int]] = None
    section_ids: Optional[list[int]] = None
    stage_ids: Optional[list[int]] = None


async def handler(form: WorkflowStagesScopeForm, db: AsyncSession) -> StandardResponse:
    """
    Build the full workflow stages scope table for a trial.

    Returns a flat list of all stages ordered by hierarchy:
      Module → Deliverable → Section → Stage

    Each stage includes:
      - Its full hierarchy context (module, deliverable, section names/IDs)
      - The list of currently assigned members (from my_trial_user_stage_access)
      - Approver configuration (min_approvers, max_approvers, is_required, can_skip)

    Uses bulk queries — fetches all components and all access rows in a
    small fixed number of queries regardless of trial size.

    Args:
        form: Workflow stages scope form data
        db: Database session

    Returns:
        StandardResponse with list of stages and their assigned members
    """
    try:
        # ── QUERY 1: single LEFT JOIN across the full hierarchy ───────────────
        # Stage is the driving table; Section / Deliverable / Module are joined
        # so we get their names in one round-trip.
        Section = aliased(MyTrialSection, flat=True)
        Deliverable = aliased(MyTrialDeliverable, flat=True)
        Module = aliased(MyTrialModule, flat=True)

        stmt = (
            select(
                MyTrialStage,
                Section.section_name,
                Deliverable.deliverable_name,
                Module.module_name,
            )
            .join(Section,     MyTrialStage.section_id     == Section.id,     isouter=True)
            .join(Deliverable, MyTrialStage.deliverable_id == Deliverable.id, isouter=True)
            .join(Module,      MyTrialStage.module_id      == Module.id,      isouter=True)
            .where(MyTrialStage.trial_id == form.trial_id)
        )
        if form.module_ids:
            stmt = stmt.where(MyTrialStage.module_id.in_(form.module_ids))
        if form.deliverable_ids:
            stmt = stmt.where(MyTrialStage.deliverable_id.in_(form.deliverable_ids))
        if form.section_ids:
            stmt = stmt.where(MyTrialStage.section_id.in_(form.section_ids))
        if form.stage_ids:
            stmt = stmt.where(MyTrialStage.id.in_(form.stage_ids))
        stmt = stmt.order_by(
            Module.sequence_order.nullslast(),      Module.module_name,
            Deliverable.sequence_order.nullslast(), Deliverable.deliverable_name,
            Section.sequence_order.nullslast(),     Section.section_name,
            MyTrialStage.sequence_order.nullslast(), MyTrialStage.stage_name,
        )
        rows = (await db.execute(stmt)).all()

        stage_ids = [row[0].id for row in rows]

        # ── QUERY 2: all active stage-access rows for this trial ──────────────
        stage_members_map: dict[int, list] = {}
        if stage_ids:
            access_rows = (await db.execute(
                select(MyTrialUserStageAccess, User, Organization)
                .join(User, User.id == MyTrialUserStageAccess.user_id)
                .join(Organization, Organization.id == MyTrialUserStageAccess.org_id)
                .where(
                    MyTrialUserStageAccess.stage_id.in_(stage_ids),
                    MyTrialUserStageAccess.is_active == True,
                )
            )).all()
            for row, user, org in access_rows:
                stage_members_map.setdefault(row.stage_id, []).append({
                    "user_id": row.user_id,
                    "org_id": row.org_id,
                    "org_name": org.name,
                    "email": user.email,
                    "name": user.name,
                    "full_name": user.name or user.email,
                    "access_level": row.access_level.value if row.access_level else None,
                    "role": row.role,
                    "granted_at": row.granted_at.isoformat() if row.granted_at else None,
                })

        # ── BUILD RESPONSE ────────────────────────────────────────────────────
        stage_list = []
        for stage, section_name, deliverable_name, module_name in rows:
            assigned_members = stage_members_map.get(stage.id, [])
            stage_list.append({
                "workflow_id": stage.workflow_id,

                "stage_id": stage.id,
                "stage_type": stage.stage_type,
                "stage_name": stage.stage_name,
                "stage_description": stage.stage_description,
                "sequence_order": stage.sequence_order,

                # Hierarchy context
                "section_id": stage.section_id,
                "section_name": section_name,
                "deliverable_id": stage.deliverable_id,
                "deliverable_name": deliverable_name,
                "module_id": stage.module_id,
                "module_name": module_name,

                # Assigned members
                "assigned_members": assigned_members,
                "member_count": len(assigned_members),
            })

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(stage_list)} workflow stage(s)",
            data={
                "trial_id": form.trial_id,
                "stages": stage_list,
                "total": len(stage_list),
            }
        )

    except Exception as e:
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to get workflow stages scope: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = WorkflowStagesScopeForm(
        trial_id=1,
        user_id=1,
        org_id=1,
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
