import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables, MyTrialsDeliverablesTrialContext

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class TrialContextListForm(BaseModel):
    """Request model for retrieving trial contexts for a deliverable"""
    user_id: int = Field(..., description="ID of the user requesting the trial contexts")
    org_id: int = Field(..., description="Organization ID")
    deliverable_id: int = Field(..., description="Deliverable ID to retrieve trial contexts for")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "deliverable_id": 1
            }
        }
    }


class TrialContextResponse(BaseModel):
    """Response model for a trial context"""
    id: int
    deliverable_id: int
    context_type: Optional[str] = None
    trial_info: str
    source: Optional[str] = None
    notes: Optional[str] = None
    tags: List[str] = []
    updated_at: str


async def handler(form: TrialContextListForm, db: DBSession):
    try:
        # Verify the deliverable exists and user has access
        deliverable_query = select(MyTrialsDeliverables).where(
            MyTrialsDeliverables.id == form.deliverable_id
        )
        deliverable_result = await db.execute(deliverable_query)
        deliverable = deliverable_result.scalar_one_or_none()
        
        if not deliverable:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Deliverable not found",
                data=None
            )
        
        # Get all trial contexts for this deliverable
        contexts_query = select(MyTrialsDeliverablesTrialContext).where(
            MyTrialsDeliverablesTrialContext.deliverable_id == form.deliverable_id
        ).order_by(MyTrialsDeliverablesTrialContext.updated_at.desc())
        
        result = await db.execute(contexts_query)
        contexts = result.scalars().all()
        
        # Build response
        context_responses = [
            TrialContextResponse(
                id=context.id,
                deliverable_id=context.deliverable_id,
                context_type=context.context_type,
                trial_info=context.trial_info,
                source=context.source,
                notes=context.notes,
                tags=context.tags or [],
                updated_at=context.updated_at.isoformat()
            )
            for context in contexts
        ]
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(context_responses)} trial context(s) for deliverable",
            data={
                "deliverable_id": form.deliverable_id,
                "deliverable_name": deliverable.name,
                "trial_contexts": [c.model_dump() for c in context_responses]
            }
        )
        
    except Exception as e:
        logger.error(f"Error retrieving trial contexts: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving trial contexts: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = TrialContextListForm(
        user_id=41,
        org_id=149,
        deliverable_id=1
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)
