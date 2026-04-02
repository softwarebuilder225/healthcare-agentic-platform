import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, desc

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialStage
from common.sqlalchemy_models.my_trials._main.workflow import StageContent, StageContentAssociation
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker

logger = logging.getLogger(__name__)


class SaveContentForm(BaseModel):
    deliverable_id  : int = Field(..., description="Deliverable ID")
    section_id      : int = Field(..., description="Section ID")
    stage_id        : int = Field(..., description="Stage ID")
    content_text    : str = Field(..., description="Updated content text")
    user_id         : Optional[int] = Field(default=None, description="User ID of the requester")
    org_id          : Optional[int] = Field(default=None, description="Organization ID")


async def handler(form: SaveContentForm, db: DBSession):
    """Save updated content text to the latest content for this stage.
    Stage must be locked by the requesting user.
    """
    try:
        # Load stage
        stage_result = await db.execute(
            select(MyTrialStage).where(
                MyTrialStage.id == form.stage_id,
                MyTrialStage.section_id == form.section_id
            )
        )
        stage = stage_result.scalars().first()
        if not stage:
            return StandardResponse(status=ResponseStatus.ERROR, message="Stage not found for this section", data=None)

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
        has_access, _ = await checker.check_stage_access(
            user_id=form.user_id,
            org_id=form.org_id,
            trial_id=stage.trial_id,
            section_id=form.section_id,
            stage_id=stage.id,
            required_level=AccessLevel.MEMBER
        )
        if not has_access:
            return StandardResponse(status=ResponseStatus.ERROR, message="Access denied to this stage", data=None)

        # Resolve latest content via the latest association for this stage
        assoc_result = await db.execute(
            select(StageContentAssociation)
            .where(StageContentAssociation.stage_id == form.stage_id)
            .order_by(desc(StageContentAssociation.id))
            .limit(1)
        )
        assoc = assoc_result.scalars().first()
        if not assoc or not assoc.content_id:
            return StandardResponse(status=ResponseStatus.ERROR, message="No content association found for this stage", data=None)

        content_result = await db.execute(
            select(StageContent).where(StageContent.id == assoc.content_id)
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
                "updated_at": content.updated_at.isoformat() if content.updated_at else None
            }
        )

    except Exception as e:
        await db.rollback()
        logger.error(f"Error saving content: {str(e)}")
        return StandardResponse(status=ResponseStatus.ERROR, message=f"Error saving content: {str(e)}", data=None)


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = SaveContentForm(
        deliverable_id=6,
        section_id=49,
        stage_id=84,
        content_text='<p>New content -- new content -- added and tested -- </p>',
        user_id=33,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
