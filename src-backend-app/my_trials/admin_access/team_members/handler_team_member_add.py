"""
Handler: Add Team Member
Add a user to a team
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials._main.my_trial_team_access import MyTrialTeam, MyTrialTeamMember


class AddTeamMemberForm(BaseModel):
    """Form for adding a member to a team"""
    trial_id: int = Field(..., description="Trial ID")
    team_id: int = Field(..., description="Team ID")
    target_user_id: int = Field(..., description="User ID to add to the team")
    target_org_id: int = Field(..., description="Organization ID of the user being added")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: AddTeamMemberForm, db: AsyncSession) -> StandardResponse:
    """
    Add a user to a team

    Args:
        form: Add team member form data
        db: Database session

    Returns:
        StandardResponse with new member data
    """
    checker = PermissionChecker(db)
    try:
        # Verify team exists and belongs to trial
        team_result = await db.execute(
            select(MyTrialTeam).where(
                MyTrialTeam.id == form.team_id,
                MyTrialTeam.trial_id == form.trial_id,
                MyTrialTeam.is_active == True
            )
        )
        if not team_result.scalar_one_or_none():
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Team not found",
                data=None
            )

        # Check if already a member — reactivate if inactive, error if already active
        existing_result = await db.execute(
            select(MyTrialTeamMember).where(
                MyTrialTeamMember.team_id == form.team_id,
                MyTrialTeamMember.user_id == form.target_user_id,
                MyTrialTeamMember.org_id == form.target_org_id,
            )
        )
        existing_member = existing_result.scalar_one_or_none()
        if existing_member:
            if existing_member.is_active:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="User is already an active member of this team",
                    data=None
                )
            # Reactivate
            existing_member.is_active = True
            existing_member.updated_by = form.user_id
            await db.commit()
            await db.refresh(existing_member)
            await checker.invalidate_user_cache(form.target_user_id, form.target_org_id, form.trial_id)
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="Member reactivated successfully",
                data={
                    "team_id": existing_member.team_id,
                    "user_id": existing_member.user_id,
                    "org_id": existing_member.org_id,
                    "created_at": existing_member.created_at.isoformat() if existing_member.created_at else None
                }
            )

        member = MyTrialTeamMember(
            team_id=form.team_id,
            user_id=form.target_user_id,
            org_id=form.target_org_id,
            created_by=form.user_id,
            is_active=True
        )

        db.add(member)
        await db.commit()
        await db.refresh(member)
        await checker.invalidate_user_cache(form.target_user_id, form.target_org_id, form.trial_id)

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Member added successfully",
            data={
                "team_id": member.team_id,
                "user_id": member.user_id,
                "org_id": member.org_id,
                "created_at": member.created_at.isoformat() if member.created_at else None
            }
        )

    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to add team member: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = AddTeamMemberForm(
        trial_id=5,
        team_id=7,
        target_user_id=33,
        target_org_id=1,
        user_id=61,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
