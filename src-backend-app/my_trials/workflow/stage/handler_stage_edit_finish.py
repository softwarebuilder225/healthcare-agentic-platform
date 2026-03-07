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
    user_id         : int = Field(..., description="User ID of the requester")
    org_id          : int = Field(..., description="Organization ID")


async def handler(form: EditFinishForm, db: DBSession):
    """Unlock the current stage after editing is complete."""
    try:
        stage_result = await db.execute(
            select(MyTrialStage).where(
                MyTrialStage.section_id == form.section_id,
                MyTrialStage.is_current == True
            )
        )
        stage = stage_result.scalars().first()
        if not stage:
            return StandardResponse(status=ResponseStatus.ERROR, message="No current stage found for this section", data=None)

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
        has_access, _ = await checker.check_section_access(
            user_id=form.user_id,
            org_id=form.org_id,
            trial_id=stage.trial_id,
            module_id=stage.module_id,
            deliverable_id=form.deliverable_id,
            section_id=form.section_id,
            required_level=AccessLevel.EDIT
        )
        if not has_access:
            return StandardResponse(status=ResponseStatus.ERROR, message="Access denied to this section", data=None)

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
