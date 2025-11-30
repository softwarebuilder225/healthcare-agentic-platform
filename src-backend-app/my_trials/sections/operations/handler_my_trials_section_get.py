import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables
from common.sqlalchemy_models.my_trials._general.sections import SectionList
from common.sqlalchemy_models.my_trials._general.enum import SectionType, SectionStatus

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class SectionListForm(BaseModel):
    """Request model for retrieving a list of deliverable sections"""
    user_id         : int                           = Field(..., description="User ID")
    org_id          : int                           = Field(..., description="Organization ID")
    deliverable_id  : int                           = Field(..., description="Deliverable ID")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "deliverable_id": 789
            }
        }
    }


class DeliverableSectionListItemResponse(BaseModel):
    """Response model for a deliverable section list item"""
    id: int
    deliverable_id: int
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
        
        # Get deliverable type to determine content sections
        deliverable_uq_id = deliverable.deliverable_type.value if deliverable.deliverable_type else None
        
        # Define content sections based on deliverable type
        if deliverable_uq_id == "full_protocol":
            content_section_types = [
                SectionType.OBJECTIVES_ENDPOINTS,
                SectionType.STUDY_DESIGN,
                SectionType.ELIGIBILITY_CRITERIA,
                SectionType.STUDY_INTERVENTION,
                SectionType.SCHEDULE_ACTIVITIES,
                SectionType.STATISTICAL_CONSIDERATIONS
            ]
        elif deliverable_uq_id == "clinical_study_report":
            content_section_types = [
                SectionType.CSR_SYNOPSIS,
                SectionType.CSR_INTRODUCTION,
                SectionType.CSR_STUDY_OBJECTIVES,
                SectionType.CSR_INVESTIGATIONAL_PLAN,
                SectionType.CSR_STUDY_PATIENTS,
                SectionType.CSR_EFFICACY_EVALUATION,
                SectionType.CSR_SAFETY_EVALUATION,
                SectionType.CSR_DISCUSSION_CONCLUSIONS
            ]
        else:
            # Default to empty list for unknown deliverable types
            content_section_types = []
        
        # Build query for all sections - sorted by section_number
        query = select(SectionList).where(
            SectionList.deliverable_id == form.deliverable_id
        ).order_by(SectionList.section_number)
        
        # Execute query
        result = await db.execute(query)
        sections = result.scalars().all()
        
        # Build response - separate content and virtual sections
        content_sections = []
        virtual_sections = []
        
        for section in sections:
            section_item = DeliverableSectionListItemResponse(
                id=section.id,
                deliverable_id=section.deliverable_id,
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
            message="Deliverable sections retrieved successfully",
            data={
                "content": content_sections,
                "virtual": virtual_sections
            }
        )
        
    except Exception as e:
        logger.error(f"Error retrieving deliverable sections: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving deliverable sections: {str(e)}",
            data=None
        )



if __name__ == "__main__":

    from common.utils.utils_test import test_handler
    
    # Test full featured handler
    request = SectionListForm(
        user_id=1,
        org_id=1,
        deliverable_id=3
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Full handler result:", result)