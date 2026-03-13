import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, desc

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialStage
from common.sqlalchemy_models.my_trials._main.workflow import StageContent, StageContentAssociation
from common.permissions.permission_checker import PermissionChecker

logger = logging.getLogger(__name__)


class GetContentForm(BaseModel):
    trial_id        : int           = Field(..., description="Trial ID")
    module_id       : int           = Field(..., description="Module ID")
    deliverable_id  : int           = Field(..., description="Deliverable ID")
    section_id      : int           = Field(..., description="Section ID")
    stage_id        : int           = Field(..., description="Stage ID — used for association lookup")
    content_id      : Optional[int] = Field(default=None, description="If provided, load this specific content record directly")
    user_id         : int           = Field(..., description="User ID of the requester")
    org_id          : int           = Field(..., description="Organization ID")


async def handler(form: GetContentForm, db: DBSession):
    """Get content for a stage. If content_id is provided, loads that specific version directly."""
    try:
        # Load stage (always needed for permission check)
        stage_result = await db.execute(
            select(MyTrialStage).where(
                MyTrialStage.id == form.stage_id,
                MyTrialStage.section_id == form.section_id
            )
        )
        stage = stage_result.scalars().first()
        if not stage:
            return StandardResponse(status=ResponseStatus.ERROR, message="Stage not found for this section", data=None)

        # Permission check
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

        if form.content_id:
            # Load the specific content record directly
            content_result = await db.execute(select(StageContent).where(StageContent.id == form.content_id))
            content = content_result.scalars().first()
            # Find the association that references this content on this stage
            assoc_result = await db.execute(
                select(StageContentAssociation)
                .where(
                    StageContentAssociation.stage_id == form.stage_id,
                    StageContentAssociation.content_id == form.content_id
                )
                .order_by(desc(StageContentAssociation.id))
                .limit(1)
            )
            assoc = assoc_result.scalars().first()
        else:
            # Load the latest association for this stage
            assoc_result = await db.execute(
                select(StageContentAssociation)
                .where(StageContentAssociation.stage_id == form.stage_id)
                .order_by(desc(StageContentAssociation.id))
                .limit(1)
            )
            assoc = assoc_result.scalars().first()
            content = None
            if assoc and assoc.content_id:
                content_result = await db.execute(select(StageContent).where(StageContent.id == assoc.content_id))
                content = content_result.scalars().first()

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Content retrieved successfully",
            data={
                "stage_id": stage.id,
                "stage_name": stage.stage_name,
                "section_id": form.section_id,
                "is_locked": stage.is_locked,
                "locked_by": stage.locked_by,
                "is_editable": stage.is_editable,
                "association_id": assoc.id if assoc else None,
                "content_id": content.id if content else None,
                "content": content.content if content else ""
            }
        )

    except Exception as e:
        logger.error(f"Error retrieving content: {str(e)}")
        return StandardResponse(status=ResponseStatus.ERROR, message=f"Error retrieving content: {str(e)}", data=None)


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = GetContentForm(
        deliverable_id=17,
        section_id=22,
        stage_id=1,
        content_id=None,  # set to a specific content_id to fetch a historical version
        user_id=1,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
