"""
Handler: Bulk Add Members to Multiple Workflow Stages
Assigns multiple users to multiple workflow stages via my_trial_user_stage_access.

Accepts a list of members (user_id, org_id) and a list of stage_ids.
Upserts every member × stage pair. Reactivates records if previously removed.
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialStage
from common.sqlalchemy_models.my_trials._main.my_trial_user_access import MyTrialUserStageAccess


class StageMemberEntry(BaseModel):
    user_id: int
    org_id: int


class WorkflowStageMemberBulkAddForm(BaseModel):
    """Form for assigning multiple users to multiple workflow stages."""
    trial_id: int = Field(..., description="Trial ID")
    stage_ids: list[int] = Field(..., min_length=1, description="List of stage IDs to assign members to")
    members: list[StageMemberEntry] = Field(..., min_length=1, description="List of {user_id, org_id} to assign")

    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: WorkflowStageMemberBulkAddForm, db: AsyncSession) -> StandardResponse:
    """
    Assign multiple users to multiple workflow stages.
    Reactivates existing inactive records. No-ops for already-active assignments.
    """
    try:
        # Fetch all requested stages and verify they belong to this trial
        stages_result = await db.execute(
            select(MyTrialStage).where(
                MyTrialStage.id.in_(form.stage_ids),
                MyTrialStage.trial_id == form.trial_id,
            )
        )
        stages = {stage.id: stage for stage in stages_result.scalars().all()}

        missing = set(form.stage_ids) - stages.keys()
        if missing:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Stages not found for this trial: {sorted(missing)}",
                data=None
            )

        member_user_ids = [m.user_id for m in form.members]

        # Fetch all existing access records for these members × stages in one query
        existing_result = await db.execute(
            select(MyTrialUserStageAccess).where(
                MyTrialUserStageAccess.stage_id.in_(form.stage_ids),
                MyTrialUserStageAccess.user_id.in_(member_user_ids),
            )
        )
        # Key: (stage_id, user_id, org_id)
        existing_map: dict[tuple[int, int, int], MyTrialUserStageAccess] = {
            (rec.stage_id, rec.user_id, rec.org_id): rec
            for rec in existing_result.scalars().all()
        }

        added = 0
        updated = 0

        for stage_id in form.stage_ids:
            stage = stages[stage_id]
            for member in form.members:
                existing = existing_map.get((stage_id, member.user_id, member.org_id))

                if existing:
                    if not existing.is_active:
                        existing.is_active = True
                        existing.granted_by_user_id = form.user_id
                        updated += 1
                else:
                    db.add(MyTrialUserStageAccess(
                        trial_id=form.trial_id,
                        module_id=stage.module_id,
                        deliverable_id=stage.deliverable_id,
                        section_id=stage.section_id,
                        stage_id=stage_id,
                        user_id=member.user_id,
                        org_id=member.org_id,
                        access_level="member",
                        role="member",
                        granted_by_user_id=form.user_id,
                        is_active=True,
                    ))
                    added += 1

        await db.commit()

        # Invalidate stage cache — each member × each unique section_id
        checker = PermissionChecker(db)
        seen_sections = {stage.section_id for stage in stages.values()}
        for member in form.members:
            for section_id in seen_sections:
                await checker.invalidate_stage_cache(
                    member.user_id, member.org_id, form.trial_id, section_id=section_id
                )

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Stage access updated: {added} added, {updated} reactivated",
            data={
                "trial_id": form.trial_id,
                "stage_ids": form.stage_ids,
                "member_count": len(form.members),
                "added": added,
                "updated": updated,
                "total": added + updated,
            }
        )

    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to bulk add stage members: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = WorkflowStageMemberBulkAddForm(
        trial_id=9,
        stage_ids=[140, 159, 156, 157, 158, 153, 154, 155, 150, 151, 151, 147, 148, 149, 144, 145, 146, 141, 142, 143, 152],
        members=[
            StageMemberEntry(user_id=33, org_id=1),
            StageMemberEntry(user_id=61, org_id=1),
        ],
        user_id=33,
        org_id=1,
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
