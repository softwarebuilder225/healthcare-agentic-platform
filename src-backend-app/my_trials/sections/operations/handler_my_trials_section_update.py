import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables
from common.sqlalchemy_models.my_trials._general.sections import SectionList
from common.sqlalchemy_models.my_trials._general.enum import SectionStatus

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class UpdateSectionForm(BaseModel):
    """Request model for updating a deliverable section"""
    deliverable_id  : int = Field(..., description="Deliverable ID")
    section_id      : int = Field(..., description="Section ID to update")
    org_id          : Optional[int] = Field(None, description="Organization ID")
    user_id         : Optional[int] = Field(None, description="User ID of the requester")
    tags            : Optional[List[str]] = Field(None, description="Tags to update")
    status          : Optional[str] = Field(None, description="Section status to update")
    notes           : Optional[str] = Field(None, description="Notes to update")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "user_id": 1,
                "deliverable_id": 789,
                "section_id": 101,
                "tags": ["oncology", "phase-3", "updated"],
                "status": "in_review",
                "notes": "Updated section with new requirements"
            }
        }
    }


async def handler(form: UpdateSectionForm, db: DBSession):
    try:
        # First verify deliverable exists and belongs to organization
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
        
        # Find the deliverable section by ID and deliverable_id
        section_query = select(SectionList).where(
            SectionList.id == form.section_id,
            SectionList.deliverable_id == form.deliverable_id
        )
        
        section_result = await db.execute(section_query)
        section = section_result.scalar_one_or_none()
        
        if not section:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Deliverable section not found or access denied",
                data=None
            )
        
        # Update tags if provided
        if form.tags is not None:
            section.tags = form.tags
        
        # Update status if provided
        if form.status is not None:
            section.status = form.status
        
        # Update notes if provided
        if form.notes is not None:
            section.notes = form.notes
        
        # Commit changes
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Deliverable section updated successfully.",
            data=None
        )
        
    except Exception as e:
        logger.error(f"Error updating deliverable section: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating deliverable section: {str(e)}",
            data=None
        )

if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test update by section ID
    request = UpdateSectionForm(
        org_id=1,
        user_id=1,
        deliverable_id=4,
        section_id=5,
        tags=["oncology", "phase-3", "updated"],
        status="draft",
        notes="Updated section with additional requirements"
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Update by ID result:", result)