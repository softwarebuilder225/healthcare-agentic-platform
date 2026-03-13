import logging
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.workflow import StageContentComment, StageContent, StageContentAssociation, StageContentCommentAnchor
from common.sqlalchemy_models.my_trials._main.enum import CommentType, AccessLevel
from common.permissions.permission_checker import PermissionChecker

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class AddSectionCommentForm(BaseModel):
    """Request model for adding a new root-level section content comment"""
    section_id          : int = Field(..., description="Section ID")
    stage_id            : int = Field(..., description="Stage ID")
    trial_id            : int = Field(..., description="Trial ID")
    association_id      : int = Field(..., description="Association ID (StageContentAssociation) for this comment")
    comment_text        : str = Field(..., description="Comment text content")
    comment_type        : CommentType = Field(default=CommentType.COMMENT, description="Type of comment: 'comment' for inline, 'feedback' for general")
    content_reference   : Optional[Dict[str, Any]] = Field(None, description="Reference to specific content position for inline comments")
    
    org_id              : Optional[int] = Field(None, description="Organization ID")
    user_id             : Optional[int] = Field(None, description="ID of user making the comment")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "section_id": 101,
                "association_id": 15,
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
        comment_type_enum = form.comment_type

        # Check permission using trial_id passed from the route
        checker = PermissionChecker(db)
        has_access, _ = await checker.check_stage_access(
            user_id=form.user_id,
            org_id=form.org_id,
            trial_id=form.trial_id,
            section_id=form.section_id,
            stage_id=form.stage_id,
            required_level=AccessLevel.VIEW
        )
        if not has_access:
            return StandardResponse(status=ResponseStatus.ERROR, message="Access denied to this stage", data=None)

        # Verify the association belongs to this stage
        association_result = await db.execute(
            select(StageContentAssociation).where(
                StageContentAssociation.id == form.association_id,
                StageContentAssociation.stage_id == form.stage_id
            )
        )
        association = association_result.scalar_one_or_none()
        if not association:
            return StandardResponse(status=ResponseStatus.ERROR, message="Association not found for this stage", data=None)

        # Validate content_reference for inline comments
        if comment_type_enum == CommentType.COMMENT:
            if not form.content_reference:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message="content_reference is required for inline comments",
                    data=None
                )
            required_fields = ['start_pos', 'end_pos', 'highlighted_text']
            missing_fields = [field for field in required_fields if field not in form.content_reference]
            if missing_fields:
                return StandardResponse(
                    status=ResponseStatus.ERROR,
                    message=f"Missing required fields in content_reference for inline comments: {missing_fields}",
                    data=None
                )

        # Create new ROOT comment
        new_comment = StageContentComment(
            association_id=form.association_id,
            comment_text=form.comment_text,
            comment_type=comment_type_enum,
            created_by=form.user_id,
            updated_by=form.user_id
        )
        
        db.add(new_comment)
        await db.flush()  # Flush to get the ID
        
        # Set root_comment_id to self for root comments
        new_comment.root_comment_id = new_comment.id
        
        # Create anchor entry only for inline comments
        new_anchor = None
        if comment_type_enum == CommentType.COMMENT and form.content_reference:
            new_anchor = StageContentCommentAnchor(
                comment_id=new_comment.id,
                content_id=association.content_id,
                absolute_start=form.content_reference['start_pos'],
                absolute_end=form.content_reference['end_pos'],
                highlighted_text=form.content_reference['highlighted_text'],
                content_reference=form.content_reference,
                status='active',
                confidence_score=1.0
            )
            db.add(new_anchor)
        
        # Commit changes
        await db.commit()
        
        # Refresh to get all updated data
        await db.refresh(new_comment)
        if new_anchor:
            await db.refresh(new_anchor)
        
        response_data = {
            "comment_id": new_comment.id,
            "comment_type": new_comment.comment_type.value,
            "association_id": new_comment.association_id,
            "parent_comment_id": new_comment.parent_comment_id,
            "root_comment_id": new_comment.root_comment_id,
            "depth_level": new_comment.depth_level,
            "thread_position": new_comment.thread_position,
            "commenter_id": new_comment.created_by,
            "comment_text": new_comment.comment_text,
            "reply_count": new_comment.reply_count,
            "is_resolved": new_comment.is_resolved,
            "resolution_note": new_comment.resolution_note,
            "resolved_by": new_comment.resolved_by,
            "resolved_at": new_comment.resolved_at.isoformat() if new_comment.resolved_at else None,
            "is_edited": False,
            "edited_by": None,
            "edited_at": None,
            "is_deleted": new_comment.is_deleted,
            "created_at": new_comment.created_at.isoformat() if hasattr(new_comment, 'created_at') and new_comment.created_at else None,
            "updated_at": new_comment.updated_at.isoformat() if hasattr(new_comment, 'updated_at') and new_comment.updated_at else None
        }

        if comment_type_enum == CommentType.COMMENT and new_anchor:
            response_data["anchor_data"] = {
                "anchor_id": new_anchor.id,
                "content_id": new_anchor.content_id,
                "absolute_start": new_anchor.absolute_start,
                "absolute_end": new_anchor.absolute_end,
                "highlighted_text": new_anchor.highlighted_text,
                "status": new_anchor.status,
                "confidence_score": new_anchor.confidence_score
            }

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"{comment_type_enum.value.title()} added successfully.",
            data=response_data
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
    inline_request = AddSectionCommentForm(
        org_id=1,
        user_id=1,
        section_id=22,
        stage_id=2,
        trial_id=1,
        association_id=2,
        comment_text="This section needs more detail on the primary endpoint measurement methodology.",
        comment_type="comment",
        content_reference={
            "start_pos": 1,
            "end_pos": 5,
            "highlighted_text": "primary endpoint"
        }
    )

    print("Testing inline comment:")
    result1 = test_handler(handler, inline_request, stage='dev',db='t')
    print("Inline comment result:", result1)
    
    
    # Test add general feedback
    # feedback_request = AddSectionCommentForm(
    #     org_id=1,
    #     user_id=1,
    #     section_id=22,
    #     stage_id=2,
    #     trial_id=1,
    #     association_id=2,
    #     comment_text="Overall methodology looks good but needs some refinement.",
    #     comment_type="feedback"
    # )
    
    # print("\nTesting feedback comment:")
    # result2 = test_handler(handler, feedback_request, stage='dev', db='t')
    # print("Feedback comment result:", result2)