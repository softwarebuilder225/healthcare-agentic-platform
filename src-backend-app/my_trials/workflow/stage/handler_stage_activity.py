import logging
from typing import Optional, Any, Dict, List
from datetime import datetime
from pydantic import BaseModel, Field
from sqlalchemy import select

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
        # Load any stage to get trial/module context for permission check
        stage_result = await db.execute(
            select(MyTrialStage).where(
                MyTrialStage.section_id == form.section_id,
                MyTrialStage.deliverable_id == form.deliverable_id
            ).limit(1)
        )
        any_stage = stage_result.scalars().first()
        if not any_stage:
            return StandardResponse(status=ResponseStatus.ERROR, message="No stages found for this section", data=None)

        # Permission check
        checker = PermissionChecker(db)
        has_access, _ = await checker.check_section_access(
            user_id=form.user_id,
            org_id=form.org_id,
            trial_id=any_stage.trial_id,
            module_id=any_stage.module_id,
            deliverable_id=form.deliverable_id,
            section_id=form.section_id,
            required_level=AccessLevel.VIEW
        )
        if not has_access:
            return StandardResponse(status=ResponseStatus.ERROR, message="Access denied to this section", data=None)

        # Load all activity associations ordered newest first
        assoc_result = await db.execute(
            select(StageContentAssociation).where(
                StageContentAssociation.section_id == form.section_id
            ).order_by(StageContentAssociation.created_at.desc())
        )
        associations = assoc_result.scalars().all()

        # Build a stage name lookup
        all_stage_ids = set()
        for a in associations:
            all_stage_ids.add(a.stage_id)
            if a.from_stage_id:
                all_stage_ids.add(a.from_stage_id)

        stages_result = await db.execute(
            select(MyTrialStage.id, MyTrialStage.stage_name).where(MyTrialStage.id.in_(all_stage_ids))
        )
        stage_name_map: Dict[int, str] = {row.id: row.stage_name for row in stages_result.all()}

        activity = [
            ActivityEntry(
                association_id=a.id,
                action=a.action,
                stage_id=a.stage_id,
                stage_name=stage_name_map.get(a.stage_id),
                from_stage_id=a.from_stage_id,
                from_stage_name=stage_name_map.get(a.from_stage_id) if a.from_stage_id else None,
                content_id=a.content_id,
                user_id=a.user_id,
                is_current=a.is_current,
                comments=a.comments,
                action_metadata=a.action_metadata,
                created_at=a.created_at
            )
            for a in associations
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
