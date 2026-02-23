import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrial

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class CreateMyTrialsForm(BaseModel):
    """Request model for creating a trial"""

    # Trial identifiers
    trial_display_id        : str = Field(..., description="Display ID for the trial")
    trial_version           : str = Field(..., description="Version of the trial")
    trial_identifiers       : Optional[List[str]] = Field(None, description="List of trial identifiers (e.g., NCT numbers)")
    trial_title             : Optional[str] = Field(None, description="Title of the trial")
    official_title          : Optional[str] = Field(None, description="Official title of the trial")

    # Trial info
    conditions              : Optional[List[str]] = Field(None, description="Medical conditions")
    interventions           : Optional[List[str]] = Field(None, description="Interventions/treatments")
    phase                   : Optional[str] = Field(None, description="Phase of the trial")
    study_type              : Optional[str] = Field(None, description="Type of study")
    primary_sponsors        : Optional[List[str]] = Field(None, description="Primary sponsors")
    all_sponsors            : Optional[List[str]] = Field(None, description="All sponsors")
    study_duration          : Optional[str] = Field(None, description="Duration of the study")
    target_enrollment       : Optional[int] = Field(None, description="Target enrollment number")
    
    brief_summary           : Optional[str] = Field(None, description="Brief summary of the trial")
    detailed_description    : Optional[str] = Field(None, description="Detailed description of the trial")

    # Metadata
    tags                    : Optional[List[str]] = Field(None, description="Tags for categorization")
    notes                   : Optional[str] = Field(None, description="Additional notes")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "trial_display_id": "NCT04567890",
                "trial_version": "Version 1.0",
                "trial_identifiers": ["NCT04567890", "EudraCT-2024-001234"],
                "trial_title": "A Phase III Study of Drug X in Patients with Condition Y",
                "official_title": "A Randomized, Double-Blind, Placebo-Controlled Phase III Study of Drug X",
                "conditions": ["Breast Cancer", "Metastatic Cancer"],
                "interventions": ["Drug X", "Placebo"],
                "phase": "Phase 3",
                "study_type": "Interventional",
                "primary_sponsors": ["Pharmaceutical Company A"],
                "all_sponsors": ["Pharmaceutical Company A", "Research Institute B"],
                "study_duration": "24 months",
                "target_enrollment": 500,
                "brief_summary": "This study evaluates the efficacy of Drug X in treating condition Y.",
                "detailed_description": "Detailed description of the study objectives, methodology, and endpoints.",
                "tags": ["oncology", "breast-cancer", "phase-3"],
                "notes": "Initial trial draft"
            }
        }
    }


class MyTrialsResponse(BaseModel):
    """Response model for a trial"""
    id                      : int
    trial_uq_id             : str
    trial_display_id        : str
    trial_version           : str
    status                  : str
    created_at              : str

    # Optional trial info
    trial_identifiers       : Optional[List[str]] = None
    trial_title             : Optional[str] = None
    official_title          : Optional[str] = None
    conditions              : Optional[List[str]] = None
    interventions           : Optional[List[str]] = None
    phase                   : Optional[str] = None
    study_type              : Optional[str] = None
    primary_sponsors        : Optional[List[str]] = None
    all_sponsors            : Optional[List[str]] = None
    study_duration          : Optional[str] = None
    target_enrollment       : Optional[int] = None
    brief_summary           : Optional[str] = None
    detailed_description    : Optional[str] = None
    tags                    : Optional[List[str]] = None
    notes                   : Optional[str] = None


async def handler(form: CreateMyTrialsForm, db: DBSession):
    try:
        # Generate unique trial ID
        trial_uq_id = MyTrial.generate_trial_id()
        
        # Convert lists to sets to remove duplicates for array fields
        unique_tags = list(set(form.tags)) if form.tags else []
        unique_conditions = list(set(form.conditions)) if form.conditions else []
        unique_interventions = list(set(form.interventions)) if form.interventions else []
        unique_trial_identifiers = list(set(form.trial_identifiers)) if form.trial_identifiers else []
        unique_primary_sponsors = list(set(form.primary_sponsors)) if form.primary_sponsors else []
        unique_all_sponsors = list(set(form.all_sponsors)) if form.all_sponsors else []
        
        # Create the trial with all fields
        new_trial = MyTrial(
            trial_uq_id=trial_uq_id,
            trial_display_id=form.trial_display_id,
            trial_version=form.trial_version,
            trial_identifiers=unique_trial_identifiers,
            trial_title=form.trial_title,
            official_title=form.official_title,
            conditions=unique_conditions,
            interventions=unique_interventions,
            phase=form.phase,
            study_type=form.study_type,
            primary_sponsors=unique_primary_sponsors,
            all_sponsors=unique_all_sponsors,
            study_duration=form.study_duration,
            target_enrollment=form.target_enrollment,
            brief_summary=form.brief_summary,
            detailed_description=form.detailed_description,
            tags=unique_tags,
            notes=form.notes,
        )
        
        db.add(new_trial)
        await db.flush()
        await db.commit()
        
        # Prepare response
        response = MyTrialsResponse(
            id=new_trial.id,
            trial_uq_id=new_trial.trial_uq_id,
            trial_display_id=new_trial.trial_display_id,
            trial_version=new_trial.trial_version,
            status=new_trial.status,
            created_at=new_trial.created_at.isoformat(),
            trial_identifiers=unique_trial_identifiers,
            trial_title=new_trial.trial_title,
            official_title=new_trial.official_title,
            conditions=unique_conditions,
            interventions=unique_interventions,
            phase=new_trial.phase,
            study_type=new_trial.study_type,
            primary_sponsors=unique_primary_sponsors,
            all_sponsors=unique_all_sponsors,
            study_duration=new_trial.study_duration,
            target_enrollment=new_trial.target_enrollment,
            brief_summary=new_trial.brief_summary,
            detailed_description=new_trial.detailed_description,
            tags=unique_tags,
            notes=new_trial.notes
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
        trial_display_id="TEST101",
        trial_version="Version 1.0",
        trial_identifiers=["NCT04567890", "EudraCT-2024-001234"],
        trial_title="A Phase III Study of Drug X in Patients with Condition Y",
        official_title="A Randomized, Double-Blind, Placebo-Controlled Phase III Study of Drug X",
        conditions=["Breast Cancer", "Metastatic Cancer"],
        interventions=["Drug X", "Placebo"],
        phase="Phase 3",
        study_type="Interventional",
        primary_sponsors=["Pharmaceutical Company A"],
        all_sponsors=["Pharmaceutical Company A", "Research Institute B"],
        study_duration="24 months",
        target_enrollment=500,
        brief_summary="This study evaluates the efficacy of Drug X in treating condition Y.",
        detailed_description="Detailed description of the study objectives, methodology, and endpoints.",
        tags=["oncology", "phase-3"]
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
