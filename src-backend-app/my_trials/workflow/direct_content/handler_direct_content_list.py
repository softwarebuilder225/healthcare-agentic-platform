import logging
from typing import Optional, List
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialSection
from common.sqlalchemy_models.my_trials._main.workflow import DirectContentBlock
from common.permissions.permission_checker import PermissionChecker

logger = logging.getLogger(__name__)


class GetDirectContentListForm(BaseModel):
    trial_id        : int = Field(..., description="Trial ID")
    module_id       : int = Field(..., description="Module ID")
    deliverable_id  : int = Field(..., description="Deliverable ID")
    section_id      : int = Field(..., description="Section ID")
    user_id         : int = Field(..., description="User ID of the requester")
    org_id          : int = Field(..., description="Organization ID")


async def handler(form: GetDirectContentListForm, db: DBSession):
    """List all active (is_current=True) content blocks for a direct-workflow section."""
    try:
        checker = PermissionChecker(db)
        has_access, _ = await checker.check_section_access(
            user_id=form.user_id,
            org_id=form.org_id,
            trial_id=form.trial_id,
            module_id=form.module_id,
            deliverable_id=form.deliverable_id,
            section_id=form.section_id
        )
        if not has_access:
            return StandardResponse(status=ResponseStatus.ERROR, message="Access denied to this section", data=None)

        result = await db.execute(
            select(DirectContentBlock)
            .where(
                DirectContentBlock.section_id == form.section_id,
                DirectContentBlock.is_current == True
            )
            .order_by(DirectContentBlock.sequence_order, DirectContentBlock.id)
        )
        blocks = result.scalars().all()

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Direct content blocks retrieved successfully",
            data={
                "section_id": form.section_id,
                "blocks": [
                    {
                        "block_id": b.id,
                        "title": b.title,
                        "content": b.content,
                        "block_type": b.block_type,
                        "sequence_order": b.sequence_order,
                        "is_ai_generated": b.is_ai_generated,
                        "block_metadata": b.block_metadata,
                        "created_at": b.created_at.isoformat() if b.created_at else None,
                        "updated_at": b.updated_at.isoformat() if b.updated_at else None,
                        "created_by": b.created_by,
                        "updated_by": b.updated_by,
                    }
                    for b in blocks
                ]
            }
        )

    except Exception as e:
        logger.error(f"Error listing direct content blocks: {str(e)}")
        return StandardResponse(status=ResponseStatus.ERROR, message=f"Error listing direct content blocks: {str(e)}", data=None)


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    req = GetDirectContentListForm(
        user_id=1,
        org_id=1,
        trial_id=1,
        module_id=1,
        deliverable_id=29,
        section_id=59,
    )
    print(test_handler(handler, req, stage='dev', db='t'))
