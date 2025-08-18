import logging
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select, and_, desc, func

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.sections import SectionList
from common.sqlalchemy_models.protocol.approval import SectionContentVersion
from common.sqlalchemy_models.protocol.enum import ContentVersionStatus

logger = logging.getLogger(__name__)


class GetCurrentContentForm(BaseModel):
    """Get current content details for a section"""
    user_id      : int = Field(..., description="User ID of the requester")
    org_id      : int = Field(..., description="Organization ID")
    protocol_id : int = Field(..., description="Protocol ID")
    section_id  : int = Field(..., description="Section ID")

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 1,
                "org_id": 1,
                "protocol_id": 4,
                "section_id": 1
            }
        }
    }


class CurrentContentResponse(BaseModel):
    """Response model for current content details"""
    id: int
    section_id: int
    protocol_id: int
    version_number: float
    version_name: Optional[str] = None
    content: str
    is_current: bool
    status: str
    is_locked: bool
    locked_by: Optional[int] = None
    created_at: Optional[str] = None  # Made optional in case timestamps aren't available
    updated_at: Optional[str] = None  # Made optional in case timestamps aren't available


async def _validate_protocol_section(db: DBSession, org_id: int, protocol_id: int, section_id: int):
    """Validate that protocol and section exist and belong to organization"""
    protocol_query = select(MyProtocol).where(
        MyProtocol.id == protocol_id,
        MyProtocol.org_id == org_id
    )
    protocol_result = await db.execute(protocol_query)
    protocol = protocol_result.scalar_one_or_none()
    
    if not protocol:
        return None, None, "Protocol not found or access denied"
    
    section_query = select(SectionList).where(
        SectionList.id == section_id,
        SectionList.protocol_id == protocol_id
    )
    section_result = await db.execute(section_query)
    section = section_result.scalar_one_or_none()
    
    if not section:
        return protocol, None, "Protocol section not found or access denied"
    
    return protocol, section, None


async def handler(form: GetCurrentContentForm, db: DBSession):
    try:
        # Validate protocol and section
        protocol, section, error = await _validate_protocol_section(
            db, form.org_id, form.protocol_id, form.section_id
        )
        if error:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=error,
                data=None
            )

        # Get current and latest version (is_current = True)
        current_version_query = select(SectionContentVersion).where(
            and_(
                SectionContentVersion.section_id == form.section_id,
                SectionContentVersion.is_current == True
            )
        ).order_by(desc(SectionContentVersion.version_number)).limit(1)

        current_version_result = await db.execute(current_version_query)
        current_version = current_version_result.scalar_one_or_none()

        if not current_version:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="No current content version found for this section",
                data=None
            )

        # Handle optional timestamp fields
        created_at_str = None
        updated_at_str = None
        
        if hasattr(current_version, 'created_at') and current_version.created_at:
            created_at_str = current_version.created_at.isoformat()
        if hasattr(current_version, 'updated_at') and current_version.updated_at:
            updated_at_str = current_version.updated_at.isoformat()

        # Prepare response
        response = CurrentContentResponse(
            id=current_version.id,
            section_id=current_version.section_id,
            protocol_id=form.protocol_id,
            version_number=current_version.version_number,
            version_name=current_version.version_name,
            content=current_version.content,
            is_current=current_version.is_current,
            status=current_version.status.value,
            is_locked=current_version.is_locked,
            locked_by=current_version.locked_by,
            created_at=created_at_str,
            updated_at=updated_at_str
        )

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Current content retrieved successfully",
            data=response.model_dump()
        )
    
    except Exception as e:
        logger.error(f"Error retrieving current content: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving current content: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    content_request = GetCurrentContentForm(
        user_id=1,
        org_id=1,
        protocol_id=2,
        section_id=10
    )
    
    result = test_handler(handler, content_request, stage='dev')
    print("Current content result:", result)