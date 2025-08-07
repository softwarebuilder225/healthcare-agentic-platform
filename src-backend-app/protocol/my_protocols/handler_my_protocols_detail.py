import logging
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol, ProtocolTrialInfo

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class ProtocolDetailForm(BaseModel):
    """Request model for retrieving protocol details"""
    user_id: int = Field(..., description="ID of the user requesting the details")
    org_id: int = Field(..., description="Organization ID")
    protocol_uq_id: str = Field(..., description="Unique protocol ID to retrieve")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "protocol_uq_id": "KP-A1B2C3D4"
            }
        }
    }


class ProtocolDetailResponse(BaseModel):
    """Response model for protocol details"""
    id: int
    protocol_uq_id: str
    org_id: int
    trial_id: str
    protocol_version_name: str
    status: str
    tags: list[str]
    notes: Optional[str] = None
    created_at: str
    updated_at: str
    
    # Trial information (flattened)
    trial_title: Optional[str] = None
    conditions: Optional[list[str]] = None
    background_scientific: Optional[str] = None
    trial_rationale: Optional[str] = None
    trial_constraints: Optional[str] = None
    target_demographic: Optional[Dict[str, Any]] = None
    primary_indication: Optional[str] = None
    study_phase: Optional[str] = None
    study_type: Optional[str] = None
    intervention_model: Optional[str] = None
    primary_purpose: Optional[str] = None
    study_design: Optional[Dict[str, Any]] = None


async def handler(form: ProtocolDetailForm, db: DBSession):
    try:
        # Single query with LEFT JOIN to get protocol and trial info
        query = select(MyProtocol, ProtocolTrialInfo).outerjoin(
            ProtocolTrialInfo, MyProtocol.id == ProtocolTrialInfo.protocol_id
        ).where(
            MyProtocol.protocol_uq_id == form.protocol_uq_id,
            MyProtocol.org_id == form.org_id
        )
        
        result = await db.execute(query)
        row = result.first()
        
        if not row:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Protocol not found or access denied",
                data=None
            )
        
        protocol, trial_info = row
        
        # Get trial info fields if they exist
        trial_fields = {}
        if trial_info:
            trial_fields = {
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
                "study_design": trial_info.study_design
            }
        
        # Prepare response
        response = ProtocolDetailResponse(
            id=protocol.id,
            protocol_uq_id=protocol.protocol_uq_id,
            org_id=protocol.org_id,
            trial_id=protocol.trial_id,
            protocol_version_name=protocol.protocol_version_name,
            status=protocol.status.value,
            tags=protocol.tags or [],
            notes=protocol.notes,
            created_at=protocol.created_at.isoformat(),
            updated_at=protocol.updated_at.isoformat(),
            **trial_fields
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Protocol details retrieved successfully",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error retrieving protocol details: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving protocol details: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    request = ProtocolDetailForm(
        user_id=1,
        org_id=1,
        protocol_uq_id="KP-9738142D"
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)
