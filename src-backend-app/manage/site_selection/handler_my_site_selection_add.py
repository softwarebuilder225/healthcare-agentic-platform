import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from fastapi import HTTPException, status

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials.site_selection.my_site_selection import MySiteSelection, SiteSelectionTrialInfo, MySiteSelectionSites
from common.sqlalchemy_models.my_trials.site_selection.enum import SiteSelectionStatus
from common.utils.util_user_permissions import check_kitsa_admin_superadmin


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class CreateSiteSelectionForm(BaseModel):
    """Request model for creating a new site selection"""

    user_id                 : int = Field(..., description="User ID of the creator - Added by system, not from request")
    org_id                  : int = Field(..., description="Organization ID")
    trial_id                : str = Field(..., description="Trial ID associated with this site selection")
    version_name            : str = Field(..., description="Version name for the site selection")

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
                "version_name": "Version 1.0",
                "trial_title": "A Phase III Study of Drug X in Patients with Condition Y",
                "conditions": ["Breast Cancer", "Metastatic Cancer"],
                "trial_info": "Previous studies have shown...",
                "tags": ["oncology", "breast-cancer", "phase-3"],
                "notes": "Initial site selection draft"
            }
        }
    }


class SiteSelectionResponse(BaseModel):
    """Response model for a site selection"""
    id                      : int
    site_selection_uq_id    : str
    org_id                  : int
    trial_id                : str
    version_name            : str
    status                  : str
    created_at              : str

    # Optional trial info
    trial_info              : Optional[Dict[str, Any]] = None


async def handler(form: CreateSiteSelectionForm, db: DBSession):
    try:
        user_id = form.user_id
        
        # First, check if user is a Kitsa admin or superadmin
        is_kitsa_admin_superadmin = await check_kitsa_admin_superadmin(user_id, db)
        
        if not is_kitsa_admin_superadmin:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You don't have permission to create site selection. Kitsa admin or higher role required."
            )

        # Generate unique site selection ID
        site_selection_uq_id = MySiteSelection.generate_site_selection_id()

        # Convert lists to sets to remove duplicates, then back to lists
        unique_tags = list(set(form.tags)) if form.tags else []
        
        # Create the site selection
        new_site_selection = MySiteSelection(
            site_selection_uq_id        =   site_selection_uq_id,
            org_id                      =   form.org_id,
            trial_id                    =   form.trial_id,
            version_name                =   form.version_name,
            status                      =   SiteSelectionStatus.IN_PROGRESS,
            tags                        =   unique_tags,
            notes                       =   form.notes,
        )

        db.add(new_site_selection)
        await db.flush()  # Flush to get the ID
        
        # Create trial info if provided
        trial_info_dict = None
        if any([form.trial_title, form.conditions, form.trial_info]):
            # Convert conditions list to set to remove duplicates, then back to list
            unique_conditions = list(set(form.conditions)) if form.conditions else []
            
            trial_info = SiteSelectionTrialInfo(
                site_selection_id       = new_site_selection.id,
                trial_title             = form.trial_title,
                conditions              = unique_conditions,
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
        response = SiteSelectionResponse(
            id=new_site_selection.id,
            site_selection_uq_id=new_site_selection.site_selection_uq_id,
            org_id=new_site_selection.org_id,
            trial_id=new_site_selection.trial_id,
            version_name=new_site_selection.version_name,
            status=new_site_selection.status,
            created_at=new_site_selection.created_at.isoformat(),
            trial_info=trial_info_dict
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Site Selection created successfully",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error creating site selection: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error creating site selection: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler

    request = CreateSiteSelectionForm(
        org_id=1,
        trial_id="NCT06797869",
        version_name="Version 1.0",
        trial_title="A Study to Evaluate the Efficacy and Safety of CagriSema",
        conditions=["Type 2 Diabetes", "Diabetic Peripheral Neuropathy"],
        trial_info="This study will look at the effects of CagriSema in people with both type 2 diabetes and painful diabetic peripheral neuropathy, compared to placebo. Participants will either get an active medicine or a dummy medicine (placebo). Which treatment participants get is decided by chance. In this study the active, investigational medicine is called CagriSema. Doctors cannot yet prescribe CagriSema. For each participant, the study will last for about 10 months.",
        tags=["oncology", "phase-3"]
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)