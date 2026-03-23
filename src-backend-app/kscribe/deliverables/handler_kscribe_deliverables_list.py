"""
KScribe – Deliverable List Handler

Returns all deliverables within a KScribe module that the user can see.

Visibility rules (any one is sufficient):
  1. User has VIEW+ at module level  → sees ALL deliverables in it
  2. User has VIEW+ at deliverable level (direct or team)
  3. User has VIEW+ at any section within the deliverable

Rule 3 is critical for navigation: a user granted access to a single section
must still be able to see and open the parent deliverable.

Performance:
  • 1 DB query: module + deliverables + sections via LEFT JOINs
  • PermissionChecker loads trial permissions on first check_*() call
    (5 queries cold per trial, 0 on Redis hit)
  • All subsequent checks for same trial use Redis cache (shared across containers)
  • Visibility decisions are pure Python from cached permission data
"""

import logging
from typing import Optional, List

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import aliased
from sqlalchemy.ext.asyncio import AsyncSession

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import (
    MyTrialModule,
    MyTrialDeliverable,
    MyTrialSection,
)
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker

logger = logging.getLogger(__name__)


class KScribeDeliverableListForm(BaseModel):
    trial_id: int
    module_id: int
    user_id: int
    org_id: int


async def handler(form: KScribeDeliverableListForm, db: AsyncSession) -> StandardResponse:
    """
    Return all deliverables in the given KScribe module that the requesting
    user has at least VIEW access to (directly, via module grant, or via any
    section within the deliverable).
    """
    try:
        # ── Step 1: Instantiate permission checker ────────────────────────
        checker = PermissionChecker(db)

        # ── Step 2: Fetch all deliverables + sections in one query ────────
        Section = aliased(MyTrialSection, flat=True)

        rows = (await db.execute(
            select(MyTrialDeliverable, Section)
            .join(
                Section,
                Section.deliverable_id == MyTrialDeliverable.id,
                isouter=True,
            )
            .where(
                MyTrialDeliverable.module_id == form.module_id,
                MyTrialDeliverable.trial_id == form.trial_id,
                MyTrialDeliverable.is_active == True,
            )
            .order_by(
                MyTrialDeliverable.sequence_order.nullslast(),
                MyTrialDeliverable.deliverable_name,
                Section.sequence_order.nullslast(),
                Section.section_name,
            )
        )).all()

        # Deduplicate and group active sections by deliverable in a single pass
        seen_deliverables: dict = {}
        sections_by_deliverable: dict = {}

        for deliverable, section in rows:
            if deliverable.id not in seen_deliverables:
                seen_deliverables[deliverable.id] = deliverable
                sections_by_deliverable[deliverable.id] = []
            if section is not None and section.is_active:
                sections_by_deliverable[deliverable.id].append(section)

        if not seen_deliverables:
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="No deliverables found for this module",
                data={"deliverables": [], "total": 0},
            )

        # ── Step 3: Resolve visibility per deliverable ────────────────────
        visible: list = []

        for deliv_id, deliverable in seen_deliverables.items():
            has_deliv_access, _ = await checker.check_deliverable_access(
                user_id=form.user_id,
                org_id=form.org_id,
                trial_id=form.trial_id,
                module_id=form.module_id,
                deliverable_id=deliv_id,
                required_level=AccessLevel.VIEW,
            )
            if not has_deliv_access:
                # Fall back: visible if user has access to any section within it
                can_see = False
                for s in sections_by_deliverable.get(deliv_id, []):
                    has_section_access, _ = await checker.check_section_access(
                        user_id=form.user_id,
                        org_id=form.org_id,
                        trial_id=form.trial_id,
                        module_id=form.module_id,
                        deliverable_id=deliv_id,
                        section_id=s.id,
                        required_level=AccessLevel.VIEW,
                    )
                    if has_section_access:
                        can_see = True
                        break
                if not can_see:
                    continue

            visible.append({
                "id": deliverable.id,
                "deliverable_name": deliverable.deliverable_name,
                "deliverable_description": deliverable.deliverable_description,
                "deliverable_uq_id": deliverable.deliverable_uq_id.value if deliverable.deliverable_uq_id else None,
                "status": deliverable.status.value if deliverable.status else None,
                "stage": deliverable.stage,
                "category": deliverable.category,
                "tags": deliverable.tags,
                "notes": deliverable.notes,
                "sequence_order": deliverable.sequence_order,
            })


        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Deliverables retrieved successfully",
            data={
                "trial_id": form.trial_id,
                "module_id": form.module_id,
                "deliverables": visible,
                "total": len(visible),
            },
        )

    except Exception as e:
        logger.error(f"Error retrieving KScribe deliverable list: {e}", exc_info=True)
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message="An error occurred while retrieving deliverables",
            data=None,
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = KScribeDeliverableListForm(
        trial_id=2,
        module_id=1,
        user_id=1,
        org_id=1,
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
