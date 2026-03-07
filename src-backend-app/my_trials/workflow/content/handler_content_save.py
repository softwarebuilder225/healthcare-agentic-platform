import logging
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialStage
from common.sqlalchemy_models.my_trials._main.approval import StageContent
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker

logger = logging.getLogger(__name__)


class SaveContentForm(BaseModel):
    deliverable_id  : int = Field(..., description="Deliverable ID")
    section_id      : int = Field(..., description="Section ID")
    content_id      : int = Field(..., description="ID of the StageContent to update")
    content_text    : str = Field(..., description="Updated content text")
    user_id         : int = Field(..., description="User ID of the requester")
    org_id          : int = Field(..., description="Organization ID")


async def handler(form: SaveContentForm, db: DBSession):
    """Save updated content text. Stage must be locked by the requesting user."""
    try:
        # Verify stage is locked by this user
        stage_result = await db.execute(
            select(MyTrialStage).where(
                MyTrialStage.section_id == form.section_id,
                MyTrialStage.is_current == True
            )
        )
        stage = stage_result.scalars().first()
        if not stage:
            return StandardResponse(status=ResponseStatus.ERROR, message="No current stage found for this section", data=None)

        if not stage.is_editable:
            return StandardResponse(status=ResponseStatus.ERROR, message="Current stage is not editable", data=None)

        if not stage.is_locked:
            return StandardResponse(status=ResponseStatus.ERROR, message="Stage must be locked before saving content", data=None)

        if stage.locked_by != form.user_id:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Stage is locked by another user",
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

        # Load and update content
        content_result = await db.execute(
            select(StageContent).where(StageContent.id == form.content_id)
        )
        content = content_result.scalars().first()
        if not content:
            return StandardResponse(status=ResponseStatus.ERROR, message="Content not found", data=None)

        if content.section_id != form.section_id:
            return StandardResponse(status=ResponseStatus.ERROR, message="Content does not belong to this section", data=None)

        content.content = form.content_text
        content.updated_by = form.user_id
        await db.commit()
        await db.refresh(content)

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Content saved successfully",
            data={
                "content_id": content.id,
                "section_id": form.section_id,
                "version_name": content.version_name,
                "updated_at": content.updated_at.isoformat() if content.updated_at else None
            }
        )

    except Exception as e:
        await db.rollback()
        logger.error(f"Error saving content: {str(e)}")
        return StandardResponse(status=ResponseStatus.ERROR, message=f"Error saving content: {str(e)}", data=None)
