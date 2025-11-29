import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import (
    MyTrials, MyTrialsInfo, MyTrialsStatus
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class CreateMyTrialsForm(BaseModel):
    """Request model for creating a trial"""

    org_id                  : int = Field(..., description="Organization ID")
    trial_id                : str = Field(..., description="Trial ID associated with this trial")
    my_trials_version_name  : str = Field(..., description="Version name for the trial")

    tags                    : Optional[List[str]] = Field(None, description="Tags for categorization")
    notes                   : Optional[str] = Field(None, description="Additional notes")

    # Trial information (only fields that exist in MyTrialsInfo model)
    trial_title             : Optional[str] = Field(None, description="Title of the trial")
    conditions              : Optional[List[str]] = Field(None, description="Medical conditions")
    trial_info              : Optional[str] = Field(None, description="Trial information")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 456,
                "trial_id": "NCT04567890",
                "my_trials_version_name": "Version 1.0",
                "trial_title": "A Phase III Study of Drug X in Patients with Condition Y",
                "conditions": ["Breast Cancer", "Metastatic Cancer"],
                "trial_info": "This trial aims to evaluate the safety and efficacy of Drug X...",
                "tags": ["oncology", "breast-cancer", "phase-3"],
                "notes": "Initial trial draft"
            }
        }
    }


class MyTrialsResponse(BaseModel):
    """Response model for a trial"""
    id                      : int
    my_trials_uq_id         : str
    org_id                  : int
    trial_id                : str
    my_trials_version_name  : str
    status                  : str
    created_at              : str

    # Optional trial info
    trial_info              : Optional[Dict[str, Any]] = None


async def handler(form: CreateMyTrialsForm, db: DBSession):
    try:
        # Generate unique trial ID
        my_trials_uq_id = MyTrials.generate_my_trials_id()
        
        # Convert lists to sets to remove duplicates, then back to lists
        unique_tags = list(set(form.tags)) if form.tags else []
        
        # Create the trial
        new_trial = MyTrials(
            my_trials_uq_id         =   my_trials_uq_id,
            org_id                  =   form.org_id,
            trial_id                =   form.trial_id,
            my_trials_version_name  =   form.my_trials_version_name,
            status                  =   MyTrialsStatus.DRAFT,
            tags                    =   unique_tags,
            notes                   =   form.notes,
        )
        
        db.add(new_trial)
        await db.flush()  # Flush to get the ID
        
        # Create trial info if provided
        trial_info_dict = None
        if any([form.trial_title, form.conditions, form.trial_info]):
            # Convert conditions list to set to remove duplicates, then back to list
            unique_conditions = list(set(form.conditions)) if form.conditions else []
            
            trial_info = MyTrialsInfo(
                my_trials_id            = new_trial.id,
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
        response = MyTrialsResponse(
            id=new_trial.id,
            my_trials_uq_id=new_trial.my_trials_uq_id,
            org_id=new_trial.org_id,
            trial_id=new_trial.trial_id,
            my_trials_version_name=new_trial.my_trials_version_name,
            status=new_trial.status.value,
            created_at=new_trial.created_at.isoformat(),
            trial_info=trial_info_dict
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Trial created successfully",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error creating trial: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error creating trial: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = CreateMyTrialsForm(
        org_id=1,
        trial_id="NCT04567890",
        my_trials_version_name="Version 1.0",
        trial_info="This study will evaluate the safety and efficacy of Drug X in patients with Condition Y.",
        trial_title="A Phase III Study of Drug X in Patients with Condition Y",
        conditions=["Breast Cancer", "Metastatic Cancer"],
        tags=["oncology", "phase-3"]
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)
