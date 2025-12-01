import logging
from typing import Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, and_
from datetime import datetime, timezone

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables
from common.sqlalchemy_models.my_trials._general.sections import SectionList
from common.sqlalchemy_models.my_trials._general.approval import SectionContentComment
from common.sqlalchemy_models.my_trials._general.enum import CommentType

from my_trials.approval.comments.section_comment_helpers import soft_delete_comment_and_replies


logger = logging.getLogger(__name__)


# Request Model
class DeleteSectionFeedbackForm(BaseModel):
    """Get all feedbacks for a protocol section across all conversations"""
    deliverable_id  : Optional[int] = Field(None, description="Deliverable ID")
    section_id      : Optional[int] = Field(None, description="Section ID")
    feedback_id     : Optional[int] = Field(None, description="Feedback(comment) ID")

    org_id          : Optional[int] = Field(None, description="Organization ID")
    user_id         : Optional[int] = Field(None, description="User ID for context")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "deliverable_id": 2,
                "section_id": 10,
            }
        }
    }


async def _validate_deliverable_section(db: DBSession, org_id: int, deliverable_id: int, section_id: int):
    """Validate that deliverable and section exist and belong to organization"""
    deliverable_query = select(MyTrialsDeliverables).where(
        MyTrialsDeliverables.id == deliverable_id,
        MyTrialsDeliverables.org_id == org_id
    )
    deliverable_result = await db.execute(deliverable_query)
    deliverable = deliverable_result.scalar_one_or_none()
    
    if not deliverable:
        return None, None, "Deliverable not found or access denied"
    
    section_query = select(SectionList).where(
        SectionList.id == section_id,
        SectionList.deliverable_id == deliverable_id
    )
    section_result = await db.execute(section_query)
    section = section_result.scalar_one_or_none()
    
    if not section:
        return deliverable, None, "Section not found or access denied"
    
    return deliverable, section, None


# Main handler function
async def handler(form: DeleteSectionFeedbackForm, db: DBSession):
    """Get all feedbacks for a protocol section across all conversations"""
    try:
        # Validate protocol and section
        protocol, section, error = await _validate_deliverable_section(
            db, form.org_id, form.deliverable_id, form.section_id
        )
        if error:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=error,
                data=None
            )

        # Build query for feedbacks only across all content versions for this section
        query = select(
            SectionContentComment,
        ).where(
            and_(
                SectionContentComment.id == form.feedback_id,
                SectionContentComment.comment_type == CommentType.FEEDBACK  # Only feedback, not comments
            )
        )

        # Execute query
        result = await db.execute(query)
        feedback = result.scalar_one_or_none()

        if not feedback:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="No feedbacks found for the specified section"
            )
        
        if feedback.commenter_id != form.user_id:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="You are not the author of the feedback."
            )
        
        deleted_count = 0
        is_root_comment = feedback.depth_level == 0
        
        # Automatically determine deletion strategy based on feedback type
        if is_root_comment:
            # For root feedbacks: Delete entire thread (feedback and all replies)
            deleted_count = await soft_delete_comment_and_replies(db, feedback, form.user_id)
            message = f"Root feedback and thread deleted successfully. {deleted_count} feedbacks deleted."
            
        else:
            # For reply feedbacks: Delete single feedback only
            # Check for replies to this feedback
            replies_query = select(SectionContentComment).where(
                SectionContentComment.parent_comment_id == feedback.id,
                SectionContentComment.is_deleted == False
            )
            replies_result = await db.execute(replies_query)
            has_replies = replies_result.first() is not None

            # Soft delete the feedback
            feedback.is_deleted = True
            feedback.deleted_by = form.user_id
            feedback.deleted_at = datetime.now(timezone.utc)
            feedback.comment_text = "[Comment deleted]"
            deleted_count = 1

            # Update parent's reply count
            if feedback.parent_comment_id:
                parent_query = select(SectionContentComment).where(
                    SectionContentComment.id == feedback.parent_comment_id
                )
                parent_result = await db.execute(parent_query)
                parent_comment = parent_result.scalar_one_or_none()
                
                if parent_comment:
                    parent_comment.reply_count = max(0, parent_comment.reply_count - 1)

            if has_replies:
                message = "Reply feedback deleted successfully. Sub-replies are preserved in the thread."
            else:
                message = "Reply feedback deleted successfully."

        # Commit changes
        await db.commit()
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=message,
            data={
                "deleted_count": deleted_count,
                "deletion_info": {
                    "deleted_by": form.user_id,
                    "deleted_at": datetime.now(timezone.utc).isoformat(),
                    "is_root_comment": is_root_comment,
                    "deletion_type": "thread_deletion" if is_root_comment else "single_comment",
                    "anchor_status_updated": True
                }
            }
        )

    except Exception as e:
        logger.error(f"Error retrieving section feedbacks: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving section feedbacks: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    feedbacks_request = DeleteSectionFeedbackForm(
        org_id=1,
        user_id=47,
        deliverable_id=6,
        section_id=8,
        feedback_id=28
    )

    result = test_handler(handler, feedbacks_request, stage='dev')
    print("Section feedbacks result:", result)
