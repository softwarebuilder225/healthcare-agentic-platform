import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrials as MyProtocol
from common.sqlalchemy_models.my_trials._general.sections import SectionList
from common.sqlalchemy_models.my_trials._general.enum import SectionType, SectionStatus

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class SectionListForm(BaseModel):
    """Request model for retrieving a list of protocol sections"""
    user_id         : int                           = Field(..., description="User ID")
    org_id          : int                           = Field(..., description="Organization ID")
    protocol_id     : int                           = Field(..., description="Protocol ID")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "protocol_id": 789
            }
        }
    }


class ProtocolSectionListItemResponse(BaseModel):
    """Response model for a protocol section list item"""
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


async def handler(form: SectionListForm, db: DBSession):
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
        
        # Define content sections (sections that appear in protocol document)
        content_section_types = [
            SectionType.OBJECTIVES_ENDPOINTS,
            SectionType.STUDY_DESIGN,
            SectionType.ELIGIBILITY_CRITERIA,
            SectionType.STUDY_INTERVENTION,
            SectionType.SCHEDULE_ACTIVITIES,
            SectionType.STATISTICAL_CONSIDERATIONS
        ]
        
        # Build query for all sections - sorted by section_number
        query = select(SectionList).where(
            SectionList.protocol_id == form.protocol_id
        ).order_by(SectionList.section_number)
        
        # Execute query
        result = await db.execute(query)
        sections = result.scalars().all()
        
        # Build response - separate content and virtual sections
        content_sections = []
        virtual_sections = []
        
        for section in sections:
            section_item = ProtocolSectionListItemResponse(
                id=section.id,
                protocol_id=section.protocol_id,
                section_type=section.section_type.value,
                section_number=section.section_number,
                title=section.title,
                status=section.status.value,
                tags=section.tags or [],
                notes=section.notes,
                created_at=section.created_at.isoformat(),
                updated_at=section.updated_at.isoformat()
            )
            
            # Categorize: content sections vs everything else (virtual)
            if section.section_type in content_section_types:
                content_sections.append(section_item.model_dump())
            else:
                virtual_sections.append(section_item.model_dump())
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Protocol sections retrieved successfully",
            data={
                "content": content_sections,
                "virtual": virtual_sections
            }
        )
        
    except Exception as e:
        logger.error(f"Error retrieving protocol sections: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving protocol sections: {str(e)}",
            data=None
        )



if __name__ == "__main__":

    from common.utils.utils_test import test_handler
    
    # Test full featured handler
    request = SectionListForm(
        user_id=1,
        org_id=1,
        protocol_id=3
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Full handler result:", result)