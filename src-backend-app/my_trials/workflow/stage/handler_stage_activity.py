import logging
from typing import Optional, Any, Dict
from datetime import datetime
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import aliased

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialStage
from common.sqlalchemy_models.my_trials._main.approval import StageContentAssociation
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker

logger = logging.getLogger(__name__)


class GetStageActivityForm(BaseModel):
    deliverable_id  : int = Field(..., description="Deliverable ID")
    section_id      : int = Field(..., description="Section ID")
    module_id       : int = Field(..., description="Module ID")
    trial_id        : int = Field(..., description="Trial ID")
    user_id         : int = Field(..., description="User ID of the requester")
    org_id          : int = Field(..., description="Organization ID")


class ActivityEntry(BaseModel):
    association_id      : int
    action              : str
    stage_id            : int
    stage_name          : Optional[str] = None
    from_stage_id       : Optional[int] = None
    from_stage_name     : Optional[str] = None
    content_id          : Optional[int] = None
    user_id             : int
    is_current          : bool
    comments            : Optional[str] = None
    action_metadata     : Optional[Dict[str, Any]] = None
    created_at          : Optional[datetime] = None


async def handler(form: GetStageActivityForm, db: DBSession):
    """Return the full workflow activity log for a section."""
    try:
        # Permission check
        checker = PermissionChecker(db)
        has_access, _ = await checker.check_section_access(
            user_id=form.user_id,
            org_id=form.org_id,
            trial_id=form.trial_id,
            module_id=form.module_id,
            deliverable_id=form.deliverable_id,
            section_id=form.section_id,
            required_level=AccessLevel.VIEW
        )
        if not has_access:
            return StandardResponse(status=ResponseStatus.ERROR, message="Access denied to this section", data=None)

        # Single query: associations + stage names via LEFT OUTER JOINs
        StageAlias    = aliased(MyTrialStage)
        FromStageAlias = aliased(MyTrialStage)

        rows_result = await db.execute(
            select(
                StageContentAssociation,
                StageAlias.stage_name.label('stage_name'),
                FromStageAlias.stage_name.label('from_stage_name')
            )
            .outerjoin(StageAlias, StageAlias.id == StageContentAssociation.stage_id)
            .outerjoin(FromStageAlias, FromStageAlias.id == StageContentAssociation.from_stage_id)
            .where(StageContentAssociation.section_id == form.section_id)
            .order_by(StageContentAssociation.created_at.desc())
        )
        rows = rows_result.all()

        activity = [
            ActivityEntry(
                association_id=a.id,
                action=a.action,
                stage_id=a.stage_id,
                stage_name=stage_name,
                from_stage_id=a.from_stage_id,
                from_stage_name=from_stage_name,
                content_id=a.content_id,
                user_id=a.user_id,
                is_current=a.is_current,
                comments=a.comments,
                action_metadata=a.action_metadata,
                created_at=a.created_at
            )
            for a, stage_name, from_stage_name in rows
        ]

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Activity log retrieved successfully",
            data={
                "section_id": form.section_id,
                "activity": [entry.model_dump() for entry in activity]
            }
        )

    except Exception as e:
        logger.error(f"Error retrieving stage activity: {str(e)}")
        return StandardResponse(status=ResponseStatus.ERROR, message=f"Error retrieving stage activity: {str(e)}", data=None)


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = GetStageActivityForm(
        deliverable_id=17,
        section_id=22,
        module_id=1,
        trial_id=1,
        user_id=1,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
