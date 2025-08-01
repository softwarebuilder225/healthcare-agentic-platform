import logging
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.sections import ProtocolSections
from common.sqlalchemy_models.protocol.approval import SectionContentComment, SectionContentVersion

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class DeleteSectionCommentForm(BaseModel):
    """Request model for deleting a section content comment"""
    org_id              : int = Field(..., description="Organization ID")
    protocol_id         : int = Field(..., description="Protocol ID")
    section_id          : int = Field(..., description="Section ID")
    content_version_id  : int = Field(..., description="Content version ID to comment on")
    user_id             : int = Field(..., description="User ID")
    comment_id          : int = Field(..., description="Comment ID to delete")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "protocol_id": 789,
                "comment_id": 123
            }
        }
    }


async def handler(form: DeleteSectionCommentForm, db: DBSession):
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

        # Find the comment and verify it belongs to the specific user, section, content version, and protocol
        comment_query = select(SectionContentComment).join(
            SectionContentVersion,
            SectionContentComment.content_version_id == SectionContentVersion.id
        ).join(
            ProtocolSections,
            SectionContentVersion.section_id == ProtocolSections.id
        ).where(
            SectionContentComment.id == form.comment_id,
            SectionContentComment.commenter_id == form.user_id,  # Verify comment belongs to user
            SectionContentComment.content_version_id == form.content_version_id,  # Verify content version
            SectionContentVersion.section_id == form.section_id,  # Verify section
            ProtocolSections.protocol_id == form.protocol_id  # Verify protocol
        )
        
        comment_result = await db.execute(comment_query)
        comment = comment_result.scalar_one_or_none()
        
        if not comment:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Comment not found or access denied. Verify the comment belongs to the specified user, section, and content version.",
                data=None
            )

        # Store comment details for response before deletion
        comment_details = {
            "comment_id": comment.id,
            "content_version_id": comment.content_version_id,
            "commenter_id": comment.commenter_id,
            "comment_text": comment.comment_text,
            "comment_type": comment.comment_type.value,
            "is_resolved": comment.is_resolved
        }

        # Delete the comment
        await db.delete(comment)
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Comment deleted successfully.",
            data=comment_details
        )
        
    except Exception as e:
        logger.error(f"Error deleting section comment: {str(e)}")
        await db.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error deleting section comment: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test delete single comment
    request = DeleteSectionCommentForm(
        org_id=1,
        protocol_id=4,
        section_id=1,
        content_version_id=1,
        user_id=9,
        comment_id=1
    )
    
    result = test_handler(handler, request, stage='dev')
    print("Delete comment result:", result)