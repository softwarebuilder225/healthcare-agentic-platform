import logging
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialStage
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker

logger = logging.getLogger(__name__)


class EditFinishForm(BaseModel):
    deliverable_id  : int = Field(..., description="Deliverable ID")
    section_id      : int = Field(..., description="Section ID")
    stage_id        : int = Field(..., description="Stage ID to unlock")
    user_id         : int = Field(..., description="User ID of the requester")
    org_id          : int = Field(..., description="Organization ID")


async def handler(form: EditFinishForm, db: DBSession):
    """Unlock the current stage after editing is complete."""
    try:
        stage_result = await db.execute(
            select(MyTrialStage).where(
                MyTrialStage.id == form.stage_id,
                MyTrialStage.section_id == form.section_id
            )
        )
        stage = stage_result.scalars().first()
        if not stage:
            return StandardResponse(status=ResponseStatus.ERROR, message="Stage not found for this section", data=None)

        if not stage.is_locked:
            return StandardResponse(status=ResponseStatus.ERROR, message="Stage is not currently locked", data=None)

        if stage.locked_by != form.user_id:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="You do not have this stage locked",
                data={"locked_by": stage.locked_by}
            )

        # Permission check
        checker = PermissionChecker(db)
        has_access, _ = await checker.check_stage_access(
            user_id=form.user_id,
            org_id=form.org_id,
            trial_id=stage.trial_id,
            section_id=form.section_id,
            stage_id=form.stage_id,
            required_level=AccessLevel.MEMBER
        )
        if not has_access:
            return StandardResponse(status=ResponseStatus.ERROR, message="Access denied to this stage", data=None)

        stage.is_locked = False
        stage.locked_by = None
        await db.commit()

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Stage unlocked successfully",
            data={
                "stage_id": stage.id,
                "section_id": form.section_id,
                "is_locked": False,
                "locked_by": None
            }
        )

    except Exception as e:
        await db.rollback()
        logger.error(f"Error finishing stage edit: {str(e)}")
        return StandardResponse(status=ResponseStatus.ERROR, message=f"Error finishing stage edit: {str(e)}", data=None)


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = EditFinishForm(
        deliverable_id=17,
        section_id=22,
        stage_id=1,
        user_id=1,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
