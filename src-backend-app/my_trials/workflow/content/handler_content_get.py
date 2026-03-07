import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialStage
from common.sqlalchemy_models.my_trials._main.approval import StageContent, StageContentAssociation
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker

logger = logging.getLogger(__name__)


class GetContentForm(BaseModel):
    deliverable_id  : int = Field(..., description="Deliverable ID")
    section_id      : int = Field(..., description="Section ID")
    user_id         : int = Field(..., description="User ID of the requester")
    org_id          : int = Field(..., description="Organization ID")


async def handler(form: GetContentForm, db: DBSession):
    """Get the current content for a section via its active StageContentAssociation."""
    try:
        # Load current association
        assoc_result = await db.execute(
            select(StageContentAssociation).where(
                StageContentAssociation.section_id == form.section_id,
                StageContentAssociation.is_current == True
            )
        )
        assoc = assoc_result.scalars().first()
        if not assoc:
            return StandardResponse(status=ResponseStatus.ERROR, message="No active content found. Has the workflow been started?", data=None)

        # Load any stage to get trial/module context for permission check
        stage_result = await db.execute(
            select(MyTrialStage).where(
                MyTrialStage.section_id == form.section_id,
                MyTrialStage.id == assoc.stage_id
            )
        )
        stage = stage_result.scalars().first()
        if not stage:
            return StandardResponse(status=ResponseStatus.ERROR, message="Stage not found", data=None)

        # Permission check
        checker = PermissionChecker(db)
        has_access, _ = await checker.check_section_access(
            user_id=form.user_id,
            org_id=form.org_id,
            trial_id=stage.trial_id,
            module_id=stage.module_id,
            deliverable_id=form.deliverable_id,
            section_id=form.section_id,
            required_level=AccessLevel.VIEW
        )
        if not has_access:
            return StandardResponse(status=ResponseStatus.ERROR, message="Access denied to this section", data=None)

        # Load the actual content
        content_result = await db.execute(
            select(StageContent).where(StageContent.id == assoc.content_id)
        )
        content = content_result.scalars().first()

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Content retrieved successfully",
            data={
                "content_id": content.id if content else None,
                "section_id": form.section_id,
                "version_name": content.version_name if content else None,
                "content": content.content if content else "",
                "association_id": assoc.id,
                "stage_id": assoc.stage_id,
                "stage_name": stage.stage_name,
                "is_locked": stage.is_locked,
                "locked_by": stage.locked_by,
                "is_editable": stage.is_editable
            }
        )

    except Exception as e:
        logger.error(f"Error retrieving content: {str(e)}")
        return StandardResponse(status=ResponseStatus.ERROR, message=f"Error retrieving content: {str(e)}", data=None)
