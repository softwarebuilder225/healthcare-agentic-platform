"""
KScribe – Section List Handler

Returns all sections within a deliverable that the user can see.

Visibility rules (checked in order, first match wins):
  2. Section-level DENY        → blocked, even if deliverable/module/trial grants VIEW+
  3. Section-level VIEW+       → sees that section
  4. Deliverable/module/trial VIEW+ (inherited) → sees section

Performance:
  • 1 DB query: all sections for the deliverable
  • PermissionChecker loads trial permissions on first check_*() call
    (5 queries cold per trial, 0 on Redis hit)
  • All subsequent checks for same trial use Redis cache (shared across containers)
  • Visibility decisions are pure Python from cached permission data
"""

import logging
from typing import List

from pydantic import BaseModel
from sqlalchemy import select, and_, or_, cast, String, exists, literal
from sqlalchemy.ext.asyncio import AsyncSession

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialSection, MyTrialDeliverable
from common.sqlalchemy_models.my_trials._main.reference_tables import RefSections
from common.sqlalchemy_models.my_trials._main.enum import AccessLevel
from common.permissions.permission_checker import PermissionChecker

logger = logging.getLogger(__name__)


class KScribeSectionListForm(BaseModel):
    trial_id: int
    module_id: int
    deliverable_id: int
    user_id: int
    org_id: int


async def handler(form: KScribeSectionListForm, db: AsyncSession) -> StandardResponse:
    """
    Return all sections in the given deliverable that the requesting user
    has at least VIEW access to.
    """
    try:
        # ── Step 1: Instantiate permission checker ────────────────────────
        checker = PermissionChecker(db)

        # ── Step 2: Fetch all sections for this deliverable ───────────────
        # Use a correlated EXISTS subquery for is_virtual to avoid fan-out
        # from the OR join condition (specific deliverable_uq_id OR '__all__').
        is_virtual_subq = (
            select(literal(1))
            .where(
                RefSections.section_type == MyTrialSection.section_type,
                or_(
                    RefSections.deliverable_uq_id == cast(MyTrialDeliverable.deliverable_uq_id, String),
                    RefSections.deliverable_uq_id == '__all__',
                ),
                RefSections.is_virtual == True,
            )
            .correlate(MyTrialSection, MyTrialDeliverable)
            .exists()
            .label('is_virtual')
        )

        rows = (await db.execute(
            select(MyTrialSection, is_virtual_subq)
            .join(MyTrialDeliverable, MyTrialSection.deliverable_id == MyTrialDeliverable.id)
            .where(
                MyTrialSection.deliverable_id == form.deliverable_id,
                MyTrialSection.module_id == form.module_id,
                MyTrialSection.trial_id == form.trial_id,
                MyTrialSection.is_active == True,
            )
            .order_by(
                MyTrialSection.sequence_order.nullslast(),
                MyTrialSection.section_name,
            )
        )).all()

        if not rows:
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="No sections found for this deliverable",
                data={"sections": [], "total": 0},
            )

        # ── Step 3: Resolve visibility per section ────────────────────────
        visible: List[dict] = []
        virtual: List[dict] = []

        for section, is_virtual in rows:
            # Always check section-level access — respects DENY even when
            # deliverable/module/trial grants VIEW+
            has_access, _ = await checker.check_section_access(
                user_id=form.user_id,
                org_id=form.org_id,
                trial_id=form.trial_id,
                module_id=form.module_id,
                deliverable_id=form.deliverable_id,
                section_id=section.id,
                required_level=AccessLevel.VIEW,
            )
            if not has_access:
                continue

            entry = {
                "id": section.id,
                "section_name": section.section_name,
                "section_type": section.section_type.value if section.section_type else None,
                "status": section.status.value if section.status else None,
                "sequence_order": section.sequence_order,
                "tags": section.tags or [],
                "notes": section.notes,
            }
            (virtual if is_virtual else visible).append(entry)


        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Sections retrieved successfully",
            data={
                "trial_id": form.trial_id,
                "module_id": form.module_id,
                "deliverable_id": form.deliverable_id,
                "sections": visible,
                "virtual": virtual,
                "total": len(visible),
            },
        )

    except Exception as e:
        logger.error(f"Error retrieving KScribe section list: {e}", exc_info=True)
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message="An error occurred while retrieving sections",
            data=None,
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = KScribeSectionListForm(
        trial_id=2,
        module_id=1,
        deliverable_id=1,
        user_id=1,
        org_id=1,
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
