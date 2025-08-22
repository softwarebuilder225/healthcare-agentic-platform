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


class GetContentForm(BaseModel):
    """Get content details for a section - either specific version or current"""
    protocol_id         : int = Field(..., description="Protocol ID")
    section_id          : int = Field(..., description="Section ID")

    user_id             : Optional[int] = Field(None, description="User ID of the requester")
    org_id              : Optional[int] = Field(None, description="Organization ID")
    content_version_id  : Optional[int] = Field(None, description="Optional: Specific content version ID to retrieve. If not provided, returns current version.")

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "description": "Get current content",
                    "value": {
                        "user_id": 1,
                        "org_id": 1,
                        "protocol_id": 4,
                        "section_id": 1
                    }
                },
                {
                    "description": "Get specific content version",
                    "value": {
                        "user_id": 1,
                        "org_id": 1,
                        "protocol_id": 4,
                        "section_id": 1,
                        "content_version_id": 5
                    }
                }
            ]
        }
    }


class ContentResponse(BaseModel):
    """Response model for content details"""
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
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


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


async def _get_specific_content_version(db: DBSession, content_version_id: int, section_id: int):
    """Get a specific content version by ID and validate it belongs to the section"""
    version_query = select(SectionContentVersion).where(
        and_(
            SectionContentVersion.id == content_version_id,
            SectionContentVersion.section_id == section_id
        )
    )
    version_result = await db.execute(version_query)
    version = version_result.scalar_one_or_none()
    
    if not version:
        return None, "Content version not found or does not belong to this section"
    
    return version, None


async def _get_current_content_version(db: DBSession, section_id: int):
    """Get the current content version for a section"""
    current_version_query = select(SectionContentVersion).where(
        and_(
            SectionContentVersion.section_id == section_id,
            SectionContentVersion.is_current == True
        )
    ).order_by(desc(SectionContentVersion.version_number)).limit(1)

    current_version_result = await db.execute(current_version_query)
    current_version = current_version_result.scalar_one_or_none()

    if not current_version:
        return None, "No current content version found for this section"
    
    return current_version, None


def _format_content_response(content_version: SectionContentVersion, protocol_id: int) -> ContentResponse:
    """Format content version data into response model"""
    # Handle optional timestamp fields
    created_at_str = None
    updated_at_str = None
    
    if hasattr(content_version, 'created_at') and content_version.created_at:
        created_at_str = content_version.created_at.isoformat()
    if hasattr(content_version, 'updated_at') and content_version.updated_at:
        updated_at_str = content_version.updated_at.isoformat()

    return ContentResponse(
        id=content_version.id,
        section_id=content_version.section_id,
        protocol_id=protocol_id,
        version_number=content_version.version_number,
        version_name=content_version.version_name,
        content=content_version.content,
        is_current=content_version.is_current,
        status=content_version.status.value,
        is_locked=content_version.is_locked,
        locked_by=content_version.locked_by,
        created_at=created_at_str,
        updated_at=updated_at_str
    )


async def handler(form: GetContentForm, db: DBSession):
    """
    Get content details for a section
    - If content_version_id is provided: retrieve that specific version
    - If content_version_id is not provided: retrieve the current version
    """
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

        # Determine which content version to retrieve
        if form.content_version_id:
            # Get specific content version
            logger.info(f"Retrieving specific content version {form.content_version_id} for section {form.section_id}")
            
            content_version, error = await _get_specific_content_version(
                db, form.content_version_id, form.section_id
            )
            if error:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=error,
                    data=None
                )
            
            response = _format_content_response(content_version, form.protocol_id)
            message = f"Content version {form.content_version_id} retrieved successfully"
            
        else:
            # Get current content version
            logger.info(f"Retrieving current content version for section {form.section_id}")
            
            content_version, error = await _get_current_content_version(db, form.section_id)
            if error:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=error,
                    data=None
                )
            
            response = _format_content_response(content_version, form.protocol_id)
            message = "Current content retrieved successfully"

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data=response.model_dump()
        )
    
    except Exception as e:
        logger.error(f"Error retrieving content: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving content: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test 1: Get current content
    # print("=== Test 1: Get Current Content ===")
    # current_content_request = GetContentForm(
    #     user_id=1,
    #     org_id=1,
    #     protocol_id=2,
    #     section_id=10
    # )
    # result = test_handler(handler, current_content_request, stage='dev')
    # print("Current content result:", result)
    
    # Test 2: Get specific content version
    print("\n=== Test 2: Get Specific Content Version ===")
    specific_content_request = GetContentForm(
        user_id=1,
        org_id=1,
        protocol_id=2,
        section_id=10,
        content_version_id=6
    )
    result = test_handler(handler, specific_content_request, stage='dev')
    print("Specific content result:", result)