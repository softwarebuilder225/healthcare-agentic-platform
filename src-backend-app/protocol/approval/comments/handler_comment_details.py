import logging
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select, and_, desc
from datetime import datetime, timezone

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.sections import ProtocolSections
from common.sqlalchemy_models.protocol.approval import (
    SectionContentVersion, 
    SectionContentComment
)
from common.sqlalchemy_models.protocol.enum import (
    CommentType
)

logger = logging.getLogger(__name__)


# Request Model
class GetContentCommentsForm(BaseModel):
    """Get comments for a content version"""
    org_id              : int = Field(..., description="Organization ID")
    protocol_id         : int = Field(..., description="Protocol ID")
    section_id          : int = Field(..., description="Section ID")
    content_version_id  : int = Field(..., description="Content version ID")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "protocol_id": 4,
                "section_id": 1,
                "content_version_id": 1
            }
        }
    }


# Response Models
class ContentCommentEntry(BaseModel):
    """Single content comment entry model"""
    id: int
    content_version_id: int
    commenter_id: int
    commenter_name: str
    commenter_email: Optional[str] = None
    comment_text: str
    comment_type: str
    comment_type_display: str
    content_reference: Optional[Dict[str, Any]] = None
    is_resolved: bool
    resolution_note: Optional[str] = None
    resolved_by: Optional[int] = None
    resolved_by_name: Optional[str] = None
    resolved_by_email: Optional[str] = None
    timestamp: str
    formatted_timestamp: str


class ContentCommentsResponse(BaseModel):
    """Response model for content version comments"""
    content_version_id: int
    section_id: int
    total_comments: int
    resolved_comments: int
    pending_comments: int
    comments: List[ContentCommentEntry]


async def _validate_protocol_section_content(db: DBSession, org_id: int, protocol_id: int, section_id: int, content_version_id: int):
    """Validate that protocol, section, and content version exist and belong to organization"""
    protocol_query = select(MyProtocol).where(
        MyProtocol.id == protocol_id,
        MyProtocol.org_id == org_id
    )
    protocol_result = await db.execute(protocol_query)
    protocol = protocol_result.scalar_one_or_none()
    
    if not protocol:
        return None, None, None, "Protocol not found or access denied"
    
    section_query = select(ProtocolSections).where(
        ProtocolSections.id == section_id,
        ProtocolSections.protocol_id == protocol_id
    )
    section_result = await db.execute(section_query)
    section = section_result.scalar_one_or_none()
    
    if not section:
        return protocol, None, None, "Protocol section not found or access denied"
    
    content_version_query = select(SectionContentVersion).where(
        SectionContentVersion.id == content_version_id,
        SectionContentVersion.section_id == section_id
    )
    content_version_result = await db.execute(content_version_query)
    content_version = content_version_result.scalar_one_or_none()
    
    if not content_version:
        return protocol, section, None, "Content version not found or access denied"
    
    return protocol, section, content_version, None


async def _get_user_details(db: DBSession, user_ids: List[int]) -> Dict[int, Dict[str, Any]]:
    """
    Get user details for the given user IDs
    Note: This is a placeholder - replace with your actual user table query
    """
    # TODO: Replace this with actual user table query
    # Example:
    # query = select(User.id, User.name, User.email).where(User.id.in_(user_ids))
    # result = await db.execute(query)
    # users = result.all()
    # return {user.id: {"name": user.name, "email": user.email} for user in users}
    
    # Placeholder return
    return {user_id: {"name": f"User {user_id}", "email": f"user{user_id}@example.com"} for user_id in user_ids}


def _format_timestamp(timestamp: datetime) -> str:
    """Format timestamp for display"""
    if not timestamp:
        return None
    
    # Format as "10 Jun, 2025"
    return timestamp.strftime("%d %b, %Y")

# Main handler function
async def handler(form: GetContentCommentsForm, db: DBSession):
    """Get all comments for a content version"""
    try:
        # Validate protocol, section, and content version
        protocol, section, content_version, error = await _validate_protocol_section_content(
            db, form.org_id, form.protocol_id, form.section_id, form.content_version_id
        )
        if error:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=error,
                data=None
            )

        # Query all comments for the content version
        query = select(
            SectionContentComment.id,
            SectionContentComment.content_version_id,
            SectionContentComment.commenter_id,
            SectionContentComment.comment_text,
            SectionContentComment.comment_type,
            SectionContentComment.content_reference,
            SectionContentComment.is_resolved,
            SectionContentComment.resolution_note,
            SectionContentComment.resolved_by,
            SectionContentComment.created_at
        ).where(
            SectionContentComment.content_version_id == form.content_version_id
        ).order_by(desc(SectionContentComment.created_at))

        # Execute query
        result = await db.execute(query)
        comment_rows = result.all()

        if not comment_rows:
            response = ContentCommentsResponse(
                content_version_id=form.content_version_id,
                section_id=form.section_id,
                total_comments=0,
                resolved_comments=0,
                pending_comments=0,
                comments=[]
            )
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="No comments found for the specified content version",
                data=response.model_dump()
            )

        # Get unique user IDs (commenters and resolvers)
        commenter_ids = list(set([row.commenter_id for row in comment_rows if row.commenter_id]))
        resolver_ids = list(set([row.resolved_by for row in comment_rows if row.resolved_by]))
        all_user_ids = list(set(commenter_ids + resolver_ids))
        
        user_details = await _get_user_details(db, all_user_ids)

        # Build comment entries
        comments = []
        resolved_count = 0
        pending_count = 0
        
        for row in comment_rows:
            # Get commenter info
            commenter_info = user_details.get(row.commenter_id, {
                "name": f"Unknown User ({row.commenter_id})",
                "email": None
            })

            # Get resolver info if comment is resolved
            resolved_by_name = None
            resolved_by_email = None
            if row.resolved_by:
                resolver_info = user_details.get(row.resolved_by, {
                    "name": f"Unknown User ({row.resolved_by})",
                    "email": None
                })
                resolved_by_name = resolver_info["name"]
                resolved_by_email = resolver_info["email"]

            # Count resolved vs pending
            if row.is_resolved:
                resolved_count += 1
            else:
                pending_count += 1

            comment_entry = ContentCommentEntry(
                id=row.id,
                content_version_id=row.content_version_id,
                commenter_id=row.commenter_id,
                commenter_name=commenter_info["name"],
                commenter_email=commenter_info["email"],
                comment_text=row.comment_text,
                comment_type=row.comment_type.value,
                content_reference=row.content_reference,
                is_resolved=row.is_resolved,
                resolution_note=row.resolution_note,
                resolved_by=row.resolved_by,
                resolved_by_name=resolved_by_name,
                resolved_by_email=resolved_by_email,
                timestamp=row.created_at.isoformat() if row.created_at else None,
                formatted_timestamp=_format_timestamp(row.created_at) if row.created_at else None
            )
            
            comments.append(comment_entry)

        # Create response
        response = ContentCommentsResponse(
            content_version_id=form.content_version_id,
            section_id=form.section_id,
            total_comments=len(comments),
            resolved_comments=resolved_count,
            pending_comments=pending_count,
            comments=comments
        )

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(comments)} comments for content version",
            data=response.model_dump()
        )

    except Exception as e:
        logger.error(f"Error retrieving content comments: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving content comments: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test: Get all comments for a content version
    print("=== Test: Get All Comments for Content Version ===")
    comments_request = GetContentCommentsForm(
        org_id=1,
        protocol_id=4,
        section_id=1,
        content_version_id=1
    )
    result = test_handler(handler, comments_request, stage='dev')
    print("Comments result:", result)