import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrial
from common.sqlalchemy_models.my_trials._main.enum import TrialStatus

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class EditMyTrialsForm(BaseModel):
    """Request model for editing a trial"""
    my_trials_id        : Optional[int] = Field(None, description="Trial ID to edit")
    user_id             : Optional[int] = Field(None, description="User ID")
    
    # Basic metadata fields
    status              : Optional[str] = Field(None, description="Status to update")
    tags                : Optional[List[str]] = Field(None, description="Tags to update")
    notes               : Optional[str] = Field(None, description="Notes to update")
    
    # Comprehensive trial information fields
    trial_display_id    : Optional[str] = Field(None, description="Trial display ID (e.g. NCT number)")
    trial_identifiers   : Optional[List[str]] = Field(None, description="Trial identifiers (NCT ID, EudraCT, etc.)")
    trial_title         : Optional[str] = Field(None, description="Trial title")
    official_title      : Optional[str] = Field(None, description="Official trial title")
    brief_title         : Optional[str] = Field(None, description="Brief trial title")
    conditions          : Optional[List[str]] = Field(None, description="Medical conditions studied")
    interventions       : Optional[List[str]] = Field(None, description="Trial interventions")
    phase               : Optional[str] = Field(None, description="Trial phase")
    study_type          : Optional[str] = Field(None, description="Type of study")
    primary_sponsors    : Optional[List[str]] = Field(None, description="Primary sponsors")
    all_sponsors        : Optional[List[str]] = Field(None, description="All sponsors")
    study_duration      : Optional[str] = Field(None, description="Study duration details")
    target_enrollment   : Optional[int] = Field(None, description="Target enrollment")
    brief_summary       : Optional[str] = Field(None, description="Brief summary")
    detailed_description: Optional[str] = Field(None, description="Detailed description")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "my_trials_id": 1,
                "user_id": 123,
                "status": "in_progress",
                "tags": ["oncology", "updated"],
                "trial_title": "Updated Trial Title",
                "official_title": "Updated Trial Title",
                "conditions": ["Updated Condition"],
                "phase": "Phase 3"
            }
        }
    }


async def handler(form: EditMyTrialsForm, db: DBSession):
    try:
        # Find the trial
        query = select(MyTrial).where(MyTrial.id == form.my_trials_id)
        
        result = await db.execute(query)
        trial = result.scalar_one_or_none()
        
        if not trial:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Trial not found",
                data=None
            )
        
        # Update basic metadata fields (only if explicitly sent in request)
        if 'status' in form.model_fields_set:
            if form.status is not None:
                trial.status = TrialStatus(form.status)
            else:
                trial.status = None
        
        if 'tags' in form.model_fields_set:
            if form.tags is not None:
                # Remove duplicates
                trial.tags = list(set(form.tags))
            else:
                trial.tags = None
        
        if 'notes' in form.model_fields_set:
            trial.notes = form.notes
        
        # Update comprehensive trial information fields (only if explicitly sent in request)
        if 'trial_display_id' in form.model_fields_set:
            trial.trial_display_id = form.trial_display_id

        if 'trial_identifiers' in form.model_fields_set:
            trial.trial_identifiers = form.trial_identifiers

        if 'trial_title' in form.model_fields_set:
            trial.trial_title = form.trial_title
        
        if 'official_title' in form.model_fields_set:
            trial.official_title = form.official_title
        
        if 'brief_title' in form.model_fields_set:
            trial.trial_title = form.brief_title
                    
        if 'conditions' in form.model_fields_set:
            trial.conditions = form.conditions
        
        if 'interventions' in form.model_fields_set:
            trial.interventions = form.interventions
        
        if 'phase' in form.model_fields_set:
            trial.phase = form.phase
        
        if 'study_type' in form.model_fields_set:
            trial.study_type = form.study_type
        
        if 'primary_sponsors' in form.model_fields_set:
            trial.primary_sponsors = form.primary_sponsors
        
        if 'all_sponsors' in form.model_fields_set:
            trial.all_sponsors = form.all_sponsors
        
        if 'study_duration' in form.model_fields_set:
            trial.study_duration = form.study_duration
        
        if 'target_enrollment' in form.model_fields_set:
            trial.target_enrollment = form.target_enrollment
        
        if 'brief_summary' in form.model_fields_set:
            trial.brief_summary = form.brief_summary
        
        if 'detailed_description' in form.model_fields_set:
            trial.detailed_description = form.detailed_description
        
        # Commit changes
        await db.commit()
        await db.refresh(trial)
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Trial updated successfully",
            data=None
        )
        
    except ValueError as e:
        logger.error(f"Invalid status value: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Invalid status value: {str(e)}",
            data=None
        )
    except Exception as e:
        logger.error(f"Error editing trial: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error editing trial: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = EditMyTrialsForm(
        my_trials_id=4,
        user_id=1,
        status="initialized",
        tags=["yo", "updated", "test"],
        notes="This is a note.",
        trial_identifiers=[],
        official_title="",
        brief_title="test 0112",
        conditions=[],
        interventions=[],
        phase="Phase 2",
        study_type="Interventional",
        primary_sponsors=[],
        all_sponsors=[],
        study_duration="",
        target_enrollment=None,
        brief_summary="This is a brief summary.",
        detailed_description=""
    )
    
    result = test_handler(handler, request, stage='dev', db='t')
    print(result)
