import logging
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.sections import ProtocolSections
from common.sqlalchemy_models.protocol.approval import SectionContentComment, SectionContentVersion
from common.sqlalchemy_models.protocol.enum import CommentType

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class AddSectionCommentForm(BaseModel):
    """Request model for adding a new section content comment"""
    org_id              : int = Field(..., description="Organization ID")
    protocol_id         : int = Field(..., description="Protocol ID")
    section_id          : int = Field(..., description="Section ID")
    content_version_id  : int = Field(..., description="Content version ID to comment on")
    user_id             : int = Field(..., description="ID of user making the comment")
    comment_text        : str = Field(..., description="Comment text content")
    comment_type        : Optional[str] = Field("general", description="Type of comment")
    content_reference   : Optional[Dict[str, Any]] = Field(None, description="Reference to specific content position")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "protocol_id": 789,
                "section_id": 101,
                "content_version_id": 15,
                "user_id": 42,
                "comment_text": "This section needs more detail on the primary endpoint measurement.",
                "comment_type": "suggestion",
                "content_reference": {
                    "start_pos": 150,
                    "end_pos": 200,
                    "text": "primary endpoint"
                }
            }
        }
    }


async def handler(form: AddSectionCommentForm, db: DBSession):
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
        
        # Verify the protocol section exists and belongs to the protocol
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

        # Verify the content version exists and belongs to the section
        content_version_query = select(SectionContentVersion).where(
            SectionContentVersion.id == form.content_version_id,
            SectionContentVersion.section_id == form.section_id
        )
        
        content_version_result = await db.execute(content_version_query)
        content_version = content_version_result.scalar_one_or_none()
        
        if not content_version:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Content version not found or access denied",
                data=None
            )
        
        # Ensure comment_type is properly converted to enum object
        if isinstance(form.comment_type, str):
            try:
                comment_type_enum = CommentType(form.comment_type)
            except ValueError:
                raise Exception(f"Invalid comment type: {form.comment_type}")
        else:
            comment_type_enum = form.comment_type

        # Create new comment
        new_comment = SectionContentComment(
            content_version_id=form.content_version_id,
            commenter_id=form.user_id,
            comment_text=form.comment_text,
            comment_type=comment_type_enum,
            content_reference=form.content_reference,
            is_resolved=False,  # New comments start as unresolved
            resolution_note=None,
            resolved_by=None
        )
        
        db.add(new_comment)
        
        # Commit changes
        await db.commit()
        
        # Refresh to get the ID
        await db.refresh(new_comment)
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Comment added successfully.",
            data={
                "comment_id": new_comment.id,
                "content_version_id": new_comment.content_version_id,
                "commenter_id": new_comment.commenter_id,
                "comment_text": new_comment.comment_text,
                "comment_type": new_comment.comment_type.value,
                "content_reference": new_comment.content_reference,
                "is_resolved": new_comment.is_resolved,
                "created_at": new_comment.created_at.isoformat() if hasattr(new_comment, 'created_at') else None
            }
        )
        
    except Exception as e:
        logger.error(f"Error adding section comment: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error adding section comment: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test add new comment
    request = AddSectionCommentForm(
        org_id=1,
        protocol_id=4,
        section_id=1,
        content_version_id=1,
        user_id=9,
        comment_text="This section needs more detail on the primary endpoint measurement methodology.",
        comment_type="suggestion",
        # content_reference={
        #     "start_pos": 150,
        #     "end_pos": 200,
        #     "text": "primary endpoint"
        # }
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Add comment result:", result)