import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, and_

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import (
    MyTrials, MyTrialsInfo, MyTrialsDeliverables, MyTrialsDeliverablesTrialContext
)
from common.sqlalchemy_models.my_trials._general.enum import MyTrialsStatus

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class EditProtocolForm(BaseModel):
    """Request model for editing an existing protocol deliverable"""

    org_id                  : Optional[int] = Field(None, description="Organization ID")
    trial_id                : Optional[int] = Field(None, description="MyTrials ID to edit")
    nct_trial_id            : Optional[str] = Field(None, description="NCT Trial ID")
    my_trials_version_name  : Optional[str] = Field(None, description="Version name for the trial")
    status                  : Optional[str] = Field(None, description="Protocol deliverable status")
    tags                    : Optional[List[str]] = Field(None, description="Tags for protocol deliverable")
    notes                   : Optional[str] = Field(None, description="Notes for protocol deliverable")

    # Trial information from MyTrialsInfo
    trial_title             : Optional[str] = Field(None, description="Title of the trial")
    conditions              : Optional[List[str]] = Field(None, description="Medical conditions")
    
    # Trial contexts (list of context dictionaries)
    trial_context          : Optional[List[Dict[str, Any]]] = Field(None, description="Trial context information (context_type, trial_info, source, notes, tags)")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 456,
                "trial_id": 1,
                "nct_trial_id": "NCT04567890",
                "my_trials_version_name": "Version 2.0",
                "status": "in_progress",
                "trial_title": "A Phase III Study of Drug X in Patients with Condition Y",
                "conditions": ["Breast Cancer", "Metastatic Cancer"],
                "trial_context": [
                    {
                        "context_type": "trial_background",
                        "trial_info": "Updated scientific background...",
                        "source": "Protocol v2.0",
                        "notes": "Revised after FDA feedback",
                        "tags": ["background", "scientific"]
                    }
                ],
                "tags": ["oncology", "breast-cancer", "phase-3"],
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
        
        # Find the existing trial
        query = select(MyTrials).where(
            MyTrials.id == form.trial_id,
            MyTrials.org_id == form.org_id
        )
        
        result = await db.execute(query)
        my_trial = result.scalar_one_or_none()
        
        if not my_trial:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Trial not found or access denied",
                data=None
            )
        
        # Update trial fields if provided
        if form.nct_trial_id is not None:
            my_trial.trial_id = form.nct_trial_id
        if form.my_trials_version_name is not None:
            my_trial.my_trials_version_name = form.my_trials_version_name
        
        # Get or create protocol deliverable
        deliverable_query = select(MyTrialsDeliverables).where(
            MyTrialsDeliverables.my_trials_id == my_trial.id,
            MyTrialsDeliverables.deliverable_uq_id == 'full_protocol'
        )
        deliverable_result = await db.execute(deliverable_query)
        protocol_deliverable = deliverable_result.scalar_one_or_none()
        
        if not protocol_deliverable:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Protocol deliverable not found",
                data=None
            )
        
        # Update protocol deliverable fields if provided
        if form.status is not None:
            protocol_deliverable.status = form.status
        if form.tags is not None:
            protocol_deliverable.tags = list(set(form.tags))
        if form.notes is not None:
            protocol_deliverable.notes = form.notes
        
        # Check if we need to create or update trial info
        has_trial_info_data = any([form.trial_title, form.conditions])
        
        if has_trial_info_data:
            # Check if trial info already exists
            trial_info_query = select(MyTrialsInfo).where(
                MyTrialsInfo.my_trials_id == my_trial.id
            )
            trial_info_result = await db.execute(trial_info_query)
            trial_info = trial_info_result.scalar_one_or_none()
            
            if not trial_info:
                # Create new trial info
                trial_info = MyTrialsInfo(
                    my_trials_id=my_trial.id
                )
                db.add(trial_info)
            
            # Update trial info fields if provided
            if form.trial_title is not None:
                trial_info.trial_title = form.trial_title
            if form.conditions is not None:
                trial_info.conditions = list(set(form.conditions))
        
        # Handle trial contexts
        if form.trial_context is not None:
            # Delete existing contexts for this deliverable
            delete_query = select(MyTrialsDeliverablesTrialContext).where(
                MyTrialsDeliverablesTrialContext.deliverable_id == protocol_deliverable.id
            )
            delete_result = await db.execute(delete_query)
            existing_contexts = delete_result.scalars().all()
            for ctx in existing_contexts:
                await db.delete(ctx)
            
            # Create new contexts
            for context_data in form.trial_context:
                new_context = MyTrialsDeliverablesTrialContext(
                    deliverable_id=protocol_deliverable.id,
                    context_type=context_data.get('context_type'),
                    trial_info=context_data.get('trial_info'),
                    source=context_data.get('source'),
                    notes=context_data.get('notes'),
                    tags=context_data.get('tags', [])
                )
                db.add(new_context)
        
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
        org_id=149,
        trial_id=1,
        # nct_trial_id="NCT04567890",
        my_trials_version_name="Version 2.0",
        status="in_progress",
        trial_context=[
            {
                "context_type": "trial_background",
                "trial_info": "Updated trial information.",
                "source": "Protocol v2.0",
                "notes": "Updated after review",
                "tags": ["background"]
            }
        ],
        tags=["oncology", "phase-3", "updated"]
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)
