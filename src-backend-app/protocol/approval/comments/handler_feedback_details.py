import logging
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select, and_, desc, asc, or_
from datetime import datetime, timezone

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.sections import SectionList
from common.sqlalchemy_models.protocol.approval import (
    SectionContentVersion, 
    SectionContentComment,
    SectionCommentAnchor
)
from common.sqlalchemy_models.protocol.enum import CommentType
from common.sqlalchemy_models.user.user import User, UserProfile, UserContact
from common.utils.config_settings import get_settings

logger = logging.getLogger(__name__)

# Get application settings
settings = get_settings()

# Request Model
class GetSectionFeedbacksForm(BaseModel):
    """Get all feedbacks for a protocol section across all conversations"""
    org_id          : int = Field(..., description="Organization ID")
    protocol_id     : int = Field(..., description="Protocol ID")
    section_id      : int = Field(..., description="Section ID")
    include_deleted : bool = Field(default=False, description="Whether to include soft-deleted feedbacks")
    user_id         : Optional[int] = Field(None, description="User ID for context")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "protocol_id": 2,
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
    
    # Content version context
    content_version_id: int
    content_version_name: Optional[str] = None
    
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
    """Feedbacks grouped by conversation (content version)"""
    content_version_id: int
    content_version_name: Optional[str] = None
    version_number: Optional[float] = None
    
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
    protocol_id: int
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


async def _validate_protocol_section(db: DBSession, org_id: int, protocol_id: int, section_id: int):
    """Validate that protocol and section exist and belong to organization"""
    protocol_query = select(MyProtocol).where(
        MyProtocol.id == protocol_id,
        MyProtocol.org_id == org_id
    )
    protocol_result = await db.execute(protocol_query)
    protocol = protocol_result.scalar_one_or_none()
    
    if not protocol:
        return None, None, "Protocol not found or access denied"
    
    section_query = select(SectionList).where(
        SectionList.id == section_id,
        SectionList.protocol_id == protocol_id
    )
    section_result = await db.execute(section_query)
    section = section_result.scalar_one_or_none()
    
    if not section:
        return protocol, None, "Protocol section not found or access denied"
    
    return protocol, section, None


async def _get_section_content_versions(db: DBSession, section_id: int):
    """Get all content version IDs for a section"""
    query = select(SectionContentVersion).where(
        SectionContentVersion.section_id == section_id
    ).order_by(SectionContentVersion.version_number.desc())
    
    result = await db.execute(query)
    content_versions = result.scalars().all()
    
    return {
        cv.id: {
            "id": cv.id,
            "version_name": cv.version_name,
            "version_number": cv.version_number,
            "is_current": cv.is_current,
            "status": cv.status.value if hasattr(cv.status, 'value') else str(cv.status)
        } 
        for cv in content_versions
    }


async def _get_user_details(db: DBSession, user_ids: List[int]) -> Dict[int, Dict[str, Any]]:
    """
    Get user details for the given user IDs including profile and contact information
    """
    if not user_ids:
        return {}
    
    # Fetch all users, profiles, and contacts at once
    users_query = select(User).where(User.id.in_(user_ids))
    profiles_query = select(UserProfile).where(UserProfile.user_id.in_(user_ids))
    contacts_query = select(UserContact).where(UserContact.user_id.in_(user_ids))
    
    users_result = await db.execute(users_query)
    profiles_result = await db.execute(profiles_query)
    contacts_result = await db.execute(contacts_query)
    
    users = users_result.scalars().all()
    profiles = profiles_result.scalars().all()
    contacts = contacts_result.scalars().all()
    
    # Create mappings for quick lookup
    user_map = {user.id: user for user in users}
    profile_map = {profile.user_id: profile for profile in profiles}
    contact_map = {contact.user_id: contact for contact in contacts}
    
    # Build detailed user information dictionary
    user_details = {}
    for user_id in user_ids:
        user = user_map.get(user_id)
        profile = profile_map.get(user_id)
        contact = contact_map.get(user_id)
        
        if user:
            user_details[user_id] = {
                "name": user.name,
                "email": user.email,
                "profile_photo_original_url": (
                    settings.s3_key_to_datastore_url(user.profile_photo_original_url)
                    if user.profile_photo_original_url else None
                ),
                "profile_photo_thumbnail_url": (
                    settings.s3_key_to_datastore_url(user.profile_photo_thumbnail_url)
                    if user.profile_photo_thumbnail_url else None
                ),
                "profile_photo_medium_url": (
                    settings.s3_key_to_datastore_url(user.profile_photo_medium_url)
                    if user.profile_photo_medium_url else None
                ),
                "date_of_birth": profile.date_of_birth.isoformat() if profile and profile.date_of_birth else None,
                "company_name": profile.company_name if profile else None,
                "phone_primary": contact.phone_primary if contact else None,
                "address_line1": contact.address_line1 if contact else None,
                "address_line2": contact.address_line2 if contact else None,
                "city": contact.city if contact else None,
                "state": contact.state if contact else None,
                "postal_code": contact.postal_code if contact else None,
                "country": contact.country if contact else None
            }
        else:
            # Provide fallback for missing users
            user_details[user_id] = {
                "name": f"Unknown User ({user_id})",
                "email": None,
                "profile_photo_original_url": None,
                "profile_photo_thumbnail_url": None,
                "profile_photo_medium_url": None,
                "date_of_birth": None,
                "company_name": None,
                "phone_primary": None,
                "address_line1": None,
                "address_line2": None,
                "city": None,
                "state": None,
                "postal_code": None,
                "country": None
            }
    
    return user_details


