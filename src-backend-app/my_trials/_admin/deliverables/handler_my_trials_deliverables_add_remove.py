import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, delete

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.utils.util_user_permissions import check_kitsa_admin_status
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrial, MyTrialDeliverable
from common.sqlalchemy_models.my_trials._main.reference_tables import RefDeliverables
from common.sqlalchemy_models.my_trials._main.enum import DeliverableType

from my_trials.sections.initialize.handler_sections_initialiaze import initialize_auto_sections

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class UpdateMyTrialsDeliverablesForm(BaseModel):
    """Request model for updating deliverables for a trial"""
    user_id: int = Field(..., description="ID of the user making the update")
    org_id: int = Field(..., description="Organization ID")
    my_trials_id: int = Field(..., description="Trial ID to update deliverables for")
    deliverable_uq_ids: List[str] = Field(..., description="List of deliverable unique IDs to keep")
    workflow_definition_id: Optional[int] = Field(1, description="ID of the workflow definition to use for new deliverables (defaults to 1)")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "my_trials_id": 1,
                "deliverable_uq_ids": ["reg_strategy_memo", "full_protocol", "informed_consent_form"]
            }
        }
    }


async def handler(form: UpdateMyTrialsDeliverablesForm, db: DBSession):
    try:
        if not check_kitsa_admin_status(form.user_id, db):
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Permission denied: User is not a Kitsa admin",
                data=None
            )

        # Verify the trial exists
        trial_query = select(MyTrial).where(MyTrial.id == form.my_trials_id)
        trial_result = await db.execute(trial_query)
        trial = trial_result.scalar_one_or_none()
        
        if not trial:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Trial not found",
                data=None
            )
        
        # Validate all deliverable_uq_ids exist in the enum
        try:
            deliverable_enums = [DeliverableType(uq_id) for uq_id in form.deliverable_uq_ids]
        except ValueError as e:
            await db.rollback()
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Invalid deliverable_uq_id provided: {str(e)}",
                data=None
            )
        
        # Get reference deliverables information for all requested IDs
        ref_query = select(RefDeliverables).where(
            RefDeliverables.deliverable_uq_id.in_(deliverable_enums)
        ).order_by(RefDeliverables.display_order, RefDeliverables.name)
        ref_result = await db.execute(ref_query)
        ref_deliverables = {rd.deliverable_uq_id: rd for rd in ref_result.scalars().all()}
        
        # Check if all requested deliverable_uq_ids have reference data
        missing_refs = set(deliverable_enums) - set(ref_deliverables.keys())
        if missing_refs:
            await db.rollback()
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=f"Reference data not found for deliverable_uq_ids: {[d.value for d in missing_refs]}",
                data=None
            )
        
        # Get existing deliverables for this trial
        existing_query = select(MyTrialDeliverable).where(
            MyTrialDeliverable.trial_id == form.my_trials_id
        )
        existing_result = await db.execute(existing_query)
        existing_deliverables = {d.deliverable_uq_id: d for d in existing_result.scalars().all()}
        
        existing_uq_ids = set(existing_deliverables.keys())
        requested_uq_ids = set(deliverable_enums)
        
        # Determine what to add and what to remove
        to_add = requested_uq_ids - existing_uq_ids
        to_remove = existing_uq_ids - requested_uq_ids
        
        # Remove deliverables not in the list
        if to_remove:
            delete_stmt = delete(MyTrialDeliverable).where(
                MyTrialDeliverable.trial_id == form.my_trials_id,
                MyTrialDeliverable.deliverable_uq_id.in_(to_remove)
            )
            await db.execute(delete_stmt)
        
        # Add new deliverables
        # Get the max display_order from existing deliverables to append new ones at the end
        max_order = 0
        if existing_deliverables:
            max_order = max(
                (d.display_order for d in existing_deliverables.values() if d.display_order is not None), 
                default=0
            )
        
        # Start new deliverables after the highest existing order
        next_order = max_order + 1
        
        newly_added_deliverable_ids = []
        
        for deliverable_enum in to_add:
            ref_deliverable = ref_deliverables[deliverable_enum]
            
            new_deliverable = MyTrialDeliverable(
                trial_id=form.my_trials_id,
                org_id=form.org_id,
                deliverable_uq_id=deliverable_enum,
                workflow_definition_id=form.workflow_definition_id or 1,
                name=ref_deliverable.name,
                description=ref_deliverable.description,
                stage=ref_deliverable.stage,
                category=ref_deliverable.category,
                display_order=next_order,
                notes=ref_deliverable.notes,
                tags=ref_deliverable.tags or []
            )
            db.add(new_deliverable)
            await db.flush()  # Flush to get the deliverable ID
            newly_added_deliverable_ids.append(new_deliverable.id)
            
            # Initialize auto-initialize sections (virtual sections like knowledge_base, general_chat)
            try:
                auto_init_result = await initialize_auto_sections(db, new_deliverable.id, form.org_id)
                logger.info(
                    f"Auto-initialized {auto_init_result['sections_created']} sections "
                    f"for deliverable {new_deliverable.id} ({deliverable_enum.value})"
                )
            except Exception as e:
                logger.error(f"Error auto-initializing sections for deliverable {new_deliverable.id}: {str(e)}")
                # Continue - this is not critical for deliverable creation
            
            next_order += 1
        
        # Commit all changes
        await db.commit()
        
        # Get updated deliverables list
        updated_query = select(MyTrialDeliverable).where(
            MyTrialDeliverable.trial_id == form.my_trials_id
        ).order_by(MyTrialDeliverable.created_at)
        
        updated_result = await db.execute(updated_query)
        updated_deliverables = updated_result.scalars().all()
        
        deliverable_list = [
            {
                "id": d.id,
                "deliverable_uq_id": d.deliverable_uq_id.value,
                "name": d.name,
                "description": d.description,
                "stage": d.stage,
                "category": d.category,
                "notes": d.notes,
                "tags": d.tags or [],
                "created_at": d.created_at.isoformat(),
                "updated_at": d.updated_at.isoformat()
            }
            for d in updated_deliverables
        ]
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Deliverables updated successfully. Added: {len(to_add)}, Removed: {len(to_remove)}",
            data={
                "my_trials_id": form.my_trials_id,
                "deliverables": deliverable_list,
                "summary": {
                    "total": len(deliverable_list),
                    "added": len(to_add),
                    "removed": len(to_remove),
                    "unchanged": len(existing_uq_ids & requested_uq_ids)
                }
            }
        )
        
    except Exception as e:
        logger.error(f"Error updating deliverables: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating deliverables: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    # All possible deliverable types
    all_deliverable_types = [
        # Strategy & Planning
        "reg_strategy_memo",
        "tpp_profile",
        "label_gap_assess",
        
        # Protocol Documents
        "protocol_synopsis",
        "full_protocol",
        "elig_criteria_pkg",
        
        # Clinical Documents
        "investigator_brochure",
        "informed_consent_form",
        "stat_analysis_plan",
        
        # Meeting Materials
        "preind_slide_deck",
        "meeting_request_letter",
        "briefing_package",
        "minutes_recon",
        "eop_meeting_package",
        
        # Designations
        "odd_designation",
        "fasttrack_designation",
        "bt_rmat_prime_pkg",
        
        # Pediatric Plans
        "ipsp_plan",
        "pip_plan",
        
        # Submission Materials
        "ind_readiness_map",
        "cta_impd_package",
        "ind_amendments",
        "ind_annual_report",
        
        # Study Reports
        "clinical_study_report",
        
        # NDA/BLA Module 2
        "clinical_overview_25",
        "clinical_summaries_27",
        "nonclinical_overview_24",
        "nonclinical_summaries_26",
        
        # Quality & Labeling
        "quality_overall_summary",
        "labeling_pack",
        
        # Advisory
        "adcom_briefing_book"
    ]
    
    # Test with a subset of deliverables
    request = UpdateMyTrialsDeliverablesForm(
        user_id=1,
        org_id=1,
        my_trials_id=2,
        workflow_definition_id=1,
        deliverable_uq_ids=all_deliverable_types
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)
