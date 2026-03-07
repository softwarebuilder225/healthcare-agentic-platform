import logging
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select, and_, desc, asc, or_
from datetime import datetime, timezone

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialStage
from common.sqlalchemy_models.my_trials._main.approval import (
    StageContentAssociation,
    StageContentComment,
    StageContentCommentAnchor
)
from common.sqlalchemy_models.my_trials._main.enum import CommentType, AccessLevel
from common.utils.utils_user_details import _get_user_details
from common.permissions.permission_checker import PermissionChecker

logger = logging.getLogger(__name__)

# Request Model
class GetSectionFeedbacksForm(BaseModel):
    """Get all feedbacks for a protocol section across all conversations"""
    deliverable_id  : int = Field(..., description="Deliverable ID")
    section_id      : int = Field(..., description="Section ID")
    stage_id        : int = Field(..., description="Stage ID")
    include_deleted : bool = Field(default=False, description="Whether to include soft-deleted feedbacks")

    org_id          : Optional[int] = Field(None, description="Organization ID")
    user_id         : Optional[int] = Field(None, description="User ID for context")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "deliverable_id": 2,
                "section_id": 10,
                "include_deleted": False
            }
        }
    }


# Response Models
class FeedbackEntry(BaseModel):
    """Single feedback entry model"""
    id: int
    comment_type: str
    parent_comment_id: Optional[int] = None
    root_comment_id: Optional[int] = None
    depth_level: int
    thread_position: int
    
    # Association context
    association_id: int
    
    commenter_id: int
    commenter_details: Optional[Dict[str, Any]] = None
    
    comment_text: str
    
    reply_count: int
    is_resolved: bool
    resolution_note: Optional[str] = None
    resolved_by: Optional[int] = None
    resolved_by_details: Optional[Dict[str, Any]] = None
    resolved_at: Optional[str] = None
    
    is_edited: bool
    edited_by: Optional[int] = None
    edited_by_details: Optional[Dict[str, Any]] = None
    edited_at: Optional[str] = None
    
    is_deleted: bool
    deleted_by: Optional[int] = None
    deleted_by_details: Optional[Dict[str, Any]] = None
    deleted_at: Optional[str] = None
    
    additional_metadata: Optional[Dict[str, Any]] = None
    
    created_at: str
    updated_at: Optional[str] = None
    formatted_created_at: str
    
    # Anchor data for positioning
    anchor_data: Optional[Dict[str, Any]] = None
    
    # Nested replies for threaded display
    replies: Optional[List["FeedbackEntry"]] = None


class ConversationFeedbacks(BaseModel):
    """Feedbacks grouped by association (stage event)"""
    association_id: int
    stage_id: Optional[int] = None
    action: Optional[str] = None
    
    # Statistics for this conversation
    total_feedbacks: int
    active_feedbacks: int
    deleted_feedbacks: int
    resolved_feedbacks: int
    pending_feedbacks: int
    root_feedbacks_count: int
    max_depth: int
    
    # Feedbacks data
    feedbacks: List[FeedbackEntry]  # Root feedbacks with nested replies


class SectionFeedbacksResponse(BaseModel):
    """Response model for section feedbacks across all conversations"""
    section_id: int
    deliverable_id: int
    org_id: int
    
    # Overall statistics across all content versions
    total_content_versions: int
    total_feedbacks: int
    active_feedbacks: int
    deleted_feedbacks: int
    resolved_feedbacks: int
    pending_feedbacks: int
    max_depth: int

    # Feedbacks grouped by content version
    content_versions_feedbacks: List[ConversationFeedbacks]


# Update the model to allow forward references
FeedbackEntry.model_rebuild()


