import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, delete

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import (
    MyTrialDeliverable, MyTrialSection, MyTrialSectionContext
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class DeleteSectionForm(BaseModel):
    """Request model for deleting a deliverable section"""
    user_id: int = Field(..., description="ID of the user requesting the deletion")
    org_id: int = Field(..., description="Organization ID")
    deliverable_id: int = Field(..., description="Deliverable ID")
    section_id: int = Field(..., description="Section ID to delete")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "deliverable_id": 789,
                "section_id": 101
            }
        }
    }


async def handler(form: DeleteSectionForm, db: DBSession):
    try:
        # First, verify the deliverable exists and belongs to the organization
        deliverable_query = select(MyTrialDeliverable).where(
            MyTrialDeliverable.id == form.deliverable_id,
            MyTrialDeliverable.org_id == form.org_id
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
        section_query = select(MyTrialSection).where(
            MyTrialSection.id == form.section_id,
            MyTrialSection.deliverable_id == form.deliverable_id
        )
        
        section_result = await db.execute(section_query)
        section = section_result.scalar_one_or_none()
        
        if not section:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Deliverable section not found or access denied",
                data=None
            )
        
        # Store section info for response
        section_type = section.section_type
        section_name = section.section_name
            
        # Delete the deliverable section directly without relying on cascade
        # This avoids issues with missing related tables
        delete_section_stmt = delete(MyTrialSection).where(
            MyTrialSection.id == form.section_id,
            MyTrialSection.deliverable_id == form.deliverable_id
        )
        
        await db.execute(delete_section_stmt)
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Deliverable section '{section_title}' ({section_type}) deleted successfully",
            data={
                "deleted_section_id": form.section_id,
                "deleted_section_type": section_type,
                "deleted_section_title": section_title
            }
        )
        
    except Exception as e:
        logger.error(f"Error deleting deliverable section: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error deleting deliverable section: {str(e)}",
            data=None
        )

if __name__ == "__main__":

    from common.utils.utils_test import test_handler
    
    # Test deletion by section ID
    request = DeleteSectionForm(
        user_id=1,
        org_id=1,
        deliverable_id=3,
        section_id=3
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Delete by ID result:", result)