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


class EditSectionCommentForm(BaseModel):
    """Request model for editing an existing section content comment"""
    org_id              : int = Field(..., description="Organization ID")
    protocol_id         : int = Field(..., description="Protocol ID")
    section_id          : int = Field(..., description="Section ID")
    content_version_id  : int = Field(..., description="Content version ID to comment on")
    user_id             : int = Field(..., description="User ID")
    comment_id          : int = Field(..., description="Comment ID to edit")
    comment_text        : Optional[str] = Field(None, description="Updated comment text")
    comment_type        : Optional[str] = Field(None, description="Updated comment type")
    content_reference   : Optional[Dict[str, Any]] = Field(None, description="Updated content position reference")
    is_resolved         : Optional[bool] = Field(None, description="Whether comment is resolved")
    resolution_note     : Optional[str] = Field(None, description="Resolution note if marking as resolved")
    resolved_by         : Optional[int] = Field(None, description="User ID who resolved the comment")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "protocol_id": 789,
                "section_id": 101,
                "content_version_id": 15,
                "user_id": 42,
                "comment_id": 123,
                "comment_text": "Updated: This section needs more detail on the primary endpoint measurement and statistical analysis.",
                "comment_type": "required_change",
                "content_reference": {
                    "start_pos": 150,
                    "end_pos": 250,
                    "text": "primary endpoint measurement"
                },
                "is_resolved": False
            }
        }
    }


async def handler(form: EditSectionCommentForm, db: DBSession):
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

        # Find the comment and verify access through protocol ownership
        comment_query = select(SectionContentComment).where(
            SectionContentComment.id == form.comment_id,
            SectionContentComment.content_version_id == form.content_version_id,
            SectionContentComment.commenter_id == form.user_id,
        )
        
        comment_result = await db.execute(comment_query)
        comment = comment_result.scalar_one_or_none()
        
        if not comment:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Comment not found or access denied",
                data=None
            )
        
        # Ensure comment_type is properly converted to enum object
        if form.comment_type is not None:
            if isinstance(form.comment_type, str):
                try:
                    comment_type_enum = CommentType(form.comment_type)
                except ValueError:
                    raise Exception(f"Invalid comment type: {form.comment_type}")
            else:
                comment_type_enum = form.comment_type

            # update comment_type
            comment.comment_type = comment_type_enum


        # Update fields only if provided (partial update)
        if form.comment_text is not None:
            comment.comment_text = form.comment_text
        
        if form.content_reference is not None:
            comment.content_reference = form.content_reference
        
        if form.is_resolved is not None:
            comment.is_resolved = form.is_resolved
        
        if form.resolution_note is not None:
            comment.resolution_note = form.resolution_note
        
        if form.resolved_by is not None:
            comment.resolved_by = form.resolved_by
        
        # Commit changes
        await db.commit()
        
        # Refresh to get updated data
        await db.refresh(comment)
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Comment updated successfully.",
            data={
                "comment_id": comment.id,
                "content_version_id": comment.content_version_id,
                "commenter_id": comment.commenter_id,
                "comment_text": comment.comment_text,
                "comment_type": comment.comment_type.value,
                "content_reference": comment.content_reference,
                "is_resolved": comment.is_resolved,
                "resolution_note": comment.resolution_note,
                "resolved_by": comment.resolved_by,
                "updated_at": comment.updated_at.isoformat() if hasattr(comment, 'updated_at') else None
            }
        )
        
    except Exception as e:
        logger.error(f"Error editing section comment: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error editing section comment: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test edit existing comment
    # request = EditSectionCommentForm(
    #     org_id=1,
    #     protocol_id=4,
    #     section_id=1,
    #     content_version_id=1,
    #     user_id=9,
    #     comment_id=1,
    #     comment_text="Updated: This section needs more detail on the primary endpoint measurement methodology and statistical analysis plan.",
    #     comment_type="required_change",
    #     # content_reference={
    #     #     "start_pos": 150,
    #     #     "end_pos": 250,
    #     #     "text": "primary endpoint measurement"
    #     # },
    #     # is_resolved=False
    # )
    
    # result = test_handler(handler, request, stage='dev')
    # print("Edit comment result:", result)
    
    # Test resolving a comment
    resolve_request = EditSectionCommentForm(
        org_id=1,
        protocol_id=4,
        section_id=1,
        content_version_id=1,
        user_id=9,
        comment_id=1,
        is_resolved=True,
        resolution_note="Addressed in version 3 - added detailed methodology section",
        resolved_by=8
    )
    
    result = test_handler(handler, resolve_request, stage='dev')
    print("Resolve comment result:", result)