async def _validate_deliverable_section(db: DBSession, org_id: int, deliverable_id: int, section_id: int):
    """Validate that deliverable and section exist and belong to organization"""
    deliverable_query = select(MyTrialDeliverable).where(
        MyTrialDeliverable.id == deliverable_id
    )
    deliverable_result = await db.execute(deliverable_query)
    deliverable = deliverable_result.scalar_one_or_none()
    
    if not deliverable:
        return None, None, "Deliverable not found or access denied"
    
    section_query = select(MyTrialSection).where(
        MyTrialSection.id == section_id,
        MyTrialSection.deliverable_id == deliverable_id
    )
    section_result = await db.execute(section_query)
    section = section_result.scalar_one_or_none()
    
    if not section:
        return deliverable, None, "Section not found or access denied"
    
    return deliverable, section, None


async def _get_section_associations(db: DBSession, section_id: int):
    """Get all association IDs for a section"""
    query = select(StageContentAssociation).where(
        StageContentAssociation.section_id == section_id
    ).order_by(StageContentAssociation.created_at.desc())
    
    result = await db.execute(query)
    associations = result.scalars().all()
    
    return {
        assoc.id: {
            "id": assoc.id,
            "stage_id": assoc.stage_id,
            "action": assoc.action,
            "is_current": assoc.is_current
        } 
        for assoc in associations
    }


def _format_timestamp(timestamp: datetime) -> str:
    """Format timestamp for display"""
    if not timestamp:
        return None
    
    # Format as "10 Jun, 2025"
    return timestamp.strftime("%d %b, %Y")


def _build_feedback_tree(feedbacks: List[Dict], user_details: Dict, associations_info: Dict) -> List[FeedbackEntry]:
    """Build threaded feedback structure from flat list"""
    feedbacks_by_id = {feedback['id']: feedback for feedback in feedbacks}
    root_feedbacks = []
    
    # First pass: build feedback entries and identify root feedbacks
    feedback_entries = {}
    for feedback in feedbacks:
        feedback_entry = _build_feedback_entry(feedback, user_details, associations_info)
        feedback_entries[feedback['id']] = feedback_entry
        
        if feedback['depth_level'] == 0:  # Root feedback
            root_feedbacks.append(feedback_entry)
    
    # Second pass: build reply relationships
    for feedback in feedbacks:
        if feedback['parent_comment_id']:
            parent_entry = feedback_entries.get(feedback['parent_comment_id'])
            child_entry = feedback_entries.get(feedback['id'])
            
            if parent_entry and child_entry:
                if parent_entry.replies is None:
                    parent_entry.replies = []
                parent_entry.replies.append(child_entry)
    
    # Sort root feedbacks by thread_position or created_at
    root_feedbacks.sort(key=lambda x: x.thread_position)
    
    # Sort replies within each thread
    def sort_replies(feedback_entry):
        if feedback_entry.replies:
            feedback_entry.replies.sort(key=lambda x: x.thread_position)
            for reply in feedback_entry.replies:
                sort_replies(reply)
    
    for root_feedback in root_feedbacks:
        sort_replies(root_feedback)
    
    return root_feedbacks


