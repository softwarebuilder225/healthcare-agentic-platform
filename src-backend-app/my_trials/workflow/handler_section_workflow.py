import logging
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialSection, MyTrialStage
from common.sqlalchemy_models.my_trials._main.workflow import StageContentAssociation, DirectContentBlock
from common.sqlalchemy_models.my_trials._main.enum import WorkflowType, AccessLevel
from common.sqlalchemy_models.user.user import User
from common.permissions.permission_checker import PermissionChecker

logger = logging.getLogger(__name__)


class GetSectionWorkflowForm(BaseModel):
    trial_id        : int = Field(..., description="Trial ID")
    module_id       : int = Field(..., description="Module ID")
    deliverable_id  : int = Field(..., description="Deliverable ID")
    section_id      : int = Field(..., description="Section ID")
    user_id         : int = Field(..., description="User ID of the requester")
    org_id          : int = Field(..., description="Organization ID")


async def handler(form: GetSectionWorkflowForm, db: DBSession):
    """
    Returns the workflow type for a section plus the data needed to render it:
    - workflow_type = 'approval'  → workflow_stages list (stages with members, content refs)
    - workflow_type = 'direct'    → blocks list (content blocks)
    """
    try:
        checker = PermissionChecker(db)
        has_access, _ = await checker.check_section_access(
            user_id=form.user_id,
            org_id=form.org_id,
            trial_id=form.trial_id,
            module_id=form.module_id,
            deliverable_id=form.deliverable_id,
            section_id=form.section_id,
        )
        if not has_access:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Access denied: you do not have access to this section",
                data=None,
            )

        section_result = await db.execute(
            select(MyTrialSection).where(MyTrialSection.id == form.section_id)
        )
        section = section_result.scalar_one_or_none()
        if not section:
            return StandardResponse(status=ResponseStatus.ERROR, message="Section not found", data=None)

        workflow_type = section.workflow_type.value if section.workflow_type else WorkflowType.APPROVAL.value
        workflow_id = section.workflow_id

        # ------------------------------------------------------------------
        # APPROVAL workflow
        # ------------------------------------------------------------------
        if workflow_type == WorkflowType.APPROVAL.value:
            stages_result = await db.execute(
                select(MyTrialStage)
                .where(
                    MyTrialStage.deliverable_id == form.deliverable_id,
                    MyTrialStage.section_id == form.section_id,
                )
                .options(joinedload(MyTrialStage.stage_access))
                .order_by(MyTrialStage.sequence_order)
            )
            stages = stages_result.scalars().unique().all()

            all_member_ids = {
                access.user_id
                for stage in stages
                for access in stage.stage_access
                if access.is_active
            }
            user_photo_map: Dict[int, Optional[str]] = {}
            if all_member_ids:
                users_result = await db.execute(
                    select(User.id, User.profile_photo_thumbnail_url).where(User.id.in_(all_member_ids))
                )
                user_photo_map = {row.id: row.profile_photo_thumbnail_url for row in users_result.all()}

            stage_type_to_id: Dict[str, int] = {
                s.stage_type.value: s.id for s in stages if s.stage_type
            }
            stage_type_to_sequence: Dict[str, int] = {
                s.stage_type.value: s.sequence_order for s in stages if s.stage_type
            }

            stage_ids = [s.id for s in stages]

            # Get per-stage permissions for the requesting user (single cached call)
            stage_perms = await checker.get_section_stage_permissions(
                user_id=form.user_id,
                org_id=form.org_id,
                trial_id=form.trial_id,
                section_id=form.section_id,
            )

            assoc_map: Dict[int, StageContentAssociation] = {}
            if stage_ids:
                assoc_result = await db.execute(
                    select(StageContentAssociation).where(
                        StageContentAssociation.stage_id.in_(stage_ids),
                        StageContentAssociation.is_current == True,
                    )
                )
                assoc_map = {a.stage_id: a for a in assoc_result.scalars().all()}

            workflow_stages = []
            for stage in stages:
                active_member_ids = [a.user_id for a in stage.stage_access if a.is_active]
                members = [
                    {"user_id": uid, "profile_photo_thumbnail_url": user_photo_map.get(uid)}
                    for uid in active_member_ids
                ]
                enriched_actions = None
                if stage.workflow_actions:
                    enriched_actions = sorted(
                        [
                            {**action, "stage_id": stage_type_to_id.get(action.get("stage_type"))}
                            for action in stage.workflow_actions
                        ],
                        key=lambda a: stage_type_to_sequence.get(a.get("stage_type"), 0),
                    )
                assoc = assoc_map.get(stage.id)
                has_stage_access = (
                    stage.id in stage_perms
                    and stage_perms[stage.id] >= AccessLevel.MEMBER
                )
                stage_entry = {
                    "stage_id": stage.id,
                    "workflow_id": stage.workflow_id,
                    "stage_name": stage.stage_name,
                    "stage_type": stage.stage_type.value if stage.stage_type else None,
                    "sequence_order": stage.sequence_order,
                    "description": stage.stage_description,
                    "is_current": stage.is_current,
                    "is_locked": stage.is_locked,
                    "locked_by": stage.locked_by,
                    "needs_feedback": stage.needs_feedback,
                    "needs_comment": stage.needs_comment,
                    "needs_content": stage.needs_content,
                    "is_skippable": stage.is_skippable,
                    "status": stage.status,
                    "members": members,
                    "min_approvers": stage.min_approvers,
                    "max_approvers": stage.max_approvers,
                    "content_id": assoc.content_id if assoc else None,
                    "association_id": assoc.id if assoc else None,
                    "is_editable": stage.is_editable if has_stage_access else False,
                    "workflow_actions": enriched_actions if has_stage_access else None,
                }
                workflow_stages.append(stage_entry)

            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="Section workflow retrieved successfully",
                data={
                    "section_id": form.section_id,
                    "deliverable_id": form.deliverable_id,
                    "workflow_type": workflow_type,
                    "workflow_id": workflow_id,
                    "workflow_stages": workflow_stages,
                    "blocks": None,
                },
            )

        # ------------------------------------------------------------------
        # DIRECT workflow
        # ------------------------------------------------------------------
        blocks_result = await db.execute(
            select(DirectContentBlock)
            .where(
                DirectContentBlock.section_id == form.section_id,
                DirectContentBlock.is_current == True,
            )
            .order_by(DirectContentBlock.sequence_order, DirectContentBlock.id)
        )
        blocks = blocks_result.scalars().all()

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Section workflow retrieved successfully",
            data={
                "section_id": form.section_id,
                "deliverable_id": form.deliverable_id,
                "workflow_type": workflow_type,
                "workflow_id": workflow_id,
                "workflow_stages": None,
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
                ],
            },
        )

    except Exception as e:
        logger.error(f"Error retrieving section workflow: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving section workflow: {str(e)}",
            data=None,
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    req = GetSectionWorkflowForm(
        user_id=1,
        org_id=1,
        trial_id=1,
        module_id=1,
        deliverable_id=29,
        section_id=57,
    )
    print(test_handler(handler, req, stage='dev', db='t'))
