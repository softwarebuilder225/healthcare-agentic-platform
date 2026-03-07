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


class AdvanceStageForm(BaseModel):
    deliverable_id  : int = Field(..., description="Deliverable ID")
    section_id      : int = Field(..., description="Section ID")
    target_stage_id : int = Field(..., description="ID of the stage to move to")
    action          : str = Field(..., description="Transition action label (e.g. advance, retreat, approve, reject)")
    comments        : Optional[str] = Field(default=None, description="Optional comments for this transition")
    user_id         : int = Field(..., description="User ID of the requester")
    org_id          : int = Field(..., description="Organization ID")


async def handler(form: AdvanceStageForm, db: DBSession):
    """Move the workflow to a target stage, copying content when the target is editable."""
    try:
        # Load current stage
        current_stage_result = await db.execute(
            select(MyTrialStage).where(
                MyTrialStage.section_id == form.section_id,
                MyTrialStage.is_current == True
            )
        )
        current_stage = current_stage_result.scalars().first()
        if not current_stage:
            return StandardResponse(status=ResponseStatus.ERROR, message="No current stage found for this section", data=None)

        # Load target stage
        target_stage_result = await db.execute(
            select(MyTrialStage).where(MyTrialStage.id == form.target_stage_id)
        )
        target_stage = target_stage_result.scalars().first()
        if not target_stage:
            return StandardResponse(status=ResponseStatus.ERROR, message="Target stage not found", data=None)

        if target_stage.section_id != form.section_id:
            return StandardResponse(status=ResponseStatus.ERROR, message="Target stage does not belong to this section", data=None)

        # Permission check
        checker = PermissionChecker(db)
        has_access, _ = await checker.check_section_access(
            user_id=form.user_id,
            org_id=form.org_id,
            trial_id=current_stage.trial_id,
            module_id=current_stage.module_id,
            deliverable_id=form.deliverable_id,
            section_id=form.section_id,
            required_level=AccessLevel.EDIT
        )
        if not has_access:
            return StandardResponse(status=ResponseStatus.ERROR, message="Access denied to this section", data=None)

        # Find current association
        current_assoc_result = await db.execute(
            select(StageContentAssociation).where(
                StageContentAssociation.section_id == form.section_id,
                StageContentAssociation.is_current == True
            )
        )
        current_assoc = current_assoc_result.scalars().first()

        # Determine content for the new association
        if target_stage.is_editable and current_assoc:
            # Copy the current StageContent so the target stage gets its own mutable copy
            existing_content_result = await db.execute(
                select(StageContent).where(StageContent.id == current_assoc.content_id)
            )
            existing_content = existing_content_result.scalars().first()
            base_content_text = existing_content.content if existing_content else ""
            new_content = StageContent(
                section_id=form.section_id,
                content=base_content_text,
                version_name=f"v{target_stage.sequence_order}",
                created_by=form.user_id,
                updated_by=form.user_id
            )
            db.add(new_content)
            await db.flush()
            new_content_id = new_content.id
        else:
            # Non-editable stages reuse the existing content reference
            new_content_id = current_assoc.content_id if current_assoc else None

        # Mark old association as no longer current
        if current_assoc:
            current_assoc.is_current = False

        # Unlock and deactivate the current stage
        current_stage.is_current = False
        if current_stage.is_locked:
            current_stage.is_locked = False
            current_stage.locked_by = None

        # Activate the target stage
        target_stage.is_current = True

        # Create new activity log entry
        new_assoc = StageContentAssociation(
            section_id=form.section_id,
            stage_id=target_stage.id,
            content_id=new_content_id,
            from_stage_id=current_stage.id,
            action=form.action,
            user_id=form.user_id,
            is_current=True,
            comments=form.comments,
            created_by=form.user_id,
            updated_by=form.user_id
        )
        db.add(new_assoc)
        await db.commit()
        await db.refresh(new_assoc)

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Stage advanced successfully",
            data={
                "association_id": new_assoc.id,
                "content_id": new_content_id,
                "from_stage_id": current_stage.id,
                "current_stage_id": target_stage.id,
                "current_stage_name": target_stage.stage_name,
                "action": form.action
            }
        )

    except Exception as e:
        await db.rollback()
        logger.error(f"Error advancing workflow stage: {str(e)}")
        return StandardResponse(status=ResponseStatus.ERROR, message=f"Error advancing workflow stage: {str(e)}", data=None)
