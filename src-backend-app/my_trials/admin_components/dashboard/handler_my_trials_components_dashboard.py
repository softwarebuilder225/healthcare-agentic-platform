"""
Handler: Trial Components Dashboard
Get complete hierarchical structure of a trial including modules, deliverables, sections, and stages
"""

from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import aliased

from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import (
    MyTrialModule,
    MyTrialDeliverable,
    MyTrialSection,
    MyTrialStage,
)


class TrialComponentsForm(BaseModel):
    """Form for getting trial components"""
    trial_id: int = Field(..., description="Trial ID to get components for")
    user_id: Optional[int] = None
    org_id: Optional[int] = None


async def handler(form: TrialComponentsForm, db: AsyncSession) -> StandardResponse:
    """
    Get complete hierarchical structure of trial
    Returns modules with nested deliverables, sections, and stages
    
    Args:
        form: Trial components form data
        db: Database session
        
    Returns:
        StandardResponse with hierarchical structure
    """
    try:
        # ── SINGLE JOIN across all four hierarchy levels ───────────────────────
        # Stage is optional (LEFT JOIN) so sections with no stages still appear.
        # The DB returns one row per (module, deliverable, section, stage) tuple,
        # ordered so we can assemble the nested tree in a single forward pass.
        Deliverable = aliased(MyTrialDeliverable, flat=True)
        Section     = aliased(MyTrialSection,     flat=True)
        Stage       = aliased(MyTrialStage,       flat=True)

        rows = (await db.execute(
            select(MyTrialModule, Deliverable, Section, Stage)
            .join(Deliverable, Deliverable.module_id      == MyTrialModule.id,  isouter=True)
            .join(Section,     Section.deliverable_id     == Deliverable.id,    isouter=True)
            .join(Stage,       Stage.section_id           == Section.id,        isouter=True)
            .where(MyTrialModule.trial_id == form.trial_id)
            .order_by(
                MyTrialModule.sequence_order.nullslast(), MyTrialModule.module_name,
                Deliverable.sequence_order.nullslast(),   Deliverable.deliverable_name,
                Section.sequence_order.nullslast(),       Section.section_name,
                Stage.sequence_order.nullslast(),         Stage.stage_name,
            )
        )).all()

        # ── Assemble nested tree in one Python pass ────────────────────────────
        # Use insertion-ordered dicts keyed by ID to deduplicate parent rows.
        modules_map:      dict = {}
        deliverables_map: dict = {}
        sections_map:     dict = {}

        for module, deliverable, section, stage in rows:
            if module.id not in modules_map:
                modules_map[module.id] = {
                    "id": module.id,
                    "module_uq_id": module.module_uq_id.value if module.module_uq_id else None,
                    "name": module.module_name,
                    "sequence_order": module.sequence_order if module.sequence_order is not None else 0,
                    "deliverables": [],
                }

            if deliverable is None:
                continue
            if deliverable.id not in deliverables_map:
                d_entry = {
                    "id": deliverable.id,
                    "deliverable_uq_id": deliverable.deliverable_uq_id.value if deliverable.deliverable_uq_id else None,
                    "name": deliverable.deliverable_name,
                    "sequence_order": deliverable.sequence_order if deliverable.sequence_order is not None else 0,
                    "sections": [],
                }
                deliverables_map[deliverable.id] = d_entry
                modules_map[module.id]["deliverables"].append(d_entry)

            if section is None:
                continue
            if section.id not in sections_map:
                s_entry = {
                    "id": section.id,
                    "section_uq_id": section.section_type.value if section.section_type else None,
                    "name": section.section_name,
                    "sequence_order": section.sequence_order if section.sequence_order is not None else 0,
                    "stages": [],
                }
                sections_map[section.id] = s_entry
                deliverables_map[deliverable.id]["sections"].append(s_entry)

            if stage is not None:
                sections_map[section.id]["stages"].append({
                    "id": stage.id,
                    "stage_type": stage.stage_type.value if stage.stage_type else None,
                    "name": stage.stage_name,
                    "sequence_order": stage.sequence_order if stage.sequence_order is not None else 0,
                })

        components = list(modules_map.values())

        # Calculate summary statistics
        total_modules      = len(modules_map)
        total_deliverables = len(deliverables_map)
        total_sections     = len(sections_map)
        total_stages       = sum(len(s["stages"]) for s in sections_map.values())
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved trial components: {total_modules} modules, {total_deliverables} deliverables, {total_sections} sections, {total_stages} stages",
            data={
                "trial_id": form.trial_id,
                "components": components,
                "summary": {
                    "total_modules": total_modules,
                    "total_deliverables": total_deliverables,
                    "total_sections": total_sections,
                    "total_stages": total_stages
                }
            }
        )
        
    except Exception as e:
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Failed to get trial components: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = TrialComponentsForm(
        trial_id=2,
        user_id=1,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
