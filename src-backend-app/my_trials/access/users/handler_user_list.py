"""
Handler: List Users
List all users in the trial user registry (MyTrialUser / my_trial_users)
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial_user_access import MyTrialUser
from common.sqlalchemy_models.user.user import User
from common.sqlalchemy_models.user.org import Organization


class ListUsersForm(BaseModel):
    """Form for listing users in a trial"""
    trial_id: int = Field(..., description="Trial ID to list users for")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: ListUsersForm, db: AsyncSession) -> StandardResponse:
    """
    Get all active users in the trial user registry.
    Returns user details along with their role and ownership flag.

    Args:
        form: List users form data
        db: Database session

    Returns:
        StandardResponse with list of users
    """
    try:
        result = await db.execute(
            select(MyTrialUser, User, Organization)
            .join(User, User.id == MyTrialUser.user_id)
            .join(Organization, Organization.id == MyTrialUser.org_id)
            .where(
                MyTrialUser.trial_id == form.trial_id,
                MyTrialUser.is_active == True
            ).order_by(User.name)
        )
        rows = result.all()

        user_list = []
        for trial_user, user, org in rows:
            name_parts = (user.name or "").split()
            first = name_parts[0][:1].upper() if len(name_parts) > 0 else ""
            last = name_parts[-1][:1].upper() if len(name_parts) > 1 else ""
            initials = f"{first}{last}" or "?"

            user_list.append({
                "id": trial_user.id,
                "user_id": user.id,
                "org_id": trial_user.org_id,
                "org_name": org.name,
                "email": user.email,
                "name": user.name,
                "full_name": user.name or user.email,
                "initials": initials,
                "profile_photo_thumbnail_url": user.profile_photo_thumbnail_url,
                "role": trial_user.role,
                "is_owner": trial_user.is_owner,
                "added_at": trial_user.created_at.isoformat() if trial_user.created_at else None,
            })

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(user_list)} user(s)",
            data={"users": user_list, "total": len(user_list)}
        )

    except Exception as e:
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to list users: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = ListUsersForm(
        trial_id=1,
        user_id=1,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
