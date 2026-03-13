import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialStage
from common.sqlalchemy_models.my_trials._main.workflow import StageContent, StageContentAssociation
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker

logger = logging.getLogger(__name__)


class AdvanceStageForm(BaseModel):
    deliverable_id  : int = Field(..., description="Deliverable ID")
    section_id      : int = Field(..., description="Section ID")
    current_stage_id: int = Field(..., description="ID of the current stage being transitioned from")
    target_stage_id : int = Field(..., description="ID of the stage to move to")
    action          : str = Field(..., description="Transition action label (e.g. advance, retreat, approve, reject)")
    comments        : Optional[str] = Field(default=None, description="Optional comments for this transition")
    user_id         : Optional[int] = Field(default=None, description="User ID of the requester")
    org_id          : Optional[int] = Field(default=None, description="Organization ID")


async def handler(form: AdvanceStageForm, db: DBSession):
    """Move the workflow to a target stage, copying content when the target is editable."""
    try:
        # Load current and target stages in one query
        stages_result = await db.execute(
            select(MyTrialStage).where(
                MyTrialStage.id.in_([form.current_stage_id, form.target_stage_id]),
                MyTrialStage.section_id == form.section_id
            )
        )
        stages = {s.id: s for s in stages_result.scalars().all()}

        current_stage = stages.get(form.current_stage_id)
        if not current_stage:
            return StandardResponse(status=ResponseStatus.ERROR, message="Current stage not found for this section", data=None)

        target_stage = stages.get(form.target_stage_id)
        if not target_stage:
            return StandardResponse(status=ResponseStatus.ERROR, message="Target stage not found for this section", data=None)

        # Permission check on current stage
        checker = PermissionChecker(db)
        has_access, _ = await checker.check_stage_access(
            user_id=form.user_id,
            org_id=form.org_id,
            trial_id=current_stage.trial_id,
            section_id=form.section_id,
            stage_id=form.current_stage_id,
            required_level=AccessLevel.MEMBER
        )
        if not has_access:
            return StandardResponse(status=ResponseStatus.ERROR, message="Access denied to this stage", data=None)

        # Find current association
        current_assoc_result = await db.execute(
            select(StageContentAssociation).where(
                StageContentAssociation.stage_id == form.current_stage_id,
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
            new_content = StageContent(
                section_id=form.section_id,
                content=existing_content.content if existing_content else "",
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


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = AdvanceStageForm(
        deliverable_id=17,
        section_id=22,
        current_stage_id=1,
        target_stage_id=2,
        action='advance',
        user_id=1,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
