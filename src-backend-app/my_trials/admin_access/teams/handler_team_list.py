"""
Handler: List Teams
Get all teams for a trial
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial_team_access import MyTrialTeam, MyTrialTeamMember
from common.sqlalchemy_models.user.user import User
from common.sqlalchemy_models.user.org import Organization


class ListTeamsForm(BaseModel):
    """Form for listing teams"""
    trial_id: int = Field(..., description="Trial ID to list teams for")
    include_members: bool = Field(False, description="Include member user_id/org_id list")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: ListTeamsForm, db: AsyncSession) -> StandardResponse:
    """
    Get all active teams for a trial

    Args:
        form: List teams form data
        db: Database session

    Returns:
        StandardResponse with list of teams
    """
    try:
        result = await db.execute(
            select(MyTrialTeam).where(
                MyTrialTeam.trial_id == form.trial_id,
                MyTrialTeam.is_active == True
            ).order_by(MyTrialTeam.name)
        )
        teams = result.scalars().all()

        team_list = []
        for team in teams:
            member_result = await db.execute(
                select(MyTrialTeamMember, User, Organization)
                .join(User, User.id == MyTrialTeamMember.user_id)
                .join(Organization, Organization.id == MyTrialTeamMember.org_id)
                .where(
                    MyTrialTeamMember.team_id == team.id,
                    MyTrialTeamMember.is_active == True
                )
            )
            member_rows = member_result.all()

            team_data = {
                "id": team.id,
                "trial_id": team.trial_id,
                "name": team.name,
                "description": team.description,
                "member_count": len(member_rows),
                "user_is_member": any(
                    m.user_id == form.user_id and m.org_id == form.org_id
                    for m, _, _ in member_rows
                ),
                "created_by": team.created_by,
                "created_at": team.created_at.isoformat() if team.created_at else None,
                "updated_at": team.updated_at.isoformat() if team.updated_at else None
            }

            if form.include_members:
                team_data["members"] = [
                    {
                        "user_id": m.user_id,
                        "org_id": m.org_id,
                        "org_name": org.name,
                        "email": user.email,
                        "name": user.name,
                        "full_name": user.name or user.email,
                        "profile_photo_thumbnail_url": user.profile_photo_thumbnail_url,
                        "added_at": m.created_at.isoformat() if m.created_at else None
                    }
                    for m, user, org in member_rows
                ]

            team_list.append(team_data)

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(team_list)} team(s)",
            data={"teams": team_list, "total": len(team_list)}
        )

    except Exception as e:
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to list teams: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = ListTeamsForm(
        trial_id=1,
        include_members=True,
        user_id=1,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
