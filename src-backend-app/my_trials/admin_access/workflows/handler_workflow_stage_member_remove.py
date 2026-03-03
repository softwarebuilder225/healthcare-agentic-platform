"""
Handler: Remove Members from Workflow Stage
Soft-deletes one or more users from a workflow stage (sets is_active=False).
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.permissions.permission_checker import PermissionChecker
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial_user_access import MyTrialUserStageAccess


class StageMemberEntry(BaseModel):
    user_id: int
    org_id: int


class WorkflowStageMemberRemoveForm(BaseModel):
    """Form for removing users from a workflow stage."""
    trial_id: int = Field(..., description="Trial ID")
    stage_id: int = Field(..., description="Stage ID to remove members from")
    members: list[StageMemberEntry] = Field(..., min_length=1, description="List of {user_id, org_id} objects to remove")

    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: WorkflowStageMemberRemoveForm, db: AsyncSession) -> StandardResponse:
    """
    Remove one or more users from a workflow stage (soft delete).
    No-ops silently for users with no active assignment on the stage.
    """
    try:
        revoked = 0
        revoked_members: list[tuple[int, int, int]] = []  # (user_id, org_id, section_id)

        for member in form.members:
            existing = (await db.execute(
                select(MyTrialUserStageAccess).where(
                    MyTrialUserStageAccess.stage_id == form.stage_id,
                    MyTrialUserStageAccess.user_id == member.user_id,
                    MyTrialUserStageAccess.org_id == member.org_id,
                    MyTrialUserStageAccess.is_active == True,
                )
            )).scalar_one_or_none()

            if existing:
                existing.is_active = False
                revoked_members.append((member.user_id, member.org_id, existing.section_id))
                revoked += 1

        await db.commit()

        # Invalidate stage cache for each affected member (not the admin caller)
        checker = PermissionChecker(db)
        for uid, oid, section_id in revoked_members:
            await checker.invalidate_stage_cache(uid, oid, form.trial_id, section_id=section_id)

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Removed {revoked} member(s) from stage",
            data={
                "trial_id": form.trial_id,
                "stage_id": form.stage_id,
                "revoked": revoked,
            }
        )

    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to remove stage members: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = WorkflowStageMemberRemoveForm(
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
