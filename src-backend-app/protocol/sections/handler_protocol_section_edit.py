import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.sections import (
    ProtocolSections, ProtocolSectionInfo
)
from common.sqlalchemy_models.protocol.enum import SectionType, SectionStatus

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class EditProtocolSectionForm(BaseModel):
    """Request model for editing an existing protocol section"""

    org_id                  : int = Field(..., description="Organization ID")
    protocol_id             : int = Field(..., description="Protocol ID")
    section_id              : int = Field(..., description="Section ID to edit")
    
    # Protocol section fields
    section_type            : Optional[SectionType] = Field(None, description="Section Type")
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
                "protocol_id": 789,
                "section_id": 101,
                "section_type": "objectives_endpoints",
                "title": "Updated Objectives and Endpoints",
                "status": "in_progress",
                "additional_background": "Updated background information for this section...",
                "tags": ["oncology", "phase-3", "updated"],
                "notes": "Updated section notes"
            }
        }
    }


class EditProtocolSectionResponse(BaseModel):
    """Response model for protocol section editing"""
    id                      : int
    protocol_id             : int
    section_type            : str
    title                   : str
    status                  : str
    updated_at              : str

    # Section info
    section_info            : Optional[Dict[str, Any]] = None


async def handler(form: EditProtocolSectionForm, db: DBSession):
    try:
        # First verify protocol exists and belongs to organization
        protocol_query = select(MyProtocol).where(
            MyProtocol.id == form.protocol_id,
            MyProtocol.org_id == form.org_id
        )
        protocol_result = await db.execute(protocol_query)
        protocol = protocol_result.scalar_one_or_none()
        
        if not protocol:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Protocol not found or access denied",
                data=None
            )
        
        print("protocol found")
        # Find the existing protocol section
        section_query = select(ProtocolSections).where(
            ProtocolSections.id == form.section_id,
            ProtocolSections.protocol_id == form.protocol_id
        )
        
        section_result = await db.execute(section_query)
        section = section_result.scalar_one_or_none()
        
        if not section:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Protocol section not found or access denied",
                data=None
            )
        print("protocol section found")
        # Check if section type change would create a duplicate
        if form.section_type is not None and form.section_type != section.section_type:
            if isinstance(form.section_type, str):
                try:
                    section_type = SectionType(form.section_type)
                except ValueError:
                    raise Exception(f"Invalid Section type: {form.section_type}")
            else:
                section_type = form.section_type

            duplicate_check_query = select(ProtocolSections).where(
                ProtocolSections.protocol_id == form.protocol_id,
                ProtocolSections.section_type == section_type,
                ProtocolSections.id != form.section_id
            )
            duplicate_result = await db.execute(duplicate_check_query)
            duplicate_section = duplicate_result.scalar_one_or_none()
            

            if duplicate_section:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Section of type '{form.section_type.value}' already exists for this protocol",
                    data=None
                )
        
        # Update protocol section fields if provided
        if form.section_type is not None:
            print("updating section type")
            # section type filter - convert strings to enum values
            if isinstance(form.section_type, str):
                try:
                    section_type = SectionType(form.section_type)
                except ValueError:
                    raise Exception(f"Invalid section status: {form.section_type}")
            else:
                section_type = form.section_type

            section.section_type = section_type
        if form.title is not None:
            section.title = form.title
        if form.status is not None:
            print("updating section status")
            # Status filter - convert strings to enum values
            if isinstance(form.status, str):
                try:
                    status = SectionStatus(form.status)
                except ValueError:
                    raise Exception(f"Invalid section status: {form.status}")
            else:
                status = form.status

            section.status = status

        if form.tags is not None:
            section.tags = form.tags
        if form.notes is not None:
            section.notes = form.notes
        
        print("all done")
        # Handle additional background information
        if form.additional_background is not None:
            # Check if background info already exists
            info_query = select(ProtocolSectionInfo).where(
                ProtocolSectionInfo.section_id == form.section_id,
                ProtocolSectionInfo.protocol_id == form.protocol_id,
                ProtocolSectionInfo.info_type == "background"
            )
            info_result = await db.execute(info_query)
            existing_info = info_result.scalar_one_or_none()
            
            if existing_info:
                # Update existing info
                existing_info.info_content = form.additional_background
            else:
                # Create new info record
                new_info = ProtocolSectionInfo(
                    protocol_id=form.protocol_id,
                    section_id=form.section_id,
                    info_type="background",
                    info_content=form.additional_background
                )
                db.add(new_info)
        
        # Commit all changes
        await db.commit()
        
        # Prepare response with updated section info
        section_info_dict = None
        if form.additional_background is not None:
            section_info_dict = {
                "info_type": "background",
                "info_content": form.additional_background
            }
        
        response = EditProtocolSectionResponse(
            id=section.id,
            protocol_id=section.protocol_id,
            section_type=section.section_type.value,
            title=section.title,
            status=section.status.value,
            updated_at=section.updated_at.isoformat(),
            section_info=section_info_dict
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Protocol section updated successfully",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error updating protocol section: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error updating protocol section: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test edit by section ID
    request = EditProtocolSectionForm(
        org_id=1,
        protocol_id=4,
        section_id=5,
        section_type="statistical_considerations",
        title="Updated Statistical Considerations",
        status="not_started",
        additional_background="Updated background information for statistical considerations.",
        tags=["oncology", "phase-3", "updated"],
        notes="Updated section with new requirements"
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Edit by ID result:", result)