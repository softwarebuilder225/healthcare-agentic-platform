import logging
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables
from common.sqlalchemy_models.my_trials._general.sections import SectionList
from common.sqlalchemy_models.my_trials._general.approval import SectionContentComment, SectionContentVersion, SectionCommentAnchor
from common.sqlalchemy_models.my_trials._general.enum import CommentType

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class AddSectionCommentForm(BaseModel):
    """Request model for adding a new root-level section content comment"""
    deliverable_id      : int = Field(..., description="Deliverable ID")
    section_id          : int = Field(..., description="Section ID")
    content_version_id  : int = Field(..., description="Content version ID to comment on")
    comment_text        : str = Field(..., description="Comment text content")
    comment_type        : str = Field(default="comment", description="Type of comment: 'comment' for inline, 'feedback' for general")
    content_reference   : Optional[Dict[str, Any]] = Field(None, description="Reference to specific content position for inline comments")
    
    org_id              : Optional[int] = Field(None, description="Organization ID")
    user_id             : Optional[int] = Field(None, description="ID of user making the comment")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "deliverable_id": 789,
                "section_id": 101,
                "content_version_id": 15,
                "user_id": 42,
                "comment_text": "This section needs more detail on the primary endpoint measurement.",
                "comment_type": "comment",
                "content_reference": {
                    "start_pos": 150,
                    "end_pos": 200,
                    "highlighted_text": "primary endpoint"
                }
            }
        }
    }


async def handler(form: AddSectionCommentForm, db: DBSession):
    try:
        # Validate comment_type enum
        if isinstance(form.comment_type, str):
            try:
                comment_type_enum = CommentType(form.comment_type)
            except ValueError:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Invalid comment_type. Must be one of: {[e.value for e in CommentType]}",
                    data=None
                )
        else:
            comment_type_enum = form.comment_type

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
        
        # Verify the section exists and belongs to the deliverable
        section_query = select(SectionList).where(
            SectionList.id == form.section_id,
            SectionList.deliverable_id == form.deliverable_id
        )
        
        section_result = await db.execute(section_query)
        section = section_result.scalar_one_or_none()
        
        if not section:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Section not found or access denied",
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

        # Validate content_reference for inline comments
        if comment_type_enum == CommentType.COMMENT and form.content_reference:
            required_fields = ['start_pos', 'end_pos', 'highlighted_text']
            missing_fields = [field for field in required_fields if field not in form.content_reference]
            if missing_fields:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Missing required fields in content_reference for inline comments: {missing_fields}",
                    data=None
                )

        # Create new ROOT comment with threading support
        new_comment = SectionContentComment(
            commenter_id=form.user_id,
            comment_text=form.comment_text,
            comment_type=comment_type_enum,  # Use enum instead of string
            
            # Threading fields for ROOT comment
            parent_comment_id=None,      # Root comment has no parent
            root_comment_id=None,        # Will be set to self after flush
            depth_level=0,               # Root comment is at depth 0
            thread_position=0,           # First position in thread
            reply_count=0,               # New comment has no replies yet
            
            # Status fields
            is_resolved=False,           # New comments start as unresolved
            resolution_note=None,
            resolved_by=None,
            resolved_at=None,
            
            # Engagement/Edit tracking fields
            is_edited=False,             # Not edited initially
            edited_by=None,              # No editor initially
            edited_at=None,
            
            # Soft delete fields
            is_deleted=False,            # Not deleted
            deleted_by=None,
            deleted_at=None,
            
            # Metadata for future extensibility
            additional_metadata={}       # Empty metadata initially
        )
        
        db.add(new_comment)
        await db.flush()  # Flush to get the ID
        
        # Set root_comment_id to self for root comments
        new_comment.root_comment_id = new_comment.id
        
        # Create anchor entry to link comment to content version
        if comment_type_enum == CommentType.COMMENT and form.content_reference:
            # Inline comment with position data
            new_anchor = SectionCommentAnchor(
                comment_id=new_comment.id,
                content_version_id=form.content_version_id,
                absolute_start=form.content_reference['start_pos'],
                absolute_end=form.content_reference['end_pos'],
                highlighted_text=form.content_reference['highlighted_text'],
                content_reference=form.content_reference,
                status='active',
                confidence_score=1.0
            )
        else:
            # General feedback without position data
            new_anchor = SectionCommentAnchor(
                comment_id=new_comment.id,
                content_version_id=form.content_version_id,
                absolute_start=None,  # No specific position
                absolute_end=None,    # No specific position
                highlighted_text=None,  # No highlighted text
                content_reference=form.content_reference or {},
                status='general',
                confidence_score=None
            )
        
        db.add(new_anchor)
        
        # Commit changes
        await db.commit()
        
        # Refresh to get all updated data
        await db.refresh(new_comment)
        await db.refresh(new_anchor)
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"{comment_type_enum.value.title()} added successfully.",
            data={
                "comment_id": new_comment.id,
                "comment_type": new_comment.comment_type.value,
                "content_version_id": new_anchor.content_version_id,
                "parent_comment_id": new_comment.parent_comment_id,
                "root_comment_id": new_comment.root_comment_id,
                "depth_level": new_comment.depth_level,
                "thread_position": new_comment.thread_position,
                "commenter_id": new_comment.commenter_id,
                "comment_text": new_comment.comment_text,
                "reply_count": new_comment.reply_count,
                "is_resolved": new_comment.is_resolved,
                "resolution_note": new_comment.resolution_note,
                "resolved_by": new_comment.resolved_by,
                "resolved_at": new_comment.resolved_at.isoformat() if new_comment.resolved_at else None,
                "is_edited": new_comment.is_edited,
                "edited_by": new_comment.edited_by,
                "edited_at": new_comment.edited_at.isoformat() if new_comment.edited_at else None,
                "is_deleted": new_comment.is_deleted,
                "anchor_data": {
                    "anchor_id": new_anchor.id,
                    "absolute_start": new_anchor.absolute_start,
                    "absolute_end": new_anchor.absolute_end,
                    "highlighted_text": new_anchor.highlighted_text,
                    "status": new_anchor.status,
                    "confidence_score": new_anchor.confidence_score
                },
                "created_at": new_comment.created_at.isoformat() if hasattr(new_comment, 'created_at') and new_comment.created_at else None,
                "updated_at": new_comment.updated_at.isoformat() if hasattr(new_comment, 'updated_at') and new_comment.updated_at else None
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
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test add new inline comment
    # inline_request = AddSectionCommentForm(
    #     org_id=1,
    #     deliverable_id=1,
    #     section_id=1,
    #     content_version_id=2,
    #     user_id=5,
    #     comment_text="This section needs more detail on the primary endpoint measurement methodology.",
    #     comment_type="comment",
    #     content_reference={
    #         "start_pos": 1,
    #         "end_pos": 5,
    #         "highlighted_text": "primary endpoint"
    #     }
    # )

    # print("Testing inline comment:")
    # result1 = test_handler(handler, inline_request, stage='dev')
    # print("Inline comment result:", result1)
    
    
    # Test add general feedback
    feedback_request = AddSectionCommentForm(
        org_id=1,
        deliverable_id=1,
        section_id=1,
        content_version_id=2,
        user_id=5,
        comment_text="Overall methodology looks good but needs some refinement.",
        comment_type="feedback"
    )
    
    print("\nTesting feedback comment:")
    result2 = test_handler(handler, feedback_request, stage='dev')
    print("Feedback comment result:", result2)