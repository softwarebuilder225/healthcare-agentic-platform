import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, func, and_, or_, desc, join
from sqlalchemy.orm import joinedload, selectinload

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus, PaginationRequest
from common.utils.pagination import get_pagination_dict
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.sections import (
    ProtocolSections, ProtocolSectionInfo
)
from common.sqlalchemy_models.protocol.enum import SectionType, SectionStatus

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class SectionListForm(BaseModel):
    """Request model for retrieving a list of protocol sections"""
    user_id         : int                           = Field(..., description="User ID")
    org_id          : int                           = Field(..., description="Organization ID")
    protocol_id     : int                           = Field(..., description="Protocol ID")
    section_type    : Optional[List[str]]           = Field(None, description="List of section types to filter by")
    status          : Optional[List[str]]           = Field(None, description="List of section statuses to filter by") 
    tags            : Optional[List[str]]           = Field(None, description="List of tags to filter by")
    notes           : Optional[str]                 = Field(None, description="Search notes field")
    pagination      : PaginationRequest             = Field(default_factory=PaginationRequest, description="Pagination parameters")
    
    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 123,
                "org_id": 456,
                "protocol_id": 789,
                "section_type": ["objectives_endpoints", "study_design"],
                "status": ["not_started", "in_review"],
                "tags": ["oncology"],
                "notes": "primary endpoint",
                "pagination": {
                    "page": 0,
                    "limit": 20,
                    "sort_by": "section_number",
                    "sort_dir": "asc"
                }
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
    
    # Optional section info summary
    has_additional_info: bool = False
    info_count: int = 0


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
        
        # Build base query for sections
        query = select(ProtocolSections).where(
            ProtocolSections.protocol_id == form.protocol_id
        )
        
        # Apply additional filters
        filters = []
        
        # Section type filter
        if form.section_type:
            try:
                section_type_enums = [SectionType(st) for st in form.section_type]
                filters.append(ProtocolSections.section_type.in_(section_type_enums))
            except ValueError as e:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Invalid section type provided: {str(e)}",
                    data=None
                )
        
        # Status filter
        if form.status:
            try:
                status_enums = [SectionStatus(status) for status in form.status]
                filters.append(ProtocolSections.status.in_(status_enums))
            except ValueError as e:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Invalid status provided: {str(e)}",
                    data=None
                )
        
        # Tags filter (any tag matches) - case insensitive
        if form.tags:
            tag_conditions = []
            for tag in form.tags:
                # Use array_to_string and ILIKE for case-insensitive matching
                tag_conditions.append(
                    func.array_to_string(ProtocolSections.tags, ',').ilike(f'%{tag.lower()}%')
                )
            if tag_conditions:
                filters.append(or_(*tag_conditions))
        
        # Search query filter (search in notes and title)
        if form.notes:
            search_conditions = [
                ProtocolSections.notes.ilike(f"%{form.notes}%"),
                ProtocolSections.title.ilike(f"%{form.notes}%")
            ]
            filters.append(or_(*search_conditions))
        
        # Apply all filters
        if filters:
            query = query.where(and_(*filters))
        
        # Get total count for pagination
        count_query = select(func.count(ProtocolSections.id)).where(
            ProtocolSections.protocol_id == form.protocol_id
        )
        if filters:
            count_query = count_query.where(and_(*filters))
        
        total_result = await db.execute(count_query)
        total_sections = total_result.scalar() or 0
        
        # Apply sorting
        sort_by = form.pagination.sort_by
        sort_dir = form.pagination.sort_dir
        
        if sort_by == "section_number":
            sort_column = ProtocolSections.section_number
        elif sort_by == "title":
            sort_column = ProtocolSections.title
        elif sort_by == "section_type":
            sort_column = ProtocolSections.section_type
        elif sort_by == "status":
            sort_column = ProtocolSections.status
        elif sort_by == "created_at":
            sort_column = ProtocolSections.created_at
        elif sort_by == "updated_at":
            sort_column = ProtocolSections.updated_at
        else:
            sort_column = ProtocolSections.section_number  # Default sort by section number
        
        if sort_dir.lower() == "desc":
            sort_column = desc(sort_column)
        
        query = query.order_by(sort_column)
        
        # Apply pagination
        page = form.pagination.page
        limit = form.pagination.limit
        query = query.offset(page * limit).limit(limit)
        
        # Execute query
        result = await db.execute(query)
        sections = result.scalars().all()
        
        # Get section info counts for each section (optional enhancement)
        section_ids = [section.id for section in sections]
        info_counts = {}
        
        if section_ids:
            info_count_query = select(
                ProtocolSectionInfo.section_id,
                func.count(ProtocolSectionInfo.id).label('info_count')
            ).where(
                ProtocolSectionInfo.section_id.in_(section_ids)
            ).group_by(ProtocolSectionInfo.section_id)
            
            info_count_result = await db.execute(info_count_query)
            info_counts = {row.section_id: row.info_count for row in info_count_result}
        
        # Build response
        section_responses = []
        for section in sections:
            info_count = info_counts.get(section.id, 0)
            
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
                updated_at=section.updated_at.isoformat(),
                has_additional_info=info_count > 0,
                info_count=info_count
            )
            
            section_responses.append(section_item.model_dump())
        
        # Get pagination metadata
        pagination = get_pagination_dict(
            total_count=total_sections,
            page=page,
            limit=limit
        )
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Protocol sections retrieved successfully",
            data={
                "protocol_id": form.protocol_id,
                "protocol_title": protocol.protocol_version_name,
                "sections": section_responses,
                "pagination": pagination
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
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test full featured handler
    request = SectionListForm(
        user_id=1,
        org_id=1,
        protocol_id=4,
        section_type=["objectives_endpoints", "study_design"], # objectives_endpoints, study_design, eligibility_criteria,study_intervention, schedule_activities, statistical_considerations
        status=["not_started", "in_review"],
        pagination={
            "page": 0,
            "limit": 20,
            "sort_by": "section_number",
            "sort_dir": "asc"
        }
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Full handler result:", result)