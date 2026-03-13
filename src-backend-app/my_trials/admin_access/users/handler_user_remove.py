"""
Handler: Remove User
Remove a user from the trial user registry (soft delete via is_active=False)
"""
import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update

from common.models.api_models import StandardResponse, ResponseStatus
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials._main.my_trial_user_access import (
    MyTrialUser,
    MyTrialUserTrialAccess,
    MyTrialUserModuleAccess,
    MyTrialUserDeliverableAccess,
    MyTrialUserSectionAccess,
)


logger = logging.getLogger(__name__)


class RemoveUserForm(BaseModel):
    """Form for removing a user from a trial"""
    trial_id: int = Field(..., description="Trial ID")
    target_user_id: int = Field(..., description="User ID to remove")
    target_org_id: int = Field(..., description="Organization ID of the user being removed")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: RemoveUserForm, db: AsyncSession) -> StandardResponse:
    """
    Remove a user from the trial user registry (soft delete).

    Args:
        form: Remove user form data
        db: Database session

    Returns:
        StandardResponse confirming removal
    """
    checker = PermissionChecker(db)
    try:
        result = await db.execute(
            select(MyTrialUser).where(
                MyTrialUser.trial_id == form.trial_id,
                MyTrialUser.user_id == form.target_user_id,
                MyTrialUser.org_id == form.target_org_id,
            )
        )
        user = result.scalar_one_or_none()

        if not user:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="User not found in this trial",
                data=None
            )

        user.is_active = False
        user.updated_by = form.user_id

        # Deactivate all granular access grants for this user in this trial
        access_tables = [
            MyTrialUserTrialAccess,
            MyTrialUserModuleAccess,
            MyTrialUserDeliverableAccess,
            MyTrialUserSectionAccess,
        ]
        for table in access_tables:
            await db.execute(
                update(table)
                .where(
                    table.trial_id == form.trial_id,
                    table.user_id == form.target_user_id,
                    table.org_id == form.target_org_id,
                )
                .values(is_active=False)
            )

        await db.commit()
        await checker.invalidate_user_cache(form.target_user_id, form.target_org_id, form.trial_id)

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="User removed successfully",
            data={
                "trial_id": form.trial_id,
                "user_id": form.target_user_id,
                "org_id": form.target_org_id,
            }
        )

    except Exception as e:
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to remove user: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = RemoveUserForm(
        trial_id=5,
        target_user_id=73,
        target_org_id=159,
        user_id=61,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
