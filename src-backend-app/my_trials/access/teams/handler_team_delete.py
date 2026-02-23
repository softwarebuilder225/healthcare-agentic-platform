"""
Handler: Delete Team
Soft-delete a team and invalidate its permission cache
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial_team_access import MyTrialTeam


class DeleteTeamForm(BaseModel):
    """Form for deleting a team"""
    trial_id: int = Field(..., description="Trial ID")
    team_id: int = Field(..., description="Team ID to delete")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: DeleteTeamForm, db: AsyncSession) -> StandardResponse:
    """
    Soft-delete a team (sets is_active = False)

    Args:
        form: Team deletion form data
        db: Database session

    Returns:
        StandardResponse confirming deletion
    """
    try:
        result = await db.execute(
            select(MyTrialTeam).where(
                MyTrialTeam.id == form.team_id,
                MyTrialTeam.trial_id == form.trial_id
            )
        )
        team = result.scalar_one_or_none()

        if not team:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Team not found",
                data=None
            )

        team.is_active = False
        await db.commit()

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Team deleted successfully",
            data={"deleted_team_id": form.team_id}
        )

    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to delete team: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = DeleteTeamForm(
        trial_id=1,
        team_id=1,
        user_id=1,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
