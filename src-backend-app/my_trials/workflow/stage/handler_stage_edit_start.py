import logging
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialStage
from common.sqlalchemy_models.my_trials._main.approval import StageContent, StageContentAssociation
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker

logger = logging.getLogger(__name__)


class EditStartForm(BaseModel):
    deliverable_id  : int = Field(..., description="Deliverable ID")
    section_id      : int = Field(..., description="Section ID")
    stage_id        : int = Field(..., description="Stage ID to lock for editing")
    user_id         : int = Field(..., description="User ID of the requester")
    org_id          : int = Field(..., description="Organization ID")


async def handler(form: EditStartForm, db: DBSession):
    """Lock a stage for editing. If no content exists yet, creates an empty StageContent + StageContentAssociation."""
    try:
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
            return StandardResponse(status=ResponseStatus.ERROR, message="This stage is not editable", data=None)

        # Permission check
        checker = PermissionChecker(db)
        has_access, _ = await checker.check_stage_access(
            user_id=form.user_id,
            org_id=form.org_id,
            trial_id=stage.trial_id,
            section_id=form.section_id,
            stage_id=form.stage_id,
            required_level=AccessLevel.MEMBER
        )
        if not has_access:
            return StandardResponse(status=ResponseStatus.ERROR, message="Access denied to this stage", data=None)

        if stage.is_locked and stage.locked_by != form.user_id:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Stage is currently locked by another user",
                data={"locked_by": stage.locked_by}
            )

        # Find existing content association for this stage
        assoc_result = await db.execute(
            select(StageContentAssociation).where(
                StageContentAssociation.section_id == form.section_id,
                StageContentAssociation.stage_id == form.stage_id,
                StageContentAssociation.is_current == True
            )
        )
        assoc = assoc_result.scalars().first()

        if assoc:
            # Load existing content
            content_result = await db.execute(
                select(StageContent).where(StageContent.id == assoc.content_id)
            )
            content = content_result.scalars().first()
        else:
            # No content yet — create empty StageContent + StageContentAssociation
            content = StageContent(
                section_id=form.section_id,
                content="",
                created_by=form.user_id,
                updated_by=form.user_id
            )
            db.add(content)
            await db.flush()

            assoc = StageContentAssociation(
                section_id=form.section_id,
                stage_id=form.stage_id,
                content_id=content.id,
                action="start",
                user_id=form.user_id,
                is_current=True,
                created_by=form.user_id,
                updated_by=form.user_id
            )
            db.add(assoc)
            await db.flush()

        # Lock the stage
        stage.is_locked = True
        stage.locked_by = form.user_id
        await db.commit()

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Stage locked for editing",
            data={
                "stage_id": stage.id,
                "section_id": form.section_id,
                "is_locked": True,
                "locked_by": form.user_id,
                "content_id": content.id if content else None,
                "association_id": assoc.id,
                "content": content.content if content else ""
            }
        )

    except Exception as e:
        await db.rollback()
        logger.error(f"Error starting stage edit: {str(e)}")
        return StandardResponse(status=ResponseStatus.ERROR, message=f"Error starting stage edit: {str(e)}", data=None)


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = EditStartForm(
        deliverable_id=17,
        section_id=22,
        stage_id=1,
        user_id=1,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
