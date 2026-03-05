"""
KScribe – Deliverable Update Handler

Updates the status, tags, and/or notes of a KScribe deliverable.

Only fields that are explicitly provided in the request body will be modified
(partial update semantics via model_dump(exclude_unset=True)).

Permission required: MEMBER access at deliverable (or parent) level.
Kitsa admins bypass the permission check.
"""

import logging
from typing import Optional, List

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker

logger = logging.getLogger(__name__)


class KScribeDeliverableUpdateForm(BaseModel):
    """Form for partially updating a KScribe deliverable (status, tags, notes)."""

    # Path / context identifiers
    deliverable_id: int = Field(..., description="Deliverable ID to update")
    trial_id: int       = Field(..., description="Trial ID")
    module_id: int      = Field(..., description="Module ID")
    user_id: int        = Field(..., description="ID of the requesting user")
    org_id: int         = Field(..., description="Organisation ID of the requesting user")
    is_kitsa_admin: bool = Field(False, description="Whether the user is a Kitsa platform admin")

    # Updateable fields – all optional so callers only send what they want to change
    status: Optional[str]       = Field(None, description="New deliverable status")
    tags:   Optional[List[str]] = Field(None, description="Tags to set (replaces existing list)")
    notes:  Optional[str]       = Field(None, description="Notes to set (replaces existing value)")


async def handler(form: KScribeDeliverableUpdateForm, db: AsyncSession) -> StandardResponse:
    """
    Partially update a KScribe deliverable.

    Only ``status``, ``tags``, and ``notes`` may be changed via this endpoint.
    Fields that are absent from the request body are left untouched.

    Args:
        form: KScribeDeliverableUpdateForm with the fields to update.
        db:   Async database session.

    Returns:
        StandardResponse with the updated deliverable data.
    """
    try:
        # ── Step 1: Validate that at least one updateable field is provided ──
        update_fields = form.model_dump(
            include={"status", "tags", "notes"},
            exclude_unset=True,
        )
        if not update_fields:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="At least one of 'status', 'tags', or 'notes' must be provided",
                data=None,
            )

        # ── Step 2: Fetch the deliverable ────────────────────────────────────
        result = await db.execute(
            select(MyTrialDeliverable).where(
                MyTrialDeliverable.id == form.deliverable_id,
                MyTrialDeliverable.trial_id == form.trial_id,
                MyTrialDeliverable.module_id == form.module_id,
                MyTrialDeliverable.is_active == True,
            )
        )
        deliverable = result.scalar_one_or_none()

        if not deliverable:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Deliverable not found",
                data=None,
            )

        # ── Step 3: Permission check ─────────────────────────────────────────
        if not form.is_kitsa_admin:
            checker = PermissionChecker(db)
            has_access, access_level = await checker.check_deliverable_access(
                user_id=form.user_id,
                org_id=form.org_id,
                trial_id=form.trial_id,
                module_id=form.module_id,
                deliverable_id=form.deliverable_id,
                required_level=AccessLevel.MEMBER,
            )
            if not has_access:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=(
                        f"Insufficient permissions to update this deliverable. "
                        f"Required: MEMBER, Current: {access_level.value}"
                    ),
                    data=None,
                )

        # ── Step 4: Apply updates ────────────────────────────────────────────
        if "status" in update_fields:
            deliverable.status = update_fields["status"]

        if "tags" in update_fields:
            tags = update_fields["tags"]
            # Deduplicate while preserving a deterministic result
            deliverable.tags = list(set(tags)) if tags is not None else []

        if "notes" in update_fields:
            deliverable.notes = update_fields["notes"]

        deliverable.updated_by = form.user_id

        await db.commit()
        await db.refresh(deliverable)

        # ── Step 5: Return updated deliverable ───────────────────────────────
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Deliverable updated successfully",
            data={
                "id": deliverable.id,
                "trial_id": deliverable.trial_id,
                "module_id": deliverable.module_id,
                "deliverable_name": deliverable.deliverable_name,
                "deliverable_type": deliverable.deliverable_type.value if deliverable.deliverable_type else None,
                "status": deliverable.status.value if deliverable.status else None,
                "tags": deliverable.tags or [],
                "notes": deliverable.notes,
                "updated_at": deliverable.updated_at.isoformat() if deliverable.updated_at else None,
            },
        )

    except Exception as e:
        logger.error(f"Error updating KScribe deliverable: {e}", exc_info=True)
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to update deliverable: {str(e)}",
            data=None,
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = KScribeDeliverableUpdateForm(
        deliverable_id=17,
        trial_id=1,
        module_id=1,
        user_id=41,
        org_id=1,
        is_kitsa_admin=False,
        status="active",
        tags=["tag1", "tag2"],
        notes="Updated notes",
    )

    result = test_handler(handler, request, stage="dev", db="t")
    print(result)
