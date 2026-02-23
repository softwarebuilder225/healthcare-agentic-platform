"""
Handler: Create Team
Create a new team for a trial
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial_team_access import MyTrialTeam


class CreateTeamForm(BaseModel):
    """Form for creating a team"""
    trial_id: int = Field(..., description="Trial ID")
    name: str = Field(..., min_length=1, max_length=200, description="Team name")
    description: Optional[str] = Field(None, description="Team description")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: CreateTeamForm, db: AsyncSession) -> StandardResponse:
    """
    Create a new team for a trial

    Args:
        form: Team creation form data
        db: Database session

    Returns:
        StandardResponse with created team data
    """
    try:
        # Check if team name already exists (regardless of active status — DB UQ is on trial_id+name)
        existing = await db.execute(
            select(MyTrialTeam).where(
                MyTrialTeam.trial_id == form.trial_id,
                MyTrialTeam.name == form.name,
            )
        )
        if existing.scalar_one_or_none():
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Team '{form.name}' already exists in this trial",
                data=None
            )

        team = MyTrialTeam(
            trial_id=form.trial_id,
            name=form.name,
            description=form.description,
            created_by=form.user_id,
            is_active=True
        )

        db.add(team)
        await db.commit()
        await db.refresh(team)

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Team created successfully",
            data={
                "id": team.id,
                "trial_id": team.trial_id,
                "name": team.name,
                "description": team.description,
                "member_count": 0,
                "created_by": team.created_by,
                "created_at": team.created_at.isoformat() if team.created_at else None,
                "updated_at": team.updated_at.isoformat() if team.updated_at else None
            }
        )

    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to create team: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = CreateTeamForm(
        trial_id=1,
        name="Regulatory Team",
        description="Team responsible for regulatory documents",
        user_id=1,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
