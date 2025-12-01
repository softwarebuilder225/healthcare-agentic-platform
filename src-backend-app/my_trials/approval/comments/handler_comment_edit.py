import logging
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select
from datetime import datetime, timezone

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables
from common.sqlalchemy_models.my_trials._general.sections import SectionList
from common.sqlalchemy_models.my_trials._general.approval import SectionContentComment, SectionContentVersion, SectionCommentAnchor

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class EditSectionCommentForm(BaseModel):
    """Request model for editing an existing section content comment"""
    deliverable_id      : int = Field(..., description="Deliverable ID")
    section_id          : int = Field(..., description="Section ID")
    content_version_id  : int = Field(..., description="Content version ID to comment on")
    comment_id          : int = Field(..., description="Comment ID to edit")
    comment_text        : Optional[str] = Field(None, description="Updated comment text")
    content_reference   : Optional[Dict[str, Any]] = Field(None, description="Updated content position reference")
    is_resolved         : Optional[bool] = Field(None, description="Whether comment is resolved")
    resolution_note     : Optional[str] = Field(None, description="Resolution note if marking as resolved")
    resolved_by         : Optional[int] = Field(None, description="User ID who resolved the comment")
    
    org_id              : Optional[int] = Field(None, description="Organization ID")
    user_id             : Optional[int] = Field(None, description="User ID")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "deliverable_id": 789,
                "section_id": 101,
                "content_version_id": 15,
                "user_id": 42,
                "comment_id": 123,
                "comment_text": "Updated: This section needs more detail on the primary endpoint measurement and statistical analysis.",
                "content_reference": {
                    "start_pos": 150,
                    "end_pos": 250,
                    "highlighted_text": "primary endpoint measurement"
                },
                "is_resolved": False
            }
        }
    }


