"""
Handler: Get Team Detail
Get a single team with its members
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial_team_access import MyTrialTeam, MyTrialTeamMember


class TeamDetailForm(BaseModel):
    """Form for getting team details"""
    trial_id: int = Field(..., description="Trial ID")
    team_id: int = Field(..., description="Team ID to retrieve")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: TeamDetailForm, db: AsyncSession) -> StandardResponse:
    """
    Get a specific team with its member list

    Args:
        form: Team detail form data
        db: Database session

    Returns:
        StandardResponse with team details and members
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

        member_result = await db.execute(
            select(MyTrialTeamMember).where(
                MyTrialTeamMember.team_id == form.team_id,
                MyTrialTeamMember.is_active == True
            )
        )
        members = member_result.scalars().all()

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Team retrieved successfully",
            data={
                "id": team.id,
                "trial_id": team.trial_id,
                "name": team.name,
                "description": team.description,
                "member_count": len(members),
                "user_is_member": any(
                    m.user_id == form.user_id and m.org_id == form.org_id
                    for m in members
                ),
                "members": [
                    {
                        "user_id": m.user_id,
                        "org_id": m.org_id,
                        "added_at": m.created_at.isoformat() if m.created_at else None
                    }
                    for m in members
                ],
                "created_by": team.created_by,
                "created_at": team.created_at.isoformat() if team.created_at else None,
                "updated_at": team.updated_at.isoformat() if team.updated_at else None
            }
        )

    except Exception as e:
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to get team: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = TeamDetailForm(
        trial_id=1,
        team_id=1,
        user_id=1,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
