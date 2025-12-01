import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, delete

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables, MyTrialsDeliverablesTrialContext

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class TrialContextItem(BaseModel):
    """Model for a single trial context item"""
    context_type: Optional[str] = Field(None, description="Type of context (e.g., 'trial_background', 'regulatory', 'market_data')")
    trial_info: str = Field(..., description="Trial context information")
    source: Optional[str] = Field(None, description="Source of this context")
    notes: Optional[str] = Field(None, description="Additional notes")
    tags: Optional[List[str]] = Field(default_factory=list, description="Tags for categorization")


class UpdateTrialContextsForm(BaseModel):
    """Request model for updating trial contexts for a deliverable"""
    user_id: int = Field(..., description="ID of the user making the update")
    org_id: int = Field(..., description="Organization ID")
    deliverable_id: int = Field(..., description="Deliverable ID to update trial contexts for")
    trial_contexts: List[TrialContextItem] = Field(..., description="List of trial context items (will replace all existing)")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "deliverable_id": 1,
                "trial_contexts": [
                    {
                        "context_type": "trial_background",
                        "trial_info": "This is a Phase 3 study for advanced melanoma",
                        "source": "Clinical Protocol v1.0",
                        "notes": "Key background information",
                        "tags": ["phase-3", "oncology"]
                    },
                    {
                        "context_type": "regulatory",
                        "trial_info": "FDA Fast Track designation received",
                        "source": "FDA Communication",
                        "tags": ["regulatory", "fda"]
                    }
                ]
            }
        }
    }


async def handler(form: UpdateTrialContextsForm, db: DBSession):
    try:
        # Verify the deliverable exists and user has access
        deliverable_query = select(MyTrialsDeliverables).where(
            MyTrialsDeliverables.id == form.deliverable_id,
            MyTrialsDeliverables.org_id == form.org_id
        )
        deliverable_result = await db.execute(deliverable_query)
        deliverable = deliverable_result.scalar_one_or_none()
        
        if not deliverable:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Deliverable not found or access denied",
                data=None
            )
        
        # Delete all existing trial contexts for this deliverable
        delete_query = delete(MyTrialsDeliverablesTrialContext).where(
            MyTrialsDeliverablesTrialContext.deliverable_id == form.deliverable_id
        )
        delete_result = await db.execute(delete_query)
        deleted_count = delete_result.rowcount
        
        # Insert new trial contexts
        new_contexts = []
        for context_item in form.trial_contexts:
            new_context = MyTrialsDeliverablesTrialContext(
                deliverable_id=form.deliverable_id,
                context_type=context_item.context_type,
                trial_info=context_item.trial_info,
                source=context_item.source,
                notes=context_item.notes,
                tags=context_item.tags or []
            )
            db.add(new_context)
            new_contexts.append(new_context)
        
        # Commit all changes
        await db.commit()
        
        # Refresh to get the created IDs and timestamps
        for context in new_contexts:
            await db.refresh(context)
        
        # Build response
        context_responses = [
            {
                "id": context.id,
                "deliverable_id": context.deliverable_id,
                "context_type": context.context_type,
                "trial_info": context.trial_info,
                "source": context.source,
                "notes": context.notes,
                "tags": context.tags or [],
                "created_at": context.created_at.isoformat(),
                "updated_at": context.updated_at.isoformat()
            }
            for context in new_contexts
        ]
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Trial contexts updated: deleted {deleted_count}, created {len(new_contexts)}",
            data={
                "deliverable_id": form.deliverable_id,
                "deliverable_name": deliverable.name,
                "deleted_count": deleted_count,
                "created_count": len(new_contexts),
                "trial_contexts": context_responses
            }
        )
        
    except Exception as e:
        logger.error(f"Error updating trial contexts: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating trial contexts: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = UpdateTrialContextsForm(
        user_id=41,
        org_id=149,
        deliverable_id=1,
        trial_contexts=[
            TrialContextItem(
                context_type="trial_background",
                trial_info="Phase 3 study for advanced melanoma",
                source="Clinical Protocol v1.0",
                notes="Key background",
                tags=["phase-3", "oncology"]
            ),
            TrialContextItem(
                context_type="regulatory",
                trial_info="FDA Fast Track designation",
                source="FDA Communication",
                tags=["regulatory"]
            )
        ]
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)
