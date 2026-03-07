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


class StartStageForm(BaseModel):
    deliverable_id  : int = Field(..., description="Deliverable ID")
    section_id      : int = Field(..., description="Section ID")
    content_text    : Optional[str] = Field(default="", description="Initial content text")
    version_name    : Optional[str] = Field(default="v1", description="Version label")
    user_id         : int = Field(..., description="User ID of the requester")
    org_id          : int = Field(..., description="Organization ID")


async def handler(form: StartStageForm, db: DBSession):
    """Create initial StageContent and StageContentAssociation for the first stage."""
    try:
        # Load current stage for this section
        stage_result = await db.execute(
            select(MyTrialStage).where(
                MyTrialStage.section_id == form.section_id,
                MyTrialStage.is_current == True
            )
        )
        stage = stage_result.scalars().first()
        if not stage:
            return StandardResponse(status=ResponseStatus.ERROR, message="No current stage found for this section", data=None)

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

        # Ensure workflow has not already been started
        existing_assoc = await db.execute(
            select(StageContentAssociation).where(
                StageContentAssociation.section_id == form.section_id,
                StageContentAssociation.is_current == True
            )
        )
        if existing_assoc.scalars().first():
            return StandardResponse(status=ResponseStatus.ERROR, message="Workflow already started for this section", data=None)

        # Create initial content
        new_content = StageContent(
            section_id=form.section_id,
            content=form.content_text or "",
            version_name=form.version_name or "v1",
            created_by=form.user_id,
            updated_by=form.user_id
        )
        db.add(new_content)
        await db.flush()

        # Create association (event log entry)
        new_assoc = StageContentAssociation(
            section_id=form.section_id,
            stage_id=stage.id,
            content_id=new_content.id,
            action="start",
            user_id=form.user_id,
            is_current=True,
            created_by=form.user_id,
            updated_by=form.user_id
        )
        db.add(new_assoc)
        await db.commit()
        await db.refresh(new_content)
        await db.refresh(new_assoc)

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Workflow started successfully",
            data={
                "content_id": new_content.id,
                "association_id": new_assoc.id,
                "stage_id": stage.id,
                "section_id": form.section_id,
                "version_name": new_content.version_name
            }
        )

    except Exception as e:
        await db.rollback()
        logger.error(f"Error starting workflow stage: {str(e)}")
        return StandardResponse(status=ResponseStatus.ERROR, message=f"Error starting workflow stage: {str(e)}", data=None)
