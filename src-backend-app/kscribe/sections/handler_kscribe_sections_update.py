"""
KScribe – Section Update Handler

Updates the status, tags, and/or notes of a KScribe section.

Only fields that are explicitly provided in the request body will be modified
(partial update semantics via model_dump(exclude_unset=True)).

Permission required: MEMBER access at section (or parent) level.
Kitsa admins bypass the permission check.
"""

import logging
from typing import Optional, List

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialSection
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker

logger = logging.getLogger(__name__)


class KScribeSectionUpdateForm(BaseModel):
    """Form for partially updating a KScribe section (status, tags, notes)."""

    # Path / context identifiers
    section_id:     int  = Field(..., description="Section ID to update")
    deliverable_id: int  = Field(..., description="Deliverable ID")
    trial_id:       int  = Field(..., description="Trial ID")
    module_id:      int  = Field(..., description="Module ID")
    user_id:        int  = Field(..., description="ID of the requesting user")
    org_id:         int  = Field(..., description="Organisation ID of the requesting user")
    is_kitsa_admin: bool = Field(False, description="Whether the user is a Kitsa platform admin")

    # Updateable fields – all optional so callers only send what they want to change
    status: Optional[str]       = Field(None, description="New section status")
    tags:   Optional[List[str]] = Field(None, description="Tags to set (replaces existing list)")
    notes:  Optional[str]       = Field(None, description="Notes to set (replaces existing value)")


async def handler(form: KScribeSectionUpdateForm, db: AsyncSession) -> StandardResponse:
    """
    Partially update a KScribe section.

    Only ``status``, ``tags``, and ``notes`` may be changed via this endpoint.
    Fields that are absent from the request body are left untouched.

    Args:
        form: KScribeSectionUpdateForm with the fields to update.
        db:   Async database session.

    Returns:
        StandardResponse with the updated section data.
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

        # ── Step 2: Fetch the section ─────────────────────────────────────────
        result = await db.execute(
            select(MyTrialSection).where(
                MyTrialSection.id == form.section_id,
                MyTrialSection.trial_id == form.trial_id,
                MyTrialSection.module_id == form.module_id,
                MyTrialSection.deliverable_id == form.deliverable_id,
                MyTrialSection.is_active == True,
            )
        )
        section = result.scalar_one_or_none()

        if not section:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Section not found",
                data=None,
            )

        # ── Step 3: Permission check ──────────────────────────────────────────
        if not form.is_kitsa_admin:
            checker = PermissionChecker(db)
            has_access, access_level = await checker.check_section_access(
                user_id=form.user_id,
                org_id=form.org_id,
                trial_id=form.trial_id,
                module_id=form.module_id,
                deliverable_id=form.deliverable_id,
                section_id=form.section_id,
                required_level=AccessLevel.MEMBER,
            )
            if not has_access:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=(
                        f"Insufficient permissions to update this section. "
                        f"Required: MEMBER, Current: {access_level.value}"
                    ),
                    data=None,
                )

        # ── Step 4: Apply updates ─────────────────────────────────────────────
        if "status" in update_fields:
            section.status = update_fields["status"]

        if "tags" in update_fields:
            tags = update_fields["tags"]
            # Deduplicate while preserving a deterministic result
            section.tags = list(set(tags)) if tags is not None else []

        if "notes" in update_fields:
            section.notes = update_fields["notes"]

        section.updated_by = form.user_id

        await db.commit()
        await db.refresh(section)

        # ── Step 5: Return updated section ────────────────────────────────────
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Section updated successfully",
            data={
                "id": section.id,
                "trial_id": section.trial_id,
                "module_id": section.module_id,
                "deliverable_id": section.deliverable_id,
                "section_name": section.section_name,
                "section_type": section.section_type.value if section.section_type else None,
                "status": section.status.value if section.status else None,
                "tags": section.tags or [],
                "notes": section.notes,
                "updated_at": section.updated_at.isoformat() if section.updated_at else None,
            },
        )

    except Exception as e:
        logger.error(f"Error updating KScribe section: {e}", exc_info=True)
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to update section: {str(e)}",
            data=None,
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = KScribeSectionUpdateForm(
        section_id=22,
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
