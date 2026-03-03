"""
Handler: Add Members to Workflow Stage
Assigns one or more users to a workflow stage via my_trial_user_stage_access.

Accepts a list of (user_id, org_id) pairs and upserts each one.
Reactivates a record if the user was previously removed.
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


class WorkflowStageMemberAddForm(BaseModel):
    """Form for assigning users to a workflow stage."""
    trial_id: int = Field(..., description="Trial ID")
    stage_id: int = Field(..., description="Stage ID to assign members to")
    members: list[StageMemberEntry] = Field(..., min_length=1, description="List of {user_id, org_id} objects")

    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: WorkflowStageMemberAddForm, db: AsyncSession) -> StandardResponse:
    """
    Assign one or more users to a workflow stage.
    Reactivates existing records that were previously removed.
    """
    try:
        # Verify the stage exists and belongs to this trial
        stage = (await db.execute(
            select(MyTrialStage).where(
                MyTrialStage.id == form.stage_id,
                MyTrialStage.trial_id == form.trial_id,
            )
        )).scalar_one_or_none()

        if not stage:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Stage not found for this trial",
                data=None
            )

        added = 0
        updated = 0

        for member in form.members:
            existing = (await db.execute(
                select(MyTrialUserStageAccess).where(
                    MyTrialUserStageAccess.stage_id == form.stage_id,
                    MyTrialUserStageAccess.user_id == member.user_id,
                    MyTrialUserStageAccess.org_id == member.org_id,
                )
            )).scalar_one_or_none()

            if existing:
                existing.is_active = True
                existing.granted_by_user_id = form.user_id
                updated += 1
            else:
                db.add(MyTrialUserStageAccess(
                    trial_id=form.trial_id,
                    module_id=stage.module_id,
                    deliverable_id=stage.deliverable_id,
                    section_id=stage.section_id,
                    stage_id=form.stage_id,
                    user_id=member.user_id,
                    org_id=member.org_id,
                    access_level="member",
                    role="member",
                    granted_by_user_id=form.user_id,
                    is_active=True,
                ))
                added += 1

        await db.commit()

        # Invalidate stage cache for each affected member
        checker = PermissionChecker(db)
        for member in form.members:
            await checker.invalidate_stage_cache(
                member.user_id, member.org_id, form.trial_id, section_id=stage.section_id
            )

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Stage members updated: {added} added, {updated} reactivated",
            data={
                "trial_id": form.trial_id,
                "stage_id": form.stage_id,
                "added": added,
                "updated": updated,
                "total": added + updated,
            }
        )

    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to add stage members: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = WorkflowStageMemberAddForm(
        trial_id=1,
        stage_id=1,
        members=[
            StageMemberEntry(user_id=2, org_id=1),
            StageMemberEntry(user_id=3, org_id=1),
        ],
        user_id=1,
        org_id=1,
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)