def _build_feedback_entry(feedback: Dict, user_details: Dict, associations_info: Dict) -> FeedbackEntry:
    """Build a single feedback entry with user details"""
    # Get commenter info
    commenter_details = user_details.get(feedback['commenter_id'], {
        "name": f"Unknown User ({feedback['commenter_id']})",
        "email": None,
        "profile_photo_thumbnail_url": None
    })

    # Get resolver info if feedback is resolved
    resolved_by_details = None
    if feedback['resolved_by']:
        resolved_by_details = user_details.get(feedback['resolved_by'], {
            "name": f"Unknown User ({feedback['resolved_by']})",
            "email": None,
            "profile_photo_thumbnail_url": None
        })

    # Get editor info if feedback is edited
    edited_by_details = None
    if feedback['edited_by']:
        edited_by_details = user_details.get(feedback['edited_by'], {
            "name": f"Unknown User ({feedback['edited_by']})",
            "email": None,
            "profile_photo_thumbnail_url": None
        })

    # Get deleter info if feedback is deleted
    deleted_by_details = None
    if feedback['deleted_by']:
        deleted_by_details = user_details.get(feedback['deleted_by'], {
            "name": f"Unknown User ({feedback['deleted_by']})",
            "email": None,
            "profile_photo_thumbnail_url": None
        })

    # Build anchor data
    anchor_data = None
    if feedback.get('anchor_id'):
        anchor_data = {
            "anchor_id": feedback['anchor_id'],
            "absolute_start": feedback.get('absolute_start'),
            "absolute_end": feedback.get('absolute_end'),
            "highlighted_text": feedback.get('highlighted_text'),
            "content_reference": feedback.get('content_reference'),
            "status": feedback.get('anchor_status'),
            "confidence_score": feedback.get('confidence_score')
        }

    return FeedbackEntry(
        id=feedback['id'],
        comment_type=feedback['comment_type'],
        parent_comment_id=feedback['parent_comment_id'],
        root_comment_id=feedback['root_comment_id'],
        depth_level=feedback['depth_level'],
        thread_position=feedback['thread_position'],
        
        association_id=feedback['association_id'],
        
        commenter_id=feedback['commenter_id'],
        commenter_details=commenter_details,
        
        comment_text=feedback['comment_text'],
        
        reply_count=feedback['reply_count'],
        is_resolved=feedback['is_resolved'],
        resolution_note=feedback['resolution_note'],
        resolved_by=feedback['resolved_by'],
        resolved_by_details=resolved_by_details,
        resolved_at=feedback['resolved_at'].isoformat() if feedback['resolved_at'] else None,
        
        is_edited=feedback['is_edited'],
        edited_by=feedback['edited_by'],
        edited_by_details=edited_by_details,
        edited_at=feedback['edited_at'].isoformat() if feedback['edited_at'] else None,
        
        is_deleted=feedback['is_deleted'],
        deleted_by=feedback['deleted_by'],
        deleted_by_details=deleted_by_details,
        deleted_at=feedback['deleted_at'].isoformat() if feedback['deleted_at'] else None,
        
        additional_metadata=feedback['additional_metadata'],
        anchor_data=anchor_data,
        
        created_at=feedback['created_at'].isoformat() if feedback['created_at'] else None,
        updated_at=feedback['updated_at'].isoformat() if feedback['updated_at'] else None,
        formatted_created_at=_format_timestamp(feedback['created_at']) if feedback['created_at'] else None,
        
        replies=[]  # Will be populated in _build_feedback_tree
    )


def _calculate_conversation_statistics(feedbacks_data: List[Dict], association_id: int) -> Dict[str, int]:
    """Calculate statistics for a specific association"""
    conversation_feedbacks = [f for f in feedbacks_data if f['association_id'] == association_id]
    
    return {
        'total': len(conversation_feedbacks),
        'active': len([f for f in conversation_feedbacks if not f['is_deleted']]),
        'deleted': len([f for f in conversation_feedbacks if f['is_deleted']]),
        'resolved': len([f for f in conversation_feedbacks if f['is_resolved'] and not f['is_deleted']]),
        'pending': len([f for f in conversation_feedbacks if not f['is_resolved'] and not f['is_deleted']]),
        'root_count': len([f for f in conversation_feedbacks if f['depth_level'] == 0]),
        'max_depth': max([f['depth_level'] for f in conversation_feedbacks]) if conversation_feedbacks else 0
    }


