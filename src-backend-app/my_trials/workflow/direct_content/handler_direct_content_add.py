import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, func

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.workflow import DirectContentBlock, DirectContentActivity
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialStage
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel

logger = logging.getLogger(__name__)


class AddDirectContentBlockForm(BaseModel):
    trial_id        : int           = Field(..., description="Trial ID")
    module_id       : int           = Field(..., description="Module ID")
    deliverable_id  : int           = Field(..., description="Deliverable ID")
    section_id      : int           = Field(..., description="Section ID")
    title           : Optional[str] = Field(default=None, description="Block title")
    content         : str           = Field(default="", description="Block content")
    block_type      : str           = Field(default="text", description="Block type: text | table | list")
    sequence_order  : Optional[int] = Field(default=None, description="Position; appended at end if omitted")
    is_ai_generated : bool          = Field(default=False, description="Whether content was AI-generated")
    user_id         : Optional[int] = Field(default=None, description="User ID of the requester")
    org_id          : Optional[int] = Field(default=None, description="Organization ID")


async def handler(form: AddDirectContentBlockForm, db: DBSession):
    """Add a new content block to a direct-workflow section."""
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

        # Determine sequence_order: append at end if not specified
        if form.sequence_order is not None:
            sequence_order = form.sequence_order
        else:
            max_result = await db.execute(
                select(func.max(DirectContentBlock.sequence_order)).where(
                    DirectContentBlock.section_id == form.section_id,
                    DirectContentBlock.is_current == True
                )
            )
            current_max = max_result.scalar() or 0
            sequence_order = current_max + 1

        block = DirectContentBlock(
            section_id=form.section_id,
            title=form.title,
            content=form.content,
            block_type=form.block_type,
            sequence_order=sequence_order,
            is_current=True,
            is_ai_generated=form.is_ai_generated,
            created_by=form.user_id,
            updated_by=form.user_id
        )
        db.add(block)
        await db.flush()

        activity = DirectContentActivity(
            block_id=block.id,
            section_id=form.section_id,
            action="created",
            user_id=form.user_id,
            created_by=form.user_id,
            updated_by=form.user_id
        )
        db.add(activity)
        await db.commit()
        await db.refresh(block)

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Content block added successfully",
            data={
                "block_id": block.id,
                "section_id": form.section_id,
                "title": block.title,
                "content": block.content,
                "block_type": block.block_type,
                "sequence_order": block.sequence_order,
                "is_ai_generated": block.is_ai_generated,
            }
        )

    except Exception as e:
        await db.rollback()
        logger.error(f"Error adding direct content block: {str(e)}")
        return StandardResponse(status=ResponseStatus.ERROR, message=f"Error adding direct content block: {str(e)}", data=None)


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    req = AddDirectContentBlockForm(
        user_id=1,
        org_id=1,
        trial_id=1,
        module_id=1,
        deliverable_id=29,
        section_id=59,
        title="Test Block",
        content="Sample content for testing.",
        block_type="text",
    )
    print(test_handler(handler, req, stage='dev', db='t'))
