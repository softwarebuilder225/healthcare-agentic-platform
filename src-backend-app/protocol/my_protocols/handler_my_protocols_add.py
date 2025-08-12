import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from datetime import datetime, timezone
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import (
    MyProtocol, ProtocolTrialInfo, ProtocolStatus
)
from common.sqlalchemy_models.protocol.approval import WorkflowDefinition
from common.sqlalchemy_models.protocol.enum import WorkflowType

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class CreateProtocolForm(BaseModel):
    """Request model for creating a new protocol"""

    org_id                  : int = Field(..., description="Organization ID")
    trial_id                : str = Field(..., description="Trial ID associated with this protocol")
    protocol_version_name   : str = Field(..., description="Version name for the protocol")
    role                    : str = Field(default="owner", description="Role of the user creating the protocol")

    tags                    : Optional[List[str]] = Field(None, description="Tags for categorization")
    notes                   : Optional[str] = Field(None, description="Additional notes")

    # Workflow definition
    workflow_definition_name : Optional[str] = Field(None, description="Name of the workflow definition to use")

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
                "trial_id": "NCT04567890",
                "protocol_version_name": "Version 1.0",
                "workflow_definition_name": "Standard Section Approval",
                "trial_title": "A Phase III Study of Drug X in Patients with Condition Y",
                "conditions": ["Breast Cancer", "Metastatic Cancer"],
                "background_scientific": "Previous studies have shown...",
                "trial_rationale": "This trial aims to evaluate...",
                "trial_constraints": "No prior treatments allowed",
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
                "tags": ["oncology", "breast-cancer", "phase-3"],
                "notes": "Initial protocol draft"
            }
        }
    }


class ProtocolResponse(BaseModel):
    """Response model for a protocol"""
    id                      : int
    protocol_uq_id          : str
    org_id                  : int
    trial_id                : str
    protocol_version_name   : str
    status                  : str
    created_at              : str
    workflow_definition_id  : Optional[int] = None
    workflow_definition_name: Optional[str] = None
    
    # Optional trial info
    trial_info              : Optional[Dict[str, Any]] = None


async def get_workflow_definition_by_name(db_session: DBSession, workflow_name: str) -> Optional[WorkflowDefinition]:
    """Get workflow definition by name (case insensitive) and workflow_type = section_approval"""
    stmt = select(WorkflowDefinition).where(
        WorkflowDefinition.name.ilike(f"%{workflow_name}%"),
        WorkflowDefinition.workflow_type == WorkflowType.SECTION_APPROVAL,
        WorkflowDefinition.is_active == True
    )
    result = await db_session.execute(stmt)
    return result.scalar_one_or_none()


async def get_first_section_approval_workflow(db_session: DBSession) -> Optional[WorkflowDefinition]:
    """Get the first workflow definition with workflow_type = section_approval"""
    stmt = select(WorkflowDefinition).where(
        WorkflowDefinition.workflow_type == WorkflowType.SECTION_APPROVAL,
        WorkflowDefinition.is_active == True
    ).order_by(WorkflowDefinition.id)
    result = await db_session.execute(stmt)
    return result.scalar_one_or_none()


async def handler(form: CreateProtocolForm, db: DBSession):
    try:
        # Generate unique protocol ID
        protocol_uq_id = MyProtocol.generate_protocol_id()
        
        # Convert lists to sets to remove duplicates, then back to lists
        unique_tags = list(set(form.tags)) if form.tags else []
        
        # Determine workflow definition
        workflow_definition = None
        workflow_definition_id = None
        
        if form.workflow_definition_name:
            # Search for workflow definition by name (case insensitive)
            workflow_definition = await get_workflow_definition_by_name(db, form.workflow_definition_name)
            if not workflow_definition:
                logger.warning(f"Workflow definition with name '{form.workflow_definition_name}' not found, falling back to first available")
                # Fall back to first available if named one not found
                workflow_definition = await get_first_section_approval_workflow(db)
        else:
            # Get first workflow definition with section_approval type
            workflow_definition = await get_first_section_approval_workflow(db)
        
        if workflow_definition:
            workflow_definition_id = workflow_definition.id
            logger.info(f"Using workflow definition: {workflow_definition.name} (ID: {workflow_definition_id})")
        else:
            logger.warning("No workflow definition found for section_approval type")
        
        # Create the protocol
        new_protocol = MyProtocol(
            protocol_uq_id          =   protocol_uq_id,
            org_id                  =   form.org_id,
            trial_id                =   form.trial_id,
            protocol_version_name   =   form.protocol_version_name,
            status                  =   ProtocolStatus.DRAFT.value,
            workflow_definition_id  =   workflow_definition_id,
            tags                    =   unique_tags,
            notes                   =   form.notes,
        )
        
        db.add(new_protocol)
        await db.flush()  # Flush to get the ID
        
        # Create trial info if provided
        trial_info_dict = None
        if any([form.trial_title, form.conditions, form.background_scientific]):
            # Convert conditions list to set to remove duplicates, then back to list
            unique_conditions = list(set(form.conditions)) if form.conditions else []
            
            trial_info = ProtocolTrialInfo(
                protocol_id             = new_protocol.id,
                trial_title             = form.trial_title,
                conditions              = unique_conditions,
                background_scientific   = form.background_scientific,
                trial_rationale         = form.trial_rationale,
                trial_constraints       = form.trial_constraints,
                target_demographic      = form.target_demographic,
                primary_indication      = form.primary_indication,
                study_phase             = form.study_phase,
                study_type              = form.study_type,
                intervention_model      = form.intervention_model,
                primary_purpose         = form.primary_purpose,
                study_design            = form.study_design,
            )
            
            db.add(trial_info)
            
            # Build trial info dict for response
            trial_info_dict = {
                "trial_title": trial_info.trial_title,
                "conditions": trial_info.conditions,
                "background_scientific": trial_info.background_scientific,
                "trial_rationale": trial_info.trial_rationale,
                "trial_constraints": trial_info.trial_constraints,
                "target_demographic": trial_info.target_demographic,
                "primary_indication": trial_info.primary_indication,
                "study_phase": trial_info.study_phase,
                "study_type": trial_info.study_type,
                "intervention_model": trial_info.intervention_model,
                "primary_purpose": trial_info.primary_purpose,
                "study_design": trial_info.study_design,
            }
        
        # Commit all changes
        await db.commit()
        
        # Prepare response
        response = ProtocolResponse(
            id=new_protocol.id,
            protocol_uq_id=new_protocol.protocol_uq_id,
            org_id=new_protocol.org_id,
            trial_id=new_protocol.trial_id,
            protocol_version_name=new_protocol.protocol_version_name,
            status=new_protocol.status,
            created_at=new_protocol.created_at.isoformat(),
            workflow_definition_id=workflow_definition_id,
            workflow_definition_name=workflow_definition.name if workflow_definition else None,
            trial_info=trial_info_dict
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Protocol created successfully",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error creating protocol: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error creating protocol: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    request = CreateProtocolForm(
        org_id=1,
        trial_id="NCT04567890",
        protocol_version_name="Version 1.0",
        workflow_definition_name="basic_workflow_v1",  # Optional: specific workflow name
        background_scientific="This is a background scientific statement.",
        trial_rationale="This is a trial rationale.",
        trial_constraints="These are trial constraints.",
        trial_title="A Phase III Study of Drug X",
        conditions=["Breast Cancer"],
        study_phase="Phase III",
        study_type="Interventional",
        study_design={
            "allocation": "Randomized",
            "masking": "Double Blind"
        },
        tags=["oncology", "phase-3"]
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)