# Main handler function
async def handler(form: GetSectionFeedbacksForm, db: DBSession):
    """Get all feedbacks for a protocol section across all conversations"""
    try:
        # Load stage and check permission
        stage_result = await db.execute(
            select(MyTrialStage).where(
                MyTrialStage.id == form.stage_id,
                MyTrialStage.section_id == form.section_id
            )
        )
        stage = stage_result.scalars().first()
        if not stage:
            return StandardResponse(status=ResponseStatus.ERROR, message="Stage not found for this section", data=None)

        checker = PermissionChecker(db)
        has_access, _ = await checker.check_stage_access(
            user_id=form.user_id,
            org_id=form.org_id,
            trial_id=stage.trial_id,
            section_id=form.section_id,
            stage_id=stage.id,
            required_level=AccessLevel.VIEW
        )
        if not has_access:
            return StandardResponse(status=ResponseStatus.ERROR, message="Access denied to this stage", data=None)

        # Get all associations for this section
        associations = await _get_section_associations(db, form.section_id)
        
        if not associations:
            response = SectionFeedbacksResponse(
                section_id=form.section_id,
                deliverable_id=form.deliverable_id,
                org_id=form.org_id,
                total_content_versions=0,
                total_feedbacks=0,
                active_feedbacks=0,
                deleted_feedbacks=0,
                resolved_feedbacks=0,
                pending_feedbacks=0,
                max_depth=0,
                content_versions_feedbacks=[]
            )
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="No associations found for the specified section",
                data=response.model_dump()
            )

        association_ids = list(associations.keys())

        # Build query for feedbacks joined with anchors
        query = select(
            StageContentComment,
            StageContentCommentAnchor.id.label('anchor_id'),
            StageContentCommentAnchor.absolute_start,
            StageContentCommentAnchor.absolute_end,
            StageContentCommentAnchor.highlighted_text,
            StageContentCommentAnchor.content_reference,
            StageContentCommentAnchor.status.label('anchor_status'),
            StageContentCommentAnchor.confidence_score
        ).select_from(
            StageContentComment
        ).outerjoin(
            StageContentCommentAnchor,
            StageContentComment.id == StageContentCommentAnchor.comment_id
        ).where(
            and_(
                StageContentComment.association_id.in_(association_ids),
                StageContentComment.comment_type == CommentType.FEEDBACK
            )
        )
        
        # Filter deleted feedbacks unless explicitly requested
        if not form.include_deleted:
            query = query.where(StageContentComment.is_deleted == False)
        
        # Order by association, then by root feedback, then by thread position
        query = query.order_by(
            StageContentComment.association_id,
            StageContentComment.root_comment_id.nulls_first(),
            StageContentComment.thread_position,
            StageContentComment.created_at
        )

        # Execute query
        result = await db.execute(query)
        feedback_rows = result.all()

        if not feedback_rows:
            response = SectionFeedbacksResponse(
                section_id=form.section_id,
                deliverable_id=form.deliverable_id,
                org_id=form.org_id,
                total_content_versions=len(associations),
                total_feedbacks=0,
                active_feedbacks=0,
                deleted_feedbacks=0,
                resolved_feedbacks=0,
                pending_feedbacks=0,
                max_depth=0,
                content_versions_feedbacks=[]
            )
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="No feedbacks found for the specified section",
                data=response.model_dump()
            )

        # Convert result rows to dictionaries for easier processing
        feedbacks_data = []
        for row in feedback_rows:
            feedback = row.StageContentComment
            is_edited = feedback.updated_at is not None and feedback.updated_at > feedback.created_at
            feedbacks_data.append({
                'id': feedback.id,
                'comment_type': feedback.comment_type.value if hasattr(feedback.comment_type, 'value') else str(feedback.comment_type),
                'parent_comment_id': feedback.parent_comment_id,
                'root_comment_id': feedback.root_comment_id,
                'depth_level': feedback.depth_level,
                'thread_position': feedback.thread_position,
                'association_id': feedback.association_id,
                'commenter_id': feedback.created_by,
                'comment_text': feedback.comment_text,
                'reply_count': feedback.reply_count,
                'is_resolved': feedback.is_resolved,
                'resolution_note': feedback.resolution_note,
                'resolved_by': feedback.resolved_by,
                'resolved_at': feedback.resolved_at,
                'is_edited': is_edited,
                'edited_by': feedback.updated_by if is_edited else None,
                'edited_at': feedback.updated_at if is_edited else None,
                'is_deleted': feedback.is_deleted,
                'deleted_by': feedback.deleted_by,
                'deleted_at': feedback.deleted_at,
                'additional_metadata': feedback.additional_metadata,
                'created_at': feedback.created_at,
                'updated_at': feedback.updated_at,
                # Anchor data
                'anchor_id': row.anchor_id,
                'absolute_start': row.absolute_start,
                'absolute_end': row.absolute_end,
                'highlighted_text': row.highlighted_text,
                'content_reference': row.content_reference,
                'anchor_status': row.anchor_status,
                'confidence_score': row.confidence_score
            })

        # Get unique user IDs (commenters, resolvers, editors, deleters)
        all_user_ids = set()
        for feedback in feedbacks_data:
            if feedback['commenter_id']:
                all_user_ids.add(feedback['commenter_id'])
            if feedback['resolved_by']:
                all_user_ids.add(feedback['resolved_by'])
            if feedback['edited_by']:
                all_user_ids.add(feedback['edited_by'])
            if feedback['deleted_by']:
                all_user_ids.add(feedback['deleted_by'])
        
        user_details = await _get_user_details(db, list(all_user_ids))

        # Group feedbacks by association and build conversation responses
        content_versions_feedbacks = []
        associations_with_feedback = set([f['association_id'] for f in feedbacks_data])

        for association_id, association_info in associations.items():
            if association_id in associations_with_feedback:
                # Get feedbacks for this association
                association_feedbacks = [f for f in feedbacks_data if f['association_id'] == association_id]

                # Build threaded feedback structure for this association
                threaded_feedbacks = _build_feedback_tree(association_feedbacks, user_details, associations)

                # Calculate statistics for this association
                stats = _calculate_conversation_statistics(feedbacks_data, association_id)

                content_feedback = ConversationFeedbacks(
                    association_id=association_id,
                    stage_id=association_info.get('stage_id'),
                    action=association_info.get('action'),
                    total_feedbacks=stats['total'],
                    active_feedbacks=stats['active'],
                    deleted_feedbacks=stats['deleted'],
                    resolved_feedbacks=stats['resolved'],
                    pending_feedbacks=stats['pending'],
                    root_feedbacks_count=stats['root_count'],
                    max_depth=stats['max_depth'],
                    feedbacks=threaded_feedbacks
                )
                content_versions_feedbacks.append(content_feedback)

        # Calculate overall statistics
        total_feedbacks = len(feedbacks_data)
        active_feedbacks = len([f for f in feedbacks_data if not f['is_deleted']])
        deleted_feedbacks = len([f for f in feedbacks_data if f['is_deleted']])
        resolved_feedbacks = len([f for f in feedbacks_data if f['is_resolved'] and not f['is_deleted']])
        pending_feedbacks = len([f for f in feedbacks_data if not f['is_resolved'] and not f['is_deleted']])
        max_depth = max([f['depth_level'] for f in feedbacks_data]) if feedbacks_data else 0

        # Create response
        response = SectionFeedbacksResponse(
            section_id=form.section_id,
            deliverable_id=form.deliverable_id,
            org_id=form.org_id,
            total_content_versions=len(content_versions_feedbacks),
            total_feedbacks=total_feedbacks,
            active_feedbacks=active_feedbacks,
            deleted_feedbacks=deleted_feedbacks,
            resolved_feedbacks=resolved_feedbacks,
            pending_feedbacks=pending_feedbacks,
            max_depth=max_depth,
            content_versions_feedbacks=content_versions_feedbacks
        )

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {total_feedbacks} feedbacks across {len(content_versions_feedbacks)} content versions for section",
            data=response.model_dump()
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
    
    # Test: Get all active feedbacks for a section across all conversations
    print("=== Test: Get Section Feedbacks Across All Conversations ===")
    feedbacks_request = GetSectionFeedbacksForm(
        org_id=1,
        deliverable_id=42,
        section_id=1,
        include_deleted=False
    )

    result = test_handler(handler, feedbacks_request, stage='dev')
    print("Section feedbacks result:", result)