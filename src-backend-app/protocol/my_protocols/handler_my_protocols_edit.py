import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import (
    MyProtocol, ProtocolTrialInfo, ProtocolStatus
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class EditProtocolForm(BaseModel):
    """Request model for editing an existing protocol"""

    org_id                  : Optional[int] = Field(None, description="Organization ID")
    protocol_id             : Optional[int] = Field(None, description="Protocol ID to edit")
    trial_id                : Optional[str] = Field(None, description="Trial ID associated with this protocol")
    protocol_version_name   : Optional[str] = Field(None, description="Version name for the protocol")
    status                  : Optional[str] = Field(None, description="Protocol status")
    tags                    : Optional[List[str]] = Field(None, description="Tags for categorization")
    notes                   : Optional[str] = Field(None, description="Additional notes")

    # Trial information
    trial_title             : Optional[str] = Field(None, description="Title of the trial")
    conditions              : Optional[List[str]] = Field(None, description="Medical conditions")
    background_scientific   : Optional[str] = Field(None, description="Scientific background")
    trial_rationale         : Optional[str] = Field(None, description="Rationale for the trial")
    trial_constraints       : Optional[str] = Field(None, description="Constraints for the trial")
    target_demographic      : Optional[Dict[str, Any]] = Field(None, description="Target demographic details")
    primary_indication      : Optional[str] = Field(None, description="Primary indication")
    study_phase             : Optional[str] = Field(None, description="Study phase (Phase I, II, III, IV)")
    study_type              : Optional[str] = Field(None, description="Study type (Interventional, Observational)")
    intervention_model      : Optional[str] = Field(None, description="Intervention model")
    primary_purpose         : Optional[str] = Field(None, description="Primary purpose of the study")
    study_design            : Optional[Dict[str, Any]] = Field(None, description="Study design (e.g., Randomized, Observational)")

    
    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 456,
                "protocol_id": 1,
                "trial_id": "NCT04567890",
                "protocol_version_name": "Version 2.0",
                "status": "in_progress",
                "trial_title": "A Phase III Study of Drug X in Patients with Condition Y",
                "conditions": ["Breast Cancer", "Metastatic Cancer"],
                "background_scientific": "Updated scientific background...",
                "trial_rationale": "Updated trial rationale...",
                "trial_constraints": "Updated constraints",
                "target_demographic": {
                    "min_age": 18,
                    "max_age": 75,
                    "gender": "all"
                },
                "primary_indication": "Advanced Breast Cancer",
                "study_phase": "Phase III",
                "study_type": "Interventional",
                "intervention_model": "Parallel Assignment",
                "primary_purpose": "Treatment",
                "study_design": {
                    "allocation": "Randomized",
                    "masking": "Double Blind",
                    "assignment": "Parallel",
                    "endpoint_classification": "Efficacy Study"
                },
                "tags": ["oncology", "breast-cancer", "phase-3", "updated"],
                "notes": "Updated protocol draft"
            }
        }
    }


class EditProtocolResponse(BaseModel):
    """Response model for protocol editing"""
    id                      : int
    protocol_uq_id          : str
    org_id                  : int
    trial_id                : str
    protocol_version_name   : str
    status                  : str
    updated_at              : str

    # Trial info
    trial_info              : Optional[Dict[str, Any]] = None


async def handler(form: EditProtocolForm, db: DBSession):
    try:
        
        # Find the existing protocol
        query = select(MyProtocol).where(
            MyProtocol.id == form.protocol_id,
            MyProtocol.org_id == form.org_id
        )
        
        result = await db.execute(query)
        protocol = result.scalar_one_or_none()
        
        if not protocol:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Protocol not found or access denied",
                data=None
            )
        
        # Update protocol fields if provided
        if form.trial_id is not None:
            protocol.trial_id = form.trial_id
        if form.protocol_version_name is not None:
            protocol.protocol_version_name = form.protocol_version_name
        if form.status is not None:
            protocol.status = form.status
        if form.tags is not None:
            # Convert tags to set to remove duplicates, then back to list
            protocol.tags = list(set(form.tags))
        if form.notes is not None:
            protocol.notes = form.notes
        
        # Check if we need to create or update trial info
        has_trial_data = any([
            form.trial_title, form.conditions, form.background_scientific,
            form.trial_rationale, form.trial_constraints, form.target_demographic,
            form.primary_indication, form.study_phase, form.study_type,
            form.intervention_model, form.primary_purpose, form.study_design
        ])
        
        if has_trial_data:
            # Check if trial info already exists
            trial_query = select(ProtocolTrialInfo).where(
                ProtocolTrialInfo.protocol_id == protocol.id
            )
            trial_result = await db.execute(trial_query)
            trial_info = trial_result.scalar_one_or_none()
            
            if not trial_info:
                # Create new trial info
                trial_info = ProtocolTrialInfo(
                    protocol_id=protocol.id
                )
                db.add(trial_info)
            
            # Update trial info fields if provided
            if form.trial_title is not None:
                trial_info.trial_title = form.trial_title
            if form.conditions is not None:
                # Convert conditions to set to remove duplicates, then back to list
                trial_info.conditions = list(set(form.conditions))
            if form.background_scientific is not None:
                trial_info.background_scientific = form.background_scientific
            if form.trial_rationale is not None:
                trial_info.trial_rationale = form.trial_rationale
            if form.trial_constraints is not None:
                trial_info.trial_constraints = form.trial_constraints
            if form.target_demographic is not None:
                trial_info.target_demographic = form.target_demographic
            if form.primary_indication is not None:
                trial_info.primary_indication = form.primary_indication
            if form.study_phase is not None:
                trial_info.study_phase = form.study_phase
            if form.study_type is not None:
                trial_info.study_type = form.study_type
            if form.intervention_model is not None:
                trial_info.intervention_model = form.intervention_model
            if form.primary_purpose is not None:
                trial_info.primary_purpose = form.primary_purpose
            if form.study_design is not None:
                trial_info.study_design = form.study_design
        
        # Commit all changes
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Protocol updated successfully",
            data=None
        )
        
    except Exception as e:
        logger.error(f"Error updating protocol: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating protocol: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    request = EditProtocolForm(
        org_id=1,
        protocol_id=3,
        trial_id="NCT04567890",
        protocol_version_name="Version 2.0",
        status="in_progress",
        background_scientific="Updated background scientific statement.",
        trial_rationale="Updated trial rationale.",
        trial_constraints="Updated trial constraints.",
        trial_title="Updated Phase III Study of Drug X",
        conditions=["Breast Cancer", "Updated"],
        study_phase="Phase III",
        study_type="Interventional",
        study_design={
            "allocation": "Randomized",
            "masking": "Double Blind"
        },
        tags=["oncology", "phase-3", "updated"]
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)
