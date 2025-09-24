import logging
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus

from common.sqlalchemy_models.site_finder.my_site_finder import MySiteFinder, SiteFinderTrialInfo, MySiteFinderSites
from common.sqlalchemy_models.site_finder.enum import SiteFinderStatus, SiteStatus


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class SiteFinderDetailForm(BaseModel):
    """Request model for retrieving site finder details"""
    user_id: int = Field(..., description="ID of the user requesting the details")
    org_id: int = Field(..., description="Organization ID")
    site_finder_id: int = Field(..., description="Site Finder ID to retrieve")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "site_finder_id": 1
            }
        }
    }


class SiteFinderDetailResponse(BaseModel):
    """Response model for site finder details"""
    id: int
    site_finder_uq_id: str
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


async def handler(form: SiteFinderDetailForm, db: DBSession):
    try:
        # Single query with LEFT JOIN to get site finder and trial info
        query = select(MySiteFinder, SiteFinderTrialInfo).outerjoin(
            SiteFinderTrialInfo, MySiteFinder.id == SiteFinderTrialInfo.site_finder_id
        ).where(
            MySiteFinder.id == form.site_finder_id,
            MySiteFinder.org_id == form.org_id
        )
        
        result = await db.execute(query)
        row = result.first()
        
        if not row:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site finder not found or access denied",
                data=None
            )
        
        site_finder, trial_info = row
        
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
        response = SiteFinderDetailResponse(
            id=site_finder.id,
            site_finder_uq_id=site_finder.site_finder_uq_id,
            org_id=site_finder.org_id,
            trial_id=site_finder.trial_id,
            version_name=site_finder.version_name,
            status=site_finder.status.value,
            tags=site_finder.tags or [],
            notes=site_finder.notes,
            created_at=site_finder.created_at.isoformat(),
            updated_at=site_finder.updated_at.isoformat(),
            **trial_fields
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Site finder details retrieved successfully",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error retrieving site finder details: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving site finder details: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    request = SiteFinderDetailForm(
        user_id=1,
        org_id=1,
        site_finder_id=2
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)