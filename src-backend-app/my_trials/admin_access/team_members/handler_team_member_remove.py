"""
Handler: Remove Team Member
Remove a user from a team (soft delete)
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials._main.my_trial_team_access import MyTrialTeamMember


class RemoveTeamMemberForm(BaseModel):
    """Form for removing a member from a team"""
    trial_id: int = Field(..., description="Trial ID")
    team_id: int = Field(..., description="Team ID")
    target_user_id: int = Field(..., description="User ID to remove from the team")
    target_org_id: int = Field(..., description="Organization ID of the user being removed")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: RemoveTeamMemberForm, db: AsyncSession) -> StandardResponse:
    """
    Remove a user from a team (soft delete)

    Args:
        form: Remove team member form data
        db: Database session

    Returns:
        StandardResponse confirming removal
    """
    checker = PermissionChecker(db)
    try:
        result = await db.execute(
            select(MyTrialTeamMember).where(
                MyTrialTeamMember.team_id == form.team_id,
                MyTrialTeamMember.user_id == form.target_user_id,
                MyTrialTeamMember.org_id == form.target_org_id
            )
        )
        member = result.scalar_one_or_none()

        if not member:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Team member not found",
                data=None
            )

        member.is_active = False
        await db.commit()
        await checker.invalidate_user_cache(form.target_user_id, form.target_org_id, form.trial_id)

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Member removed successfully",
            data={
                "team_id": form.team_id,
                "user_id": form.target_user_id,
                "org_id": form.target_org_id
            }
        )

    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to remove team member: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = RemoveTeamMemberForm(
        trial_id=5,
        team_id=7,
        target_user_id=33,
        target_org_id=1,
        user_id=61,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
