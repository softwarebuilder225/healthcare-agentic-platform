import logging
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import aliased

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialStage
from common.sqlalchemy_models.my_trials._main.approval import StageContentAssociation
from common.utils.utils_user_details import _get_user_details
from common.permissions.permission_checker import PermissionChecker

logger = logging.getLogger(__name__)


class GetActivityListForm(BaseModel):
    trial_id        : int = Field(...)
    module_id       : int = Field(...)
    deliverable_id  : int = Field(...)
    section_id      : int = Field(...)
    stage_id        : int = Field(...)
    org_id          : int = Field(...)
    user_id         : int = Field(...)


def _make_label(action: str, stage_name: Optional[str], from_stage_name: Optional[str]) -> str:
    """Build a short human-readable label from an action and stage names."""
    stage = stage_name or "Stage"
    src   = from_stage_name
    a = action.lower()
    if a in ("start", "init", "create"):
        return f"Started {stage}"
    if a == "advance":
        return f"Advanced from {src} to {stage}" if src else f"Advanced to {stage}"
    if a == "retreat":
        return f"Sent Back from {src} to {stage}" if src else f"Retreated to {stage}"
    if a == "submit_for_review":
        return f"Submitted {src or stage} for Review"
    if a == "submit_for_approval":
        return f"Submitted {src or stage} for Approval"
    if a == "request_changes":
        return f"Changes Requested on {src or stage}"
    if a == "approve":
        return f"Approved {src or stage}"
    if a == "reject":
        return f"Rejected {src or stage}"
    # Fallback: title-case the raw action
    label = action.replace("_", " ").title()
    return f"{label}: {stage}" if stage != "Stage" else label


class ActivityEntry(BaseModel):
    association_id  : int
    action          : str
    activity_label  : str
    stage_id        : int
    stage_name      : Optional[str] = None
    from_stage_id   : Optional[int] = None
    from_stage_name : Optional[str] = None
    is_current      : bool
    comments        : Optional[str] = None
    action_metadata : Optional[Dict[str, Any]] = None
    user_details    : Optional[Dict[str, Any]] = None
    created_at      : Optional[str] = None


async def handler(form: GetActivityListForm, db: DBSession):
    try:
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
            return StandardResponse(status=ResponseStatus.ERROR, message="Access denied", data=None)

        StageAlias = aliased(MyTrialStage)
        FromStageAlias = aliased(MyTrialStage)

        rows = (await db.execute(
            select(
                StageContentAssociation,
                StageAlias.stage_name.label('stage_name'),
                FromStageAlias.stage_name.label('from_stage_name'),
            )
            .outerjoin(StageAlias, StageAlias.id == StageContentAssociation.stage_id)
            .outerjoin(FromStageAlias, FromStageAlias.id == StageContentAssociation.from_stage_id)
            .where(StageContentAssociation.section_id == form.section_id)
            .order_by(StageContentAssociation.created_at.desc())
        )).all()

        if not rows:
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="No activity found",
                data={"section_id": form.section_id, "activities": []}
            )

        user_ids = list({a.user_id for a, _, _ in rows if a.user_id})
        user_details_map = await _get_user_details(db, user_ids)

        activities = [
            ActivityEntry(
                association_id=a.id,
                action=a.action,
                activity_label=_make_label(a.action, stage_name, from_stage_name),
                stage_id=a.stage_id,
                stage_name=stage_name,
                from_stage_id=a.from_stage_id,
                from_stage_name=from_stage_name,
                is_current=a.is_current,
                comments=a.comments,
                action_metadata=a.action_metadata,
                user_details=user_details_map.get(a.user_id) if a.user_id else None,
                created_at=a.created_at.isoformat() if a.created_at else None,
            )
            for a, stage_name, from_stage_name in rows
        ]

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(activities)} activity entries",
            data={"section_id": form.section_id, "activities": [e.model_dump() for e in activities]}
        )

    except Exception as e:
        logger.error(f"Error retrieving activity list: {str(e)}")
        return StandardResponse(status=ResponseStatus.ERROR, message=f"Error retrieving activity: {str(e)}", data=None)


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    result = test_handler(handler, GetActivityListForm(
        section_id=22, stage_id=2, trial_id=1, org_id=1, user_id=1
    ), stage='dev', db='t')
    print(result)
