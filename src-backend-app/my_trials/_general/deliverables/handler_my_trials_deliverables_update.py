import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrials, MyTrialsDeliverables

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class UpdateDeliverableForm(BaseModel):
    """Request model for updating a deliverable"""
    user_id: int = Field(..., description="ID of the user making the update")
    org_id: int = Field(..., description="Organization ID")
    deliverable_id: int = Field(..., description="Deliverable ID to update")
    description: Optional[str] = Field(None, description="Description to update")
    stage: Optional[str] = Field(None, description="Regulatory stage to update")
    category: Optional[str] = Field(None, description="Category to update")
    status: Optional[str] = Field(None, description="Status to update")
    notes: Optional[str] = Field(None, description="Notes to update")
    tags: Optional[List[str]] = Field(None, description="Tags to update")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "deliverable_id": 1,
                "description": "Updated description for the protocol",
                "stage": "Pre-IND",
                "category": "Protocol Documents",
                "status": "in_progress",
                "notes": "Updated notes",
                "tags": ["oncology", "phase-3"]
            }
        }
    }


async def handler(form: UpdateDeliverableForm, db: DBSession):
    try:
        # Find the deliverable
        query = select(MyTrialsDeliverables).where(
            MyTrialsDeliverables.id == form.deliverable_id,
            MyTrialsDeliverables.org_id == form.org_id
        )
        
        result = await db.execute(query)
        deliverable = result.scalar_one_or_none()
        
        if not deliverable:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Deliverable not found or access denied",
                data=None
            )
        
        # Update fields if provided
        if form.description is not None:
            deliverable.description = form.description
        
        if form.stage is not None:
            deliverable.stage = form.stage
        
        if form.category is not None:
            deliverable.category = form.category
        
        if form.status is not None:
            deliverable.status = form.status
        
        if form.notes is not None:
            deliverable.notes = form.notes
        
        if form.tags is not None:
            # Remove duplicates
            deliverable.tags = list(set(form.tags))
        
        # Commit changes
        await db.commit()
        
        # Refresh to get the updated values with proper enum conversion
        await db.refresh(deliverable)
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Deliverable updated successfully",
            data={
                "deliverable_id": deliverable.id,
                "deliverable_uq_id": deliverable.deliverable_uq_id.value,
                "name": deliverable.name,
                "description": deliverable.description,
                "stage": deliverable.stage,
                "category": deliverable.category,
                "status": deliverable.status.value,
                "notes": deliverable.notes,
                "tags": deliverable.tags or [],
                "updated_at": deliverable.updated_at.isoformat()
            }
        )
        
    except Exception as e:
        logger.error(f"Error updating deliverable: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating deliverable: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler
    
    request = UpdateDeliverableForm(
        user_id=41,
        org_id=149,
        deliverable_id=1,
        description="Updated protocol description",
        stage="Pre-IND",
        category="Protocol Documents",
        status="in_progress",
        notes="Updated protocol notes",
        tags=["oncology", "phase-3", "updated"]
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)
