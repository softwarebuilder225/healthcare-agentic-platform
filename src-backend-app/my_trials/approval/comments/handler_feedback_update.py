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


logger = logging.getLogger(__name__)

# Request Model

class UpdateSectionFeedbackForm(BaseModel):
    """Get all feedbacks for a protocol section across all conversations"""
    deliverable_id  : Optional[int] = Field(None, description="Deliverable ID")
    section_id      : Optional[int] = Field(None, description="Section ID")
    feedback_id     : Optional[int] = Field(None, description="Feedback(comment) ID")

    comment_text    : Optional[str]     = Field(None, description='Feedback content')
    is_resolved     : Optional[bool]    = Field(None, description="Whether to resolve feedbacks")
    resolution_note : Optional[str]     = Field(None, description='Resolution notes')

    org_id          : Optional[int] = Field(None, description="Organization ID")
    user_id         : Optional[int] = Field(None, description="User ID for context")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "deliverable_id": 2,
                "section_id": 10,
                "is_resolved": True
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
async def handler(form: UpdateSectionFeedbackForm, db: DBSession):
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
        
        changes_made = []

        if form.comment_text:
            feedback.is_edited = True
            feedback.comment_text = form.comment_text
            feedback.edited_by = form.user_id
            feedback.edited_at = datetime.now(timezone.utc)
            changes_made.append("text")

        if form.is_resolved is not None and isinstance(form.is_resolved, bool):
            feedback.is_resolved = form.is_resolved
            changes_made.append("resolution status")

            if form.is_resolved:
                feedback.resolved_at = datetime.now(timezone.utc)
                feedback.resolved_by = form.user_id  # Use provided resolved_by or default to current user
            else:
                # If unresolving, clear the timestamp
                feedback.resolved_at = None
                feedback.resolved_by = None

                # set resolution note to None if unresolving
                if form.resolution_note is None:
                    feedback.resolution_note = None
                    
        if not changes_made:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="No changes provided to update",
                data=None
            )
        
        # Commit changes
        await db.commit()

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Updated feedback for section",
            data={
                'deliverable_id': form.deliverable_id,
                'section_id': form.section_id,
                'feedback_id': form.feedback_id,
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

    feedbacks_request = UpdateSectionFeedbackForm(
        org_id=1,
        user_id=47,
        deliverable_id=6,
        section_id=8,
        feedback_id=28,
        is_resolved=False
    )

    result = test_handler(handler, feedbacks_request, stage='dev')
    print("Section feedbacks result:", result)