def _format_timestamp(timestamp: datetime) -> str:
    """Format timestamp for display"""
    if not timestamp:
        return None
    
    # Format as "10 Jun, 2025"
    return timestamp.strftime("%d %b, %Y")


def _build_feedback_tree(feedbacks: List[Dict], user_details: Dict, content_versions_info: Dict) -> List[FeedbackEntry]:
    """Build threaded feedback structure from flat list"""
    feedbacks_by_id = {feedback['id']: feedback for feedback in feedbacks}
    root_feedbacks = []
    
    # First pass: build feedback entries and identify root feedbacks
    feedback_entries = {}
    for feedback in feedbacks:
        feedback_entry = _build_feedback_entry(feedback, user_details, content_versions_info)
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


def _build_feedback_entry(feedback: Dict, user_details: Dict, content_versions_info: Dict) -> FeedbackEntry:
    """Build a single feedback entry with user details"""
    # Get commenter info
    commenter_details = user_details.get(feedback['commenter_id'], {
        "name": f"Unknown User ({feedback['commenter_id']})",
        "email": None,
        "profile_photo_original_url": None,
        "profile_photo_thumbnail_url": None,
        "profile_photo_medium_url": None,
        "date_of_birth": None,
        "company_name": None,
        "phone_primary": None,
        "address_line1": None,
        "address_line2": None,
        "city": None,
        "state": None,
        "postal_code": None,
        "country": None
    })

    # Get resolver info if feedback is resolved
    resolved_by_details = None
    if feedback['resolved_by']:
        resolved_by_details = user_details.get(feedback['resolved_by'], {
            "name": f"Unknown User ({feedback['resolved_by']})",
            "email": None,
            "profile_photo_original_url": None,
            "profile_photo_thumbnail_url": None,
            "profile_photo_medium_url": None,
            "date_of_birth": None,
            "company_name": None,
            "phone_primary": None,
            "address_line1": None,
            "address_line2": None,
            "city": None,
            "state": None,
            "postal_code": None,
            "country": None
        })

    # Get editor info if feedback is edited
    edited_by_details = None
    if feedback['edited_by']:
        edited_by_details = user_details.get(feedback['edited_by'], {
            "name": f"Unknown User ({feedback['edited_by']})",
            "email": None,
            "profile_photo_original_url": None,
            "profile_photo_thumbnail_url": None,
            "profile_photo_medium_url": None,
            "date_of_birth": None,
            "company_name": None,
            "phone_primary": None,
            "address_line1": None,
            "address_line2": None,
            "city": None,
            "state": None,
            "postal_code": None,
            "country": None
        })

    # Get deleter info if feedback is deleted
    deleted_by_details = None
    if feedback['deleted_by']:
        deleted_by_details = user_details.get(feedback['deleted_by'], {
            "name": f"Unknown User ({feedback['deleted_by']})",
            "email": None,
            "profile_photo_original_url": None,
            "profile_photo_thumbnail_url": None,
            "profile_photo_medium_url": None,
            "date_of_birth": None,
            "company_name": None,
            "phone_primary": None,
            "address_line1": None,
            "address_line2": None,
            "city": None,
            "state": None,
            "postal_code": None,
            "country": None
        })

    # Get content version info
    content_version_info = content_versions_info.get(feedback['content_version_id'], {})
    content_version_name = content_version_info.get('version_name')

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
        
        content_version_id=feedback['content_version_id'],
        content_version_name=content_version_name,
        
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


