import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.workflow import DirectContentBlock, DirectContentActivity
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialStage
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel

logger = logging.getLogger(__name__)


class SaveDirectContentBlockForm(BaseModel):
    trial_id        : int           = Field(..., description="Trial ID")
    module_id       : int           = Field(..., description="Module ID")
    deliverable_id  : int           = Field(..., description="Deliverable ID")
    section_id      : int           = Field(..., description="Section ID")
    block_id        : int           = Field(..., description="Block ID to update")
    title           : Optional[str] = Field(default=None, description="Updated block title")
    content         : str           = Field(..., description="Updated block content")
    block_type      : Optional[str] = Field(default=None, description="Updated block type")
    user_id         : Optional[int] = Field(default=None, description="User ID of the requester")
    org_id          : Optional[int] = Field(default=None, description="Organization ID")


async def handler(form: SaveDirectContentBlockForm, db: DBSession):
    """Update the content and/or title of an existing direct content block."""
    try:
        checker = PermissionChecker(db)

        # Stage access check — editing requires explicit stage membership
        stage_result = await db.execute(
            select(MyTrialStage).where(MyTrialStage.section_id == form.section_id).limit(1)
        )
        stage = stage_result.scalars().first()
        if stage:
            has_stage_access, _ = await checker.check_stage_access(
                user_id=form.user_id,
                org_id=form.org_id,
                trial_id=form.trial_id,
                section_id=form.section_id,
                stage_id=stage.id,
                required_level=AccessLevel.MEMBER
            )
            if not has_stage_access:
                return StandardResponse(status=ResponseStatus.ERROR, message="Access denied: you are not a member of this section's workflow", data=None)

        result = await db.execute(
            select(DirectContentBlock).where(
                DirectContentBlock.id == form.block_id,
                DirectContentBlock.section_id == form.section_id,
                DirectContentBlock.is_current == True
            )
        )
        block = result.scalars().first()
        if not block:
            return StandardResponse(status=ResponseStatus.ERROR, message="Content block not found", data=None)

        # Snapshot for activity log
        previous_content = block.content

        block.content = form.content
        if form.title is not None:
            block.title = form.title
        if form.block_type is not None:
            block.block_type = form.block_type
        block.updated_by = form.user_id

        activity = DirectContentActivity(
            block_id=block.id,
            section_id=form.section_id,
            action="edited",
            user_id=form.user_id,
            previous_content=previous_content,
            created_by=form.user_id,
            updated_by=form.user_id
        )
        db.add(activity)
        await db.commit()
        await db.refresh(block)

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Content block saved successfully",
            data={
                "block_id": block.id,
                "section_id": form.section_id,
                "updated_at": block.updated_at.isoformat() if block.updated_at else None,
            }
        )

    except Exception as e:
        await db.rollback()
        logger.error(f"Error saving direct content block: {str(e)}")
        return StandardResponse(status=ResponseStatus.ERROR, message=f"Error saving direct content block: {str(e)}", data=None)


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    req = SaveDirectContentBlockForm(
        user_id=1,
        org_id=1,
        trial_id=1,
        module_id=1,
        deliverable_id=1,
        section_id=59,
        block_id=1,
        content="Updated content for testing.",
    )
    print(test_handler(handler, req, stage='dev', db='t'))
