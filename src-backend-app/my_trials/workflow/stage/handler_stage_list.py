import logging
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialStage
from common.sqlalchemy_models.my_trials._main.approval import StageContentAssociation
from common.permissions.permission_checker import PermissionChecker
from common.sqlalchemy_models.user.user import User

logger = logging.getLogger(__name__)


class GetStageListForm(BaseModel):
    deliverable_id      : int = Field(..., description="Deliverable ID")
    section_id          : int = Field(..., description="Section ID")
    user_id             : int = Field(..., description="User ID of the requester")
    org_id              : int = Field(..., description="Organization ID")


class StageMember(BaseModel):
    user_id: int
    profile_photo_thumbnail_url: Optional[str] = None


class StageDetail(BaseModel):
    stage_id            : int
    workflow_id         : int
    stage_name          : str
    stage_type          : str
    sequence_order      : int
    description         : Optional[str] = None
    is_current          : Optional[bool] = False
    is_locked           : Optional[bool] = False
    locked_by           : Optional[int] = None
    is_editable         : Optional[bool] = False
    needs_feedback      : Optional[bool] = False
    needs_comment       : Optional[bool] = False
    needs_content       : Optional[bool] = False
    is_skippable        : Optional[bool] = None
    status              : Optional[str] = None
    members             : List[StageMember]
    min_approvers       : Optional[int] = None
    max_approvers       : Optional[int] = None
    workflow_actions    : Optional[List[Dict[str, Any]]] = None
    content_id          : Optional[int] = None
    association_id      : Optional[int] = None


class StageListResponse(BaseModel):
    deliverable_id  : int
    section_id      : int
    workflow_stages : List[StageDetail]


async def handler(form: GetStageListForm, db: DBSession):
    """Get all workflow stages for a section with member assignments."""
    try:
        stages_result = await db.execute(
            select(MyTrialStage).where(
                MyTrialStage.deliverable_id == form.deliverable_id,
                MyTrialStage.section_id == form.section_id
            ).options(
                joinedload(MyTrialStage.stage_access)
            ).order_by(MyTrialStage.sequence_order)
        )
        stages = stages_result.scalars().unique().all()

        if not stages:
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="Workflow not yet assigned",
                data=StageListResponse(
                    deliverable_id=form.deliverable_id,
                    section_id=form.section_id,
                    workflow_stages=[]
                ).model_dump()
            )

        first = stages[0]
        checker = PermissionChecker(db)
        has_access, _ = await checker.check_section_access(
            user_id=form.user_id,
            org_id=form.org_id,
            trial_id=first.trial_id,
            module_id=first.module_id,
            deliverable_id=form.deliverable_id,
            section_id=form.section_id
        )
        if not has_access:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Access denied: you do not have access to this section",
                data=None
            )

        all_member_ids = {
            access.user_id
            for stage in stages
            for access in stage.stage_access
            if access.is_active
        }
        users_result = await db.execute(
            select(User.id, User.profile_photo_thumbnail_url).where(User.id.in_(all_member_ids))
        )
        user_photo_map: Dict[int, Optional[str]] = {
            row.id: row.profile_photo_thumbnail_url for row in users_result.all()
        }

        stage_type_to_id: Dict[str, int] = {
            s.stage_type.value: s.id for s in stages if s.stage_type
        }

        # Fetch current content associations for all stages in one query
        stage_ids = [s.id for s in stages]
        assoc_result = await db.execute(
            select(StageContentAssociation).where(
                StageContentAssociation.stage_id.in_(stage_ids),
                StageContentAssociation.is_current == True
            )
        )
        assoc_map: Dict[int, StageContentAssociation] = {
            a.stage_id: a for a in assoc_result.scalars().all()
        }

        stage_details = []
        for stage in stages:
            active_member_ids = [access.user_id for access in stage.stage_access if access.is_active]
            members = [
                StageMember(user_id=uid, profile_photo_thumbnail_url=user_photo_map.get(uid))
                for uid in active_member_ids
            ]
            enriched_actions = None
            if stage.workflow_actions:
                enriched_actions = [
                    {**action, "stage_id": stage_type_to_id.get(action.get("stage_type"))}
                    for action in stage.workflow_actions
                ]
            stage_details.append(StageDetail(
                stage_id=stage.id,
                workflow_id=stage.workflow_id,
                stage_name=stage.stage_name,
                stage_type=stage.stage_type.value if stage.stage_type else None,
                sequence_order=stage.sequence_order,
                description=stage.stage_description,
                is_current=stage.is_current,
                is_locked=stage.is_locked,
                locked_by=stage.locked_by,
                is_editable=stage.is_editable,
                needs_feedback=stage.needs_feedback,
                needs_comment=stage.needs_comment,
                needs_content=stage.needs_content,
                is_skippable=stage.is_skippable,
                status=stage.status,
                members=members,
                min_approvers=stage.min_approvers,
                max_approvers=stage.max_approvers,
                workflow_actions=enriched_actions,
                content_id=assoc_map[stage.id].content_id if stage.id in assoc_map else None,
                association_id=assoc_map[stage.id].id if stage.id in assoc_map else None
            ))

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Workflow stages retrieved successfully",
            data=StageListResponse(
                deliverable_id=form.deliverable_id,
                section_id=form.section_id,
                workflow_stages=stage_details
            ).model_dump()
        )

    except Exception as e:
        logger.error(f"Error retrieving workflow stages: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving workflow stages: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = GetStageListForm(
        deliverable_id=29,
        section_id=58,
        user_id=1,
        org_id=1
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
