import logging
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.sections import (
    ProtocolSections, ProtocolSectionInfo, ProtocolSectionDocument
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class ProtocolSectionDetailForm(BaseModel):
    """Request model for retrieving protocol section details"""
    user_id: int = Field(..., description="ID of the user requesting the details")
    org_id: int = Field(..., description="Organization ID")
    protocol_id: int = Field(..., description="Protocol ID")
    section_id: int = Field(..., description="Section ID to retrieve")
    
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


class SectionInfoDetail(BaseModel):
    """Model for section info details"""
    id: int
    info_type: str
    info_content: Optional[str] = None
    info_metadata: Optional[Dict[str, Any]] = None
    created_at: str
    updated_at: str


class ProtocolSectionDetailResponse(BaseModel):
    """Response model for protocol section details"""
    id: int
    protocol_id: int
    section_type: str
    section_number: str
    title: str
    status: str
    tags: List[str]
    notes: Optional[str] = None
    created_at: str
    updated_at: str
    
    # Related information (flattened)
    additional_background: Optional[str] = None
    section_info: List[SectionInfoDetail] = []


async def handler(form: ProtocolSectionDetailForm, db: DBSession):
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
        
        # Find the protocol section with related info loaded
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
        
        # Get section info records
        info_query = select(ProtocolSectionInfo).where(
            ProtocolSectionInfo.section_id == form.section_id,
            ProtocolSectionInfo.protocol_id == form.protocol_id
        ).order_by(ProtocolSectionInfo.created_at)
        
        info_result = await db.execute(info_query)
        section_infos = info_result.scalars().all()
        
        # Extract additional background (flattened)
        additional_background = None
        for info in section_infos:
            if info.info_type == "background":
                additional_background = info.info_content
                break
        
        # Prepare section info details
        section_info_details = []
        for info in section_infos:
            info_detail = SectionInfoDetail(
                id=info.id,
                info_type=info.info_type,
                info_content=info.info_content,
                info_metadata=info.info_metadata,
                created_at=info.created_at.isoformat(),
                updated_at=info.updated_at.isoformat()
            )
            section_info_details.append(info_detail)
        
        # Prepare response
        response = ProtocolSectionDetailResponse(
            id=section.id,
            protocol_id=section.protocol_id,
            section_type=section.section_type.value,
            section_number=section.section_number,
            title=section.title,
            status=section.status.value,
            tags=section.tags or [],
            notes=section.notes,
            created_at=section.created_at.isoformat(),
            updated_at=section.updated_at.isoformat(),
            additional_background=additional_background,
            section_info=section_info_details
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Protocol section details retrieved successfully",
            data=response.model_dump()
        )
        
    except Exception as e:
        logger.error(f"Error retrieving protocol section details: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving protocol section details: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test detail by section ID
    request = ProtocolSectionDetailForm(
        user_id=1,
        org_id=1,
        protocol_id=4,
        section_id=5
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Detail by ID result:", result)