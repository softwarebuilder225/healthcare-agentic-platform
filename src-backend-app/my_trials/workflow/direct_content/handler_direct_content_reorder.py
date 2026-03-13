import logging
from typing import Optional, List
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.workflow import DirectContentBlock, DirectContentActivity
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialStage
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel

logger = logging.getLogger(__name__)


class ReorderDirectContentBlocksForm(BaseModel):
    trial_id        : int           = Field(..., description="Trial ID")
    module_id       : int           = Field(..., description="Module ID")
    deliverable_id  : int           = Field(..., description="Deliverable ID")
    section_id      : int           = Field(..., description="Section ID")
    ordered_block_ids: List[int]    = Field(..., description="Block IDs in the desired order (index = new sequence_order)")
    user_id         : Optional[int] = Field(default=None, description="User ID of the requester")
    org_id          : Optional[int] = Field(default=None, description="Organization ID")


async def handler(form: ReorderDirectContentBlocksForm, db: DBSession):
    """Reorder direct content blocks by assigning sequence_order from the provided ordered list."""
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
                DirectContentBlock.id.in_(form.ordered_block_ids),
                DirectContentBlock.section_id == form.section_id,
                DirectContentBlock.is_current == True
            )
        )
        blocks_by_id = {b.id: b for b in result.scalars().all()}

        if len(blocks_by_id) != len(form.ordered_block_ids):
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="One or more block IDs are invalid or do not belong to this section",
                data=None
            )

        for new_order, block_id in enumerate(form.ordered_block_ids):
            block = blocks_by_id[block_id]
            block.sequence_order = new_order
            block.updated_by = form.user_id

        activity = DirectContentActivity(
            block_id=form.ordered_block_ids[0],  # anchor to first block in new order
            section_id=form.section_id,
            action="reordered",
            user_id=form.user_id,
            action_metadata={"ordered_block_ids": form.ordered_block_ids},
            created_by=form.user_id,
            updated_by=form.user_id
        )
        db.add(activity)
        await db.commit()

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Content blocks reordered successfully",
            data={"section_id": form.section_id, "ordered_block_ids": form.ordered_block_ids}
        )

    except Exception as e:
        await db.rollback()
        logger.error(f"Error reordering direct content blocks: {str(e)}")
        return StandardResponse(status=ResponseStatus.ERROR, message=f"Error reordering direct content blocks: {str(e)}", data=None)


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    req = ReorderDirectContentBlocksForm(
        user_id=1,
        org_id=1,
        trial_id=1,
        module_id=1,
        deliverable_id=1,
        section_id=1,
        ordered_block_ids=[1, 2, 3],
    )
    print(test_handler(handler, req, stage='dev', db='t'))
