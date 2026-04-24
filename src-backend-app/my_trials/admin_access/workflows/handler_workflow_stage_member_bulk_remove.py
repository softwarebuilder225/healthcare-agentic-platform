"""
Handler: Bulk Remove Members from Multiple Workflow Stages
Soft-deletes multiple users' access from multiple workflow stages (sets is_active=False).

No-ops silently for pairs where the user has no active assignment on the stage.
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials._main.my_trial_user_access import MyTrialUserStageAccess


class StageMemberEntry(BaseModel):
    user_id: int
    org_id: int


class WorkflowStageMemberBulkRemoveForm(BaseModel):
    """Form for removing multiple users from multiple workflow stages."""
    trial_id: int = Field(..., description="Trial ID")
    stage_ids: list[int] = Field(..., min_length=1, description="List of stage IDs to remove members from")
    members: list[StageMemberEntry] = Field(..., min_length=1, description="List of {user_id, org_id} to remove")

    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: WorkflowStageMemberBulkRemoveForm, db: AsyncSession) -> StandardResponse:
    """
    Remove multiple users from multiple workflow stages (soft delete).
    No-ops silently for pairs with no active assignment.
    """
    try:
        member_user_ids = [m.user_id for m in form.members]

        # Fetch all active access records for these members × stages in one query
        existing_result = await db.execute(
            select(MyTrialUserStageAccess).where(
                MyTrialUserStageAccess.stage_id.in_(form.stage_ids),
                MyTrialUserStageAccess.user_id.in_(member_user_ids),
                MyTrialUserStageAccess.is_active == True,
            )
        )
        records = existing_result.scalars().all()

        # Build a set of requested (stage_id, user_id, org_id) pairs for exact matching
        requested_pairs: set[tuple[int, int, int]] = {
            (stage_id, member.user_id, member.org_id)
            for stage_id in form.stage_ids
            for member in form.members
        }

        revoked = 0
        # Track (user_id, org_id, section_id) for cache invalidation
        invalidate_targets: set[tuple[int, int, int]] = set()

        for rec in records:
            if (rec.stage_id, rec.user_id, rec.org_id) in requested_pairs:
                rec.is_active = False
                invalidate_targets.add((rec.user_id, rec.org_id, rec.section_id))
                revoked += 1

        await db.commit()

        # Invalidate stage cache per (user, org, section) tuple
        checker = PermissionChecker(db)
        for user_id, org_id, section_id in invalidate_targets:
            await checker.invalidate_stage_cache(user_id, org_id, form.trial_id, section_id=section_id)

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Stage access removed: {revoked} revoked",
            data={
                "trial_id": form.trial_id,
                "stage_ids": form.stage_ids,
                "member_count": len(form.members),
                "revoked": revoked,
            }
        )

    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to bulk remove stage access: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = WorkflowStageMemberBulkRemoveForm(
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
