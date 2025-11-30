import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import (
    MyTrials as MyProtocol, MyTrialsInfo as ProtocolTrialInfo
)
from common.sqlalchemy_models.my_trials._general.enum import MyTrialsStatus as ProtocolStatus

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
    trial_info              : Optional[str] = Field(None, description="Trial Information")
    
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
                "trial_info": "Updated scientific background...",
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
            form.trial_title, form.conditions, form.trial_info,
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
            if form.trial_info is not None:
                trial_info.trial_info = form.trial_info
        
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
    os.environ['TYPE'] = 'website'
    from common.utils.utils_test import test_handler
    
    request = EditProtocolForm(
        org_id=1,
        protocol_id=1,
        trial_id="NCT04567890",
        protocol_version_name="Version 2.0",
        status="in_progress",
        trial_info="Updated trial information.",
        tags=["oncology", "phase-3", "updated"]
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)
