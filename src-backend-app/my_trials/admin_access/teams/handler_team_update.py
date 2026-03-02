"""
Handler: Update Team
Update team name and/or description
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial_team_access import MyTrialTeam, MyTrialTeamMember


class UpdateTeamForm(BaseModel):
    """Form for updating a team"""
    trial_id: int = Field(..., description="Trial ID")
    team_id: int = Field(..., description="Team ID to update")
    name: Optional[str] = Field(None, min_length=1, max_length=200, description="New team name")
    description: Optional[str] = Field(None, description="New team description")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: UpdateTeamForm, db: AsyncSession) -> StandardResponse:
    """
    Update team name and/or description

    Args:
        form: Team update form data
        db: Database session

    Returns:
        StandardResponse with updated team data
    """
    try:
        result = await db.execute(
            select(MyTrialTeam).where(
                MyTrialTeam.id == form.team_id,
                MyTrialTeam.trial_id == form.trial_id,
                MyTrialTeam.is_active == True
            )
        )
        team = result.scalar_one_or_none()

        if not team:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Team not found",
                data=None
            )

        update_data = form.model_dump(
            exclude_unset=True,
            exclude={"trial_id", "team_id", "user_id", "org_id"}
        )
        for field, value in update_data.items():
            if hasattr(team, field):
                setattr(team, field, value)

        await db.commit()
        await db.refresh(team)

        member_result = await db.execute(
            select(MyTrialTeamMember).where(
                MyTrialTeamMember.team_id == form.team_id,
                MyTrialTeamMember.is_active == True
            )
        )
        member_count = len(member_result.scalars().all())

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Team updated successfully",
            data={
                "id": team.id,
                "trial_id": team.trial_id,
                "name": team.name,
                "description": team.description,
                "member_count": member_count,
                "created_by": team.created_by,
                "created_at": team.created_at.isoformat() if team.created_at else None,
                "updated_at": team.updated_at.isoformat() if team.updated_at else None
            }
        )

    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to update team: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = UpdateTeamForm(
        trial_id=1,
        team_id=1,
        name="Regulatory Team",
        user_id=1,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