def _calculate_conversation_statistics(feedbacks_data: List[Dict], content_version_id: int) -> Dict[str, int]:
    """Calculate statistics for a specific conversation"""
    conversation_feedbacks = [f for f in feedbacks_data if f['content_version_id'] == content_version_id]
    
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
        # Validate protocol and section
        protocol, section, error = await _validate_protocol_section(
            db, form.org_id, form.protocol_id, form.section_id
        )
        if error:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=error,
                data=None
            )

        # Get all content version IDs for this section
        content_versions = await _get_section_content_versions(db, form.section_id)
        
        if not content_versions:
            response = SectionFeedbacksResponse(
                section_id=form.section_id,
                protocol_id=form.protocol_id,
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
                message="No content versions found for the specified section",
                data=response.model_dump()
            )

        content_version_ids = list(content_versions.keys())

        # Build query for feedbacks only across all content versions for this section
        query = select(
            SectionContentComment,
            SectionCommentAnchor.id.label('anchor_id'),
            SectionCommentAnchor.content_version_id,
            SectionCommentAnchor.absolute_start,
            SectionCommentAnchor.absolute_end,
            SectionCommentAnchor.highlighted_text,
            SectionCommentAnchor.content_reference,
            SectionCommentAnchor.status.label('anchor_status'),
            SectionCommentAnchor.confidence_score
        ).select_from(
            SectionContentComment
        ).join(
            SectionCommentAnchor,
            SectionContentComment.id == SectionCommentAnchor.comment_id
        ).where(
            and_(
                SectionCommentAnchor.content_version_id.in_(content_version_ids),
                SectionContentComment.comment_type == CommentType.FEEDBACK  # Only feedback, not comments
            )
        )
        
        # Filter deleted feedbacks unless explicitly requested
        if not form.include_deleted:
            query = query.where(SectionContentComment.is_deleted == False)
        
        # Order by conversation, then by root feedback, then by thread position
        query = query.order_by(
            SectionCommentAnchor.content_version_id,
            SectionContentComment.root_comment_id.nulls_first(),
            SectionContentComment.thread_position,
            SectionContentComment.created_at
        )

        # Execute query
        result = await db.execute(query)
        feedback_rows = result.all()

        if not feedback_rows:
            response = SectionFeedbacksResponse(
                section_id=form.section_id,
                protocol_id=form.protocol_id,
                org_id=form.org_id,
                total_content_versions=len(content_versions),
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
            feedback = row.SectionContentComment
            feedbacks_data.append({
                'id': feedback.id,
                'comment_type': feedback.comment_type.value if hasattr(feedback.comment_type, 'value') else str(feedback.comment_type),
                'parent_comment_id': feedback.parent_comment_id,
                'root_comment_id': feedback.root_comment_id,
                'depth_level': feedback.depth_level,
                'thread_position': feedback.thread_position,
                'commenter_id': feedback.commenter_id,
                'comment_text': feedback.comment_text,
                'reply_count': feedback.reply_count,
                'is_resolved': feedback.is_resolved,
                'resolution_note': feedback.resolution_note,
                'resolved_by': feedback.resolved_by,
                'resolved_at': feedback.resolved_at,
                'is_edited': feedback.is_edited,
                'edited_by': feedback.edited_by,
                'edited_at': feedback.edited_at,
                'is_deleted': feedback.is_deleted,
                'deleted_by': feedback.deleted_by,
                'deleted_at': feedback.deleted_at,
                'additional_metadata': feedback.additional_metadata,
                'created_at': feedback.created_at,
                'created_by': feedback.created_by,
                'updated_at': feedback.updated_at,
                'updated_by': feedback.updated_by,
                # Anchor data
                'anchor_id': row.anchor_id,
                'content_version_id': row.content_version_id,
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

        # Group feedbacks by content version and build conversation responses
        content_versions_feedbacks = []
        content_versions_with_feedback = set([f['content_version_id'] for f in feedbacks_data])

        for content_version_id, content_version_info in content_versions.items():
            if content_version_id in content_versions_with_feedback:
                # Get feedbacks for this content version
                content_version_feedbacks = [f for f in feedbacks_data if f['content_version_id'] == content_version_id]

                # Build threaded feedback structure for this content version
                threaded_feedbacks = _build_feedback_tree(content_version_feedbacks, user_details, content_versions)

                # Calculate statistics for this content version
                stats = _calculate_conversation_statistics(feedbacks_data, content_version_id)

                content_feedback = ConversationFeedbacks(
                    content_version_id=content_version_id,
                    content_version_name=content_version_info.get('version_name'),
                    version_number=content_version_info.get('version_number'),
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
            protocol_id=form.protocol_id,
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
        protocol_id=1,
        section_id=1,
        include_deleted=False
    )

    result = test_handler(handler, feedbacks_request, stage='dev')
    print("Section feedbacks result:", result)