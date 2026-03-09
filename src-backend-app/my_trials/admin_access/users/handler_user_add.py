"""
Handler: Add User
Add a user to the trial user registry (MyTrialUser / my_trial_users)
"""

import logging
from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from common.models.api_models import StandardResponse, ResponseStatus
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials._main.my_trial_user_access import MyTrialUser


logger = logging.getLogger(__name__)


class AddUserForm(BaseModel):
    """Form for adding a user to a trial"""
    trial_id: int = Field(..., description="Trial ID")
    target_user_id: int = Field(..., description="User ID to add")
    target_org_id: int = Field(..., description="Organization ID of the user being added")
    role: Optional[str] = Field(None, description="Optional role label e.g. 'Principal Investigator'")
    is_owner: bool = Field(False, description="Whether this user is a trial owner")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: AddUserForm, db: AsyncSession) -> StandardResponse:
    """
    Add a user to the trial user registry.
    If the user already exists (even if inactive), reactivates and updates their record.

    Args:
        form: Add user form data
        db: Database session

    Returns:
        StandardResponse with user registry record data
    """
    checker = PermissionChecker(db)
    try:
        # Check if record already exists (UQ on trial_id + user_id + org_id)
        existing_result = await db.execute(
            select(MyTrialUser).where(
                MyTrialUser.trial_id == form.trial_id,
                MyTrialUser.user_id == form.target_user_id,
                MyTrialUser.org_id == form.target_org_id,
            )
        )
        existing = existing_result.scalar_one_or_none()

        if existing:
            if existing.is_active:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="User is already an active member of this trial",
                    data=None
                )
            # Reactivate
            existing.is_active = True
            existing.role = form.role
            existing.is_owner = form.is_owner
            existing.updated_by = form.user_id
            await db.commit()
            await db.refresh(existing)
            await checker.invalidate_user_cache(form.target_user_id, form.target_org_id, form.trial_id)

            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="User reactivated successfully",
                data=_to_dict(existing)
            )

        user = MyTrialUser(
            trial_id=form.trial_id,
            user_id=form.target_user_id,
            org_id=form.target_org_id,
            role=form.role,
            is_owner=form.is_owner,
            is_active=True,
            created_by=form.user_id,
        )

        db.add(user)
        await db.commit()
        await db.refresh(user)
        await checker.invalidate_user_cache(form.target_user_id, form.target_org_id, form.trial_id)

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="User added successfully",
            data=_to_dict(user)
        )

    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to add user: {str(e)}",
            data=None
        )


def _to_dict(user: MyTrialUser) -> dict:
    return {
        "id": user.id,
        "trial_id": user.trial_id,
        "user_id": user.user_id,
        "org_id": user.org_id,
        "role": user.role,
        "is_owner": user.is_owner,
        "is_active": user.is_active,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = AddUserForm(
        trial_id=1,
        target_user_id=2,
        target_org_id=1,
        role="Medical Writer",
        user_id=1,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
