import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus

from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import MySiteSelection, SiteSelectionTrialInfo, MySiteSelectionSites
from common.sqlalchemy_models.my_trials.site_selection.enum import SiteSelectionStatus, SiteStatus


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class EditSiteSelectionForm(BaseModel):
    """Request model for editing an existing site selection"""

    org_id                  : Optional[int] = Field(None, description="Organization ID")
    site_selection_id       : Optional[int] = Field(None, description="Site Selection ID to edit")
    trial_id                : Optional[str] = Field(None, description="Trial ID associated with this site selection")
    version_name            : Optional[str] = Field(None, description="Version name for the site selection")
    status                  : Optional[str] = Field(None, description="Site Selection status")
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
                "site_selection_id": 1,
                "trial_id": "NCT04567890",
                "version_name": "Version 2.0",
                "status": "in_progress",
                "trial_title": "A Phase III Study of Drug X in Patients with Condition Y",
                "conditions": ["Breast Cancer", "Metastatic Cancer"],
                "trial_info": "Updated Trial Info background...",
                "tags": ["oncology", "breast-cancer", "phase-3", "updated"],
                "notes": "Updated site selection draft"
            }
        }
    }


class EditSiteSelectionResponse(BaseModel):
    """Response model for site selection editing"""
    id                      : int
    site_selection_uq_id    : str
    org_id                  : int
    trial_id                : str
    version_name            : str
    status                  : str
    updated_at              : str

    # Trial info
    trial_info              : Optional[Dict[str, Any]] = None


async def handler(form: EditSiteSelectionForm, db: DBSession):
    try:

        # Find the existing site selection
        query = select(MySiteSelection).where(
            MySiteSelection.id == form.site_selection_id,
            MySiteSelection.org_id == form.org_id
        )
        
        result = await db.execute(query)
        site_selection = result.scalar_one_or_none()

        if not site_selection:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Site selection not found or access denied",
                data=None
            )

        # Update site selection fields if provided
        if form.trial_id is not None:
            site_selection.trial_id = form.trial_id
        if form.version_name is not None:
            site_selection.version_name = form.version_name
        if form.status is not None:
            site_selection.status = form.status
        if form.tags is not None:
            # Convert tags to set to remove duplicates, then back to list
            site_selection.tags = list(set(form.tags))
        if form.notes is not None:
            site_selection.notes = form.notes
        
        # Check if we need to create or update trial info
        has_trial_data = any([
            form.trial_title, form.conditions, form.trial_info
        ])
        
        if has_trial_data:
            # Check if trial info already exists
            trial_query = select(SiteSelectionTrialInfo).where(
                SiteSelectionTrialInfo.site_selection_id == site_selection.id
            )
            trial_result = await db.execute(trial_query)
            trial_info = trial_result.scalar_one_or_none()
            
            if not trial_info:
                # Create new trial info
                trial_info = SiteSelectionTrialInfo(
                    site_selection_id=site_selection.id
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
            message="Site selection updated successfully",
            data=None
        )
        
    except Exception as e:
        logger.error(f"Error updating site selection: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating site selection: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler

    request = EditSiteSelectionForm(
        org_id=1,
        site_selection_id=1,
        # trial_id="NCT04567890",
        version_name="Version 2.0",
        status="in_progress",
        # trial_info="Updated background scientific statement.",
        tags=["oncology", "phase-3", "updated"]
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)