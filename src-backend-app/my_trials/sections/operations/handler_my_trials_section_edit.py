import logging
import os
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables
from common.sqlalchemy_models.my_trials._general.sections import (
    SectionList, SectionInfo
)
from common.sqlalchemy_models.my_trials._general.enum import (
    SectionStatus
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class EditSectionForm(BaseModel):
    """Request model for editing an existing deliverable section"""

    org_id                  : Optional[int] = Field(None, description="Organization ID")
    user_id                 : Optional[int] = Field(None, description="User ID")
    deliverable_id          : int = Field(..., description="Deliverable ID")
    section_id              : int = Field(..., description="Section ID to edit")
    
    # Deliverable section fields (section_type is not editable)
    title                   : Optional[str] = Field(None, description="Section title")
    status                  : Optional[SectionStatus] = Field(None, description="Section status")
    tags                    : Optional[List[str]] = Field(None, description="Tags for categorization")
    notes                   : Optional[str] = Field(None, description="Additional notes")

    # Section information
    additional_background   : Optional[str] = Field(None, description="Additional background information")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 456,
                "user_id": 123,
                "deliverable_id": 789,
                "section_id": 101,
                "title": "Updated Objectives and Endpoints",
                "status": "in_progress",
                "additional_background": "Updated background information for this section...",
                "tags": ["oncology", "phase-3", "updated"],
                "notes": "Updated section notes"
            }
        }
    }


class EditDeliverableSectionResponse(BaseModel):
    """Response model for deliverable section editing"""
    id                      : int
    deliverable_id          : int
    section_type            : str
    title                   : str
    status                  : str
    updated_at              : str

    # Section info
    section_info            : Optional[Dict[str, Any]] = None


async def handler(form: EditSectionForm, db: DBSession):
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
        
        # Find the existing deliverable section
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
        
        # Update protocol section fields if provided
        if form.title is not None:
            section.title = form.title
            
        if form.status is not None:
            # Status filter - convert strings to enum values
            if isinstance(form.status, str):
                try:
                    status = SectionStatus(form.status)
                except ValueError:
                    raise Exception(f"Invalid Section status: {form.status}")
            else:
                status = form.status

            section.status = status

        if form.tags is not None:
            section.tags = form.tags
            
        if form.notes is not None:
            section.notes = form.notes

        # Handle additional background information
        if form.additional_background is not None:
            # Check if background info already exists
            info_query = select(SectionInfo).where(
                SectionInfo.section_id == form.section_id,
                SectionInfo.deliverable_id == form.deliverable_id,
                SectionInfo.info_type == "background"
            )
            info_result = await db.execute(info_query)
            existing_info = info_result.scalar_one_or_none()
            
            if existing_info:
                # Update existing info
                existing_info.info_content = form.additional_background
            else:
                # Create new info record
                new_info = SectionInfo(
                    deliverable_id=form.deliverable_id,
                    section_id=form.section_id,
                    info_type="background",
                    info_content=form.additional_background
                )
                db.add(new_info)
        
        # Commit all changes
        await db.commit()

        # Refresh to get updated data
        await db.refresh(section)
        
        # Prepare response with updated section info
        section_info_dict = None
        if form.additional_background is not None:
            section_info_dict = {
                "info_type": "background",
                "info_content": form.additional_background
            }
        
        response = EditDeliverableSectionResponse(
            id=section.id,
            deliverable_id=section.deliverable_id,
            section_type=section.section_type.value,
            title=section.title,
            status=section.status.value,
            updated_at=section.updated_at.isoformat(),
            section_info=section_info_dict
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Deliverable section updated successfully",
            data=response.model_dump()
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
    
    # Test edit by section ID
    request = EditSectionForm(
        org_id=1,
        user_id=1,
        deliverable_id=2,
        section_id=4,
        title="Updated Objectives and Endpoints",
        status="not_started",
        additional_background="Updated background information for objectives and endpoints.",
        tags=["oncology", "phase-3", "updated"],
        notes="Updated section with new requirements"
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)