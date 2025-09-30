import logging
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus

from common.sqlalchemy_models.site_selection.my_site_selection import MySiteSelection, SiteSelectionTrialInfo, MySiteSelectionSites
from common.sqlalchemy_models.site_selection.enum import SiteSelectionStatus, SiteStatus


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

class SiteSelectionDetailForm(BaseModel):
    """Request model for retrieving site selection details"""
    user_id: int = Field(..., description="ID of the user requesting the details")
    org_id: int = Field(..., description="Organization ID")
    site_selection_id: int = Field(..., description="Site Selection ID to retrieve")

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "site_selection_id": 1
            }
        }
    }


class SiteSelectionDetailResponse(BaseModel):
    """Response model for site selection details"""
    id: int
    site_selection_uq_id: str
    org_id: int
    trial_id: str
    version_name: str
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


async def handler(form: SiteSelectionDetailForm, db: DBSession):
    try:
        # Single query with LEFT JOIN to get site selection and trial info
        query = select(MySiteSelection, SiteSelectionTrialInfo).outerjoin(
            SiteSelectionTrialInfo, MySiteSelection.id == SiteSelectionTrialInfo.site_selection_id
        ).where(
            MySiteSelection.id == form.site_selection_id,
            MySiteSelection.org_id == form.org_id
        )
        
        result = await db.execute(query)
        row = result.first()
        
        if not row:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site selection not found or access denied",
                data=None
            )
        
        site_selection, trial_info = row
        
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
        response = SiteSelectionDetailResponse(
            id=site_selection.id,
            site_selection_uq_id=site_selection.site_selection_uq_id,
            org_id=site_selection.org_id,
            trial_id=site_selection.trial_id,
            version_name=site_selection.version_name,
            status=site_selection.status.value,
            tags=site_selection.tags or [],
            notes=site_selection.notes,
            created_at=site_selection.created_at.isoformat(),
            updated_at=site_selection.updated_at.isoformat(),
            **trial_fields
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Site selection details retrieved successfully",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error retrieving site selection details: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving site selection details: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler

    request = SiteSelectionDetailForm(
        user_id=1,
        org_id=1,
        site_selection_id=1
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)