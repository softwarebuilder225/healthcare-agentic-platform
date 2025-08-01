import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, delete

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.sections import (
    ProtocolSections, ProtocolSectionInfo, ProtocolSectionDocument
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class DeleteProtocolSectionForm(BaseModel):
    """Request model for deleting a protocol section"""
    user_id: int = Field(..., description="ID of the user requesting the deletion")
    org_id: int = Field(..., description="Organization ID")
    protocol_id: int = Field(..., description="Protocol ID")
    section_id: int = Field(..., description="Section ID to delete")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "protocol_id": 789,
                "section_id": 101
            }
        }
    }


async def handler(form: DeleteProtocolSectionForm, db: DBSession):
    try:
        # First, verify the protocol exists and belongs to the organization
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
        
        # Find the protocol section by ID and protocol_id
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
        
        # Store section info for response
        section_type = section.section_type.value
        section_title = section.title
            
        # Delete the protocol section directly without relying on cascade
        # This avoids issues with missing related tables
        delete_section_stmt = delete(ProtocolSections).where(
            ProtocolSections.id == form.section_id,
            ProtocolSections.protocol_id == form.protocol_id
        )
        
        await db.execute(delete_section_stmt)
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Protocol section '{section_title}' ({section_type}) deleted successfully",
            data={
                "deleted_section_id": form.section_id,
                "deleted_section_type": section_type,
                "deleted_section_title": section_title
            }
        )
        
    except Exception as e:
        logger.error(f"Error deleting protocol section: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error deleting protocol section: {str(e)}",
            data=None
        )

if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test deletion by section ID
    request = DeleteProtocolSectionForm(
        user_id=1,
        org_id=1,
        protocol_id=4,
        section_id=6
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Delete by ID result:", result)