import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from datetime import datetime, timezone
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials.protocol.my_protocol import (
    MyProtocol, ProtocolTrialInfo, ProtocolStatus
)
from common.sqlalchemy_models.my_trials.protocol.approval import WorkflowDefinition
from common.sqlalchemy_models.my_trials.protocol.enum import WorkflowType

from my_trials.protocol.sections.initialize.handler_sections_initialiaze import initialize_auto_sections

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class CreateProtocolForm(BaseModel):
    """Request model for creating a new protocol"""

    org_id                  : int = Field(..., description="Organization ID")
    trial_id                : str = Field(..., description="Trial ID associated with this protocol")
    protocol_version_name   : str = Field(..., description="Version name for the protocol")
    workflow_definition_id  : int = Field(..., description="ID of the workflow definition to use")

    tags                    : Optional[List[str]] = Field(None, description="Tags for categorization")
    notes                   : Optional[str] = Field(None, description="Additional notes")

    # Trial information
    trial_title             : Optional[str] = Field(None, description="Title of the trial")
    conditions              : Optional[List[str]] = Field(None, description="Medical conditions")
    trial_info              : Optional[str] = Field(None, description="Trial Information")    
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 456,
                "trial_id": "NCT04567890",
                "protocol_version_name": "Version 1.0",
                "workflow_definition_id": 1,
                "trial_title": "A Phase III Study of Drug X in Patients with Condition Y",
                "conditions": ["Breast Cancer", "Metastatic Cancer"],
                "trial_info": "Previous studies have shown...",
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
    workflow_definition_id  : int

    # Optional trial info
    trial_info              : Optional[Dict[str, Any]] = None


async def handler(form: CreateProtocolForm, db: DBSession):
    try:
        # Generate unique protocol ID
        protocol_uq_id = MyProtocol.generate_protocol_id()
        
        # Convert lists to sets to remove duplicates, then back to lists
        unique_tags = list(set(form.tags)) if form.tags else []
        
        # Create the protocol
        new_protocol = MyProtocol(
            protocol_uq_id          =   protocol_uq_id,
            org_id                  =   form.org_id,
            trial_id                =   form.trial_id,
            protocol_version_name   =   form.protocol_version_name,
            status                  =   ProtocolStatus.DRAFT,
            workflow_definition_id  =   form.workflow_definition_id,
            tags                    =   unique_tags,
            notes                   =   form.notes,
        )
        
        db.add(new_protocol)
        await db.flush()  # Flush to get the ID
        
        # Initialize auto-initialize sections (virtual sections like knowledge_base, general_chat)
        try:
            auto_init_result = await initialize_auto_sections(db, new_protocol.id, form.org_id)
            logger.info(
                f"Auto-initialized {auto_init_result['sections_created']} sections "
                f"for protocol {new_protocol.id}"
            )
        except Exception as e:
            logger.error(f"Error auto-initializing sections: {str(e)}")
            # Continue - this is not critical for protocol creation
        
        # Create trial info if provided
        trial_info_dict = None
        if any([form.trial_title, form.conditions, form.trial_info]):
            # Convert conditions list to set to remove duplicates, then back to list
            unique_conditions = list(set(form.conditions)) if form.conditions else []
            
            trial_info = ProtocolTrialInfo(
                protocol_id             = new_protocol.id,
                trial_title             = form.trial_title,
                conditions              = unique_conditions,
                trial_info              = form.trial_info,
            )
            
            db.add(trial_info)
            
            # Build trial info dict for response
            trial_info_dict = {
                "trial_title": trial_info.trial_title,
                "conditions": trial_info.conditions,
                "trial_info": trial_info.trial_info,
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
            workflow_definition_id=new_protocol.workflow_definition_id,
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
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    request = CreateProtocolForm(
        org_id=1,
        trial_id="KIT001",
        protocol_version_name="Version 1.0",
        workflow_definition_id=1,
        trial_info="This study will look at the effects of CagriSema in people with both type 2 diabetes and painful diabetic peripheral neuropathy, compared to placebo. Participants will either get an active medicine or a 'dummy' medicine (placebo). Which treatment participants get is decided by chance. In this study the active, investigational medicine is called CagriSema. Doctors cannot yet prescribe CagriSema. For each participant, the study will last for about 10 months.",
        tags=["phase-2", "diabetes"],
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)