async def handler(form: EditSectionCommentForm, db: DBSession):
    try:
        # First verify protocol exists and belongs to organization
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
        
        # Verify the protocol section exists and belongs to the protocol
        section_query = select(SectionList).where(
            SectionList.id == form.section_id,
            SectionList.deliverable_id == form.deliverable_id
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

        # Find the comment through the anchor table (since content_version_id is no longer in comment table)
        comment_query = select(SectionContentComment, SectionCommentAnchor).join(
            SectionCommentAnchor, SectionContentComment.id == SectionCommentAnchor.comment_id
        ).where(
            SectionContentComment.id == form.comment_id,
            SectionCommentAnchor.content_version_id == form.content_version_id
        )
        
        comment_result = await db.execute(comment_query)
        result_row = comment_result.first()
        
        if not result_row:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Comment not found",
                data=None
            )
        
        comment, anchor = result_row

        # Check if comment is soft deleted
        if comment.is_deleted:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Cannot edit a deleted comment",
                data=None
            )

        # Permission checks:
        # 1. For editing comment text/content: only the original commenter can edit
        # 2. For resolving: allow anyone (reviewers/approvers can resolve comments)
        
        editing_content = (form.comment_text is not None or form.content_reference is not None)
        resolving_comment = (form.is_resolved is not None or form.resolution_note is not None or form.resolved_by is not None)
        
        if editing_content and comment.commenter_id != form.user_id:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Only the original commenter can edit comment text and content reference",
                data=None
            )

        # Track if any changes were made
        changes_made = []

        # Update comment text and mark as edited
        if form.comment_text is not None:
            comment.comment_text = form.comment_text
            comment.is_edited = True
            comment.edited_by = form.user_id
            comment.edited_at = datetime.now(timezone.utc)
            changes_made.append("comment text")
        
        # Update content reference in anchor table (not comment table)
        if form.content_reference is not None:
            # Update the anchor table with new position data
            if 'start_pos' in form.content_reference:
                anchor.absolute_start = form.content_reference['start_pos']
            if 'end_pos' in form.content_reference:
                anchor.absolute_end = form.content_reference['end_pos']
            if 'highlighted_text' in form.content_reference:
                anchor.highlighted_text = form.content_reference['highlighted_text']
            
            # Update the full content_reference in anchor
            anchor.content_reference = form.content_reference
            
            # Mark comment as edited if not already marked
            if not comment.is_edited:
                comment.is_edited = True
                comment.edited_by = form.user_id
                comment.edited_at = datetime.now(timezone.utc)
            changes_made.append("content reference")
        
        # Update resolution status
        if form.is_resolved is not None:
            comment.is_resolved = form.is_resolved
            changes_made.append("resolution status")
            
            # Set resolved_at timestamp when resolving
            if form.is_resolved:
                comment.resolved_at = datetime.now(timezone.utc)
                comment.resolved_by = form.resolved_by or form.user_id  # Use provided resolved_by or default to current user
            else:
                # If unresolving, clear the timestamp
                comment.resolved_at = None
                comment.resolved_by = None

                # set resolution note to None if unresolving
                if form.resolution_note is None:
                    comment.resolution_note = None
        
        # Update resolution note
        if form.resolution_note is not None:
            comment.resolution_note = form.resolution_note
            changes_made.append("resolution note")
        
        # Update resolved_by if specifically provided
        if form.resolved_by is not None and comment.is_resolved:
            comment.resolved_by = form.resolved_by
            changes_made.append("resolver")

        # Check if any changes were actually made
        if not changes_made:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="No changes provided to update",
                data=None
            )
        
        # Commit changes
        await db.commit()
        
        # Refresh to get updated data
        await db.refresh(comment)
        await db.refresh(anchor)
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Comment updated successfully. Changes: {', '.join(changes_made)}",
            data={
                # Basic comment info
                "comment_id": comment.id,
                "comment_type": comment.comment_type.value if hasattr(comment, 'comment_type') else None,
                "commenter_id": comment.commenter_id,
                "comment_text": comment.comment_text,
                
                # Threading information
                "parent_comment_id": comment.parent_comment_id,
                "root_comment_id": comment.root_comment_id,
                "depth_level": comment.depth_level,
                "thread_position": comment.thread_position,
                "reply_count": comment.reply_count,
                
                # Resolution status
                "is_resolved": comment.is_resolved,
                "resolution_note": comment.resolution_note,
                "resolved_by": comment.resolved_by,
                "resolved_at": comment.resolved_at.isoformat() if comment.resolved_at else None,
                
                # Edit tracking
                "is_edited": comment.is_edited,
                "edited_by": comment.edited_by,
                "edited_at": comment.edited_at.isoformat() if comment.edited_at else None,
                
                # Soft delete status
                "is_deleted": comment.is_deleted,
                
                # Anchor data (content reference, positioning)
                "anchor_data": {
                    "content_version_id": anchor.content_version_id,
                    "absolute_start": anchor.absolute_start,
                    "absolute_end": anchor.absolute_end,
                    "highlighted_text": anchor.highlighted_text,
                    "content_reference": anchor.content_reference,
                    "status": anchor.status,
                    "confidence_score": anchor.confidence_score
                },
                
                # Timestamps
                "created_at": comment.created_at.isoformat() if hasattr(comment, 'created_at') and comment.created_at else None,
                "updated_at": comment.updated_at.isoformat() if hasattr(comment, 'updated_at') and comment.updated_at else None,
                
                # Summary of changes
                "changes_made": changes_made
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
    
    # Test 1: Edit comment text
    print("=== Test 1: Edit Comment Text ===")
    edit_request = EditSectionCommentForm(
        org_id=1,
        deliverable_id=2,
        section_id=10,
        content_version_id=2,
        user_id=9,  # Must be original commenter
        comment_id=2,
        comment_text="Updated: This section needs more detail on the primary endpoint measurement methodology and statistical analysis plan.",
        content_reference={
            "start_pos": 10,
            "end_pos": 30,
            "highlighted_text": "primary endpoint measurement"
        }
    )
    
    result = test_handler(handler, edit_request, stage='dev')
    print("Edit comment result:", result)
    
    # # Test 2: Resolve comment (can be done by any user)
    # print("\n=== Test 2: Resolve Comment ===")
    # resolve_request = EditSectionCommentForm(
    #     org_id=1,
    #     deliverable_id=4,
    #     section_id=1,
    #     content_version_id=1,
    #     user_id=8,  # Different user (reviewer/approver)
    #     comment_id=1,
    #     is_resolved=True,
    #     resolution_note="Addressed in version 3 - added detailed methodology section",
    #     resolved_by=8
    # )
    
    # result = test_handler(handler, resolve_request, stage='dev')
    # print("Resolve comment result:", result)
    
    # # Test 3: Unresolve comment
    # print("\n=== Test 3: Unresolve Comment ===")
    # unresolve_request = EditSectionCommentForm(
    #     org_id=1,
    #     deliverable_id=4,
    #     section_id=1,
    #     content_version_id=1,
    #     user_id=8,
    #     comment_id=1,
    #     is_resolved=False,
    #     resolution_note=None
    # )
    
    # result = test_handler(handler, unresolve_request, stage='dev')
    # print("Unresolve comment result:", result)