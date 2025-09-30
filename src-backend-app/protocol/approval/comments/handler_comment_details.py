import logging
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select, and_, desc, asc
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
class GetContentCommentsForm(BaseModel):
    """Get comments for a content version"""
    protocol_id         : int = Field(..., description="Protocol ID")
    section_id          : int = Field(..., description="Section ID")
    content_version_id  : int = Field(..., description="Content version ID")
    include_deleted     : bool = Field(default=False, description="Whether to include soft-deleted comments")

    org_id              : Optional[int] = Field(None, description="Organization ID")
    user_id             : Optional[int] = Field(None, description="User ID")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "protocol_id": 4,
                "section_id": 1,
                "content_version_id": 1,
                "include_deleted": False
            }
        }
    }


# Response Models
class ContentCommentEntry(BaseModel):
    """Single content comment entry model"""
    id: int
    comment_type: str
    parent_comment_id: Optional[int] = None
    root_comment_id: Optional[int] = None
    depth_level: int
    thread_position: int
    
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
    replies: Optional[List["ContentCommentEntry"]] = None


class ContentCommentsResponse(BaseModel):
    """Response model for content version comments - comments only"""
    content_version_id: int
    section_id: int
    
    # Overall statistics
    total_comments: int
    active_comments: int
    deleted_comments: int
    resolved_comments: int
    pending_comments: int
    max_depth: int
    root_comments_count: int
    
    # Comments data
    comments: List[ContentCommentEntry]  # Root comments with nested replies


# Update the model to allow forward references
ContentCommentEntry.model_rebuild()


async def _validate_protocol_section_content(db: DBSession, org_id: int, protocol_id: int, section_id: int, content_version_id: int):
    """Validate that protocol, section, and content version exist and belong to organization"""
    protocol_query = select(MyProtocol).where(
        MyProtocol.id == protocol_id,
        MyProtocol.org_id == org_id
    )
    protocol_result = await db.execute(protocol_query)
    protocol = protocol_result.scalar_one_or_none()
    
    if not protocol:
        return None, None, None, "Protocol not found or access denied"
    
    section_query = select(SectionList).where(
        SectionList.id == section_id,
        SectionList.protocol_id == protocol_id
    )
    section_result = await db.execute(section_query)
    section = section_result.scalar_one_or_none()
    
    if not section:
        return protocol, None, None, "Protocol section not found or access denied"
    
    content_version_query = select(SectionContentVersion).where(
        SectionContentVersion.id == content_version_id,
        SectionContentVersion.section_id == section_id
    )
    content_version_result = await db.execute(content_version_query)
    content_version = content_version_result.scalar_one_or_none()
    
    if not content_version:
        return protocol, section, None, "Content version not found or access denied"
    
    return protocol, section, content_version, None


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


def _build_comment_tree(comments: List[Dict], user_details: Dict) -> List[ContentCommentEntry]:
    """Build threaded comment structure from flat list"""
    comments_by_id = {comment['id']: comment for comment in comments}
    root_comments = []
    
    # First pass: build comment entries and identify root comments
    comment_entries = {}
    for comment in comments:
        comment_entry = _build_comment_entry(comment, user_details)
        comment_entries[comment['id']] = comment_entry
        
        if comment['depth_level'] == 0:  # Root comment
            root_comments.append(comment_entry)
    
    # Second pass: build reply relationships
    for comment in comments:
        if comment['parent_comment_id']:
            parent_entry = comment_entries.get(comment['parent_comment_id'])
            child_entry = comment_entries.get(comment['id'])
            
            if parent_entry and child_entry:
                if parent_entry.replies is None:
                    parent_entry.replies = []
                parent_entry.replies.append(child_entry)
    
    # Sort root comments by thread_position or created_at
    root_comments.sort(key=lambda x: x.thread_position)
    
    # Sort replies within each thread
    def sort_replies(comment_entry):
        if comment_entry.replies:
            comment_entry.replies.sort(key=lambda x: x.thread_position)
            for reply in comment_entry.replies:
                sort_replies(reply)
    
    for root_comment in root_comments:
        sort_replies(root_comment)
    
    return root_comments


def _build_comment_entry(comment: Dict, user_details: Dict) -> ContentCommentEntry:
    """Build a single comment entry with user details"""
    # Get commenter info
    commenter_details = user_details.get(comment['commenter_id'], {
        "name": f"Unknown User ({comment['commenter_id']})",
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

    # Get resolver info if comment is resolved
    resolved_by_details = None
    if comment['resolved_by']:
        resolved_by_details = user_details.get(comment['resolved_by'], {
            "name": f"Unknown User ({comment['resolved_by']})",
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

    # Get editor info if comment is edited
    edited_by_details = None
    if comment['edited_by']:
        edited_by_details = user_details.get(comment['edited_by'], {
            "name": f"Unknown User ({comment['edited_by']})",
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

    # Get deleter info if comment is deleted
    deleted_by_details = None
    if comment['deleted_by']:
        deleted_by_details = user_details.get(comment['deleted_by'], {
            "name": f"Unknown User ({comment['deleted_by']})",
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

    # Build anchor data
    anchor_data = None
    if comment.get('anchor_id'):
        anchor_data = {
            "anchor_id": comment['anchor_id'],
            "absolute_start": comment.get('absolute_start'),
            "absolute_end": comment.get('absolute_end'),
            "highlighted_text": comment.get('highlighted_text'),
            "content_reference": comment.get('content_reference'),
            "status": comment.get('anchor_status'),
            "confidence_score": comment.get('confidence_score')
        }

    return ContentCommentEntry(
        id=comment['id'],
        comment_type=comment['comment_type'],
        parent_comment_id=comment['parent_comment_id'],
        root_comment_id=comment['root_comment_id'],
        depth_level=comment['depth_level'],
        thread_position=comment['thread_position'],
        
        commenter_id=comment['commenter_id'],
        commenter_details=commenter_details,
        
        comment_text=comment['comment_text'],
        
        reply_count=comment['reply_count'],
        is_resolved=comment['is_resolved'],
        resolution_note=comment['resolution_note'],
        resolved_by=comment['resolved_by'],
        resolved_by_details=resolved_by_details,
        resolved_at=comment['resolved_at'].isoformat() if comment['resolved_at'] else None,
        
        is_edited=comment['is_edited'],
        edited_by=comment['edited_by'],
        edited_by_details=edited_by_details,
        edited_at=comment['edited_at'].isoformat() if comment['edited_at'] else None,
        
        is_deleted=comment['is_deleted'],
        deleted_by=comment['deleted_by'],
        deleted_by_details=deleted_by_details,
        deleted_at=comment['deleted_at'].isoformat() if comment['deleted_at'] else None,
        
        additional_metadata=comment['additional_metadata'],
        anchor_data=anchor_data,
        
        created_at=comment['created_at'].isoformat() if comment['created_at'] else None,
        updated_at=comment['updated_at'].isoformat() if comment['updated_at'] else None,
        formatted_created_at=_format_timestamp(comment['created_at']) if comment['created_at'] else None,
        
        replies=[]  # Will be populated in _build_comment_tree
    )


# Main handler function
async def handler(form: GetContentCommentsForm, db: DBSession):
    """Get only comments (not feedback) for a content version with threaded structure"""
    try:
        # Validate protocol, section, and content version
        protocol, section, content_version, error = await _validate_protocol_section_content(
            db, form.org_id, form.protocol_id, form.section_id, form.content_version_id
        )
        if error:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message=error,
                data=None
            )

        # Build query for comments only (filter out feedback)
        query = select(
            SectionContentComment,
            SectionCommentAnchor.id.label('anchor_id'),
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
                SectionCommentAnchor.content_version_id == form.content_version_id,
                SectionContentComment.comment_type == CommentType.COMMENT  # Only comments, not feedback
            )
        )
        
        # Filter deleted comments unless explicitly requested
        if not form.include_deleted:
            query = query.where(SectionContentComment.is_deleted == False)
        
        # Order by root comment first, then by thread position
        query = query.order_by(
            SectionContentComment.root_comment_id.nulls_first(),
            SectionContentComment.thread_position,
            SectionContentComment.created_at
        )

        # Execute query
        result = await db.execute(query)
        comment_rows = result.all()

        if not comment_rows:
            response = ContentCommentsResponse(
                content_version_id=form.content_version_id,
                section_id=form.section_id,
                total_comments=0,
                active_comments=0,
                deleted_comments=0,
                resolved_comments=0,
                pending_comments=0,
                max_depth=0,
                root_comments_count=0,
                comments=[]
            )
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="No comments found for the specified content version",
                data=response.model_dump()
            )

        # Convert result rows to dictionaries for easier processing
        comments_data = []
        for row in comment_rows:
            comment = row.SectionContentComment
            comments_data.append({
                'id': comment.id,
                'comment_type': comment.comment_type.value if hasattr(comment.comment_type, 'value') else str(comment.comment_type),
                'parent_comment_id': comment.parent_comment_id,
                'root_comment_id': comment.root_comment_id,
                'depth_level': comment.depth_level,
                'thread_position': comment.thread_position,
                'commenter_id': comment.commenter_id,
                'comment_text': comment.comment_text,
                'reply_count': comment.reply_count,
                'is_resolved': comment.is_resolved,
                'resolution_note': comment.resolution_note,
                'resolved_by': comment.resolved_by,
                'resolved_at': comment.resolved_at,
                'is_edited': comment.is_edited,
                'edited_by': comment.edited_by,
                'edited_at': comment.edited_at,
                'is_deleted': comment.is_deleted,
                'deleted_by': comment.deleted_by,
                'deleted_at': comment.deleted_at,
                'additional_metadata': comment.additional_metadata,
                'created_at': comment.created_at,
                'created_by': comment.created_by,
                'updated_at': comment.updated_at,
                'updated_by': comment.updated_by,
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
        for comment in comments_data:
            if comment['commenter_id']:
                all_user_ids.add(comment['commenter_id'])
            if comment['resolved_by']:
                all_user_ids.add(comment['resolved_by'])
            if comment['edited_by']:
                all_user_ids.add(comment['edited_by'])
            if comment['deleted_by']:
                all_user_ids.add(comment['deleted_by'])
        
        user_details = await _get_user_details(db, list(all_user_ids))

        # Build threaded comment structure
        threaded_comments = _build_comment_tree(comments_data, user_details)

        # Calculate statistics
        total_comments = len(comments_data)
        active_comments = len([c for c in comments_data if not c['is_deleted']])
        deleted_comments = len([c for c in comments_data if c['is_deleted']])
        resolved_comments = len([c for c in comments_data if c['is_resolved'] and not c['is_deleted']])
        pending_comments = len([c for c in comments_data if not c['is_resolved'] and not c['is_deleted']])
        max_depth = max([c['depth_level'] for c in comments_data]) if comments_data else 0
        root_comments_count = len([c for c in comments_data if c['depth_level'] == 0])

        # Create response
        response = ContentCommentsResponse(
            content_version_id=form.content_version_id,
            section_id=form.section_id,
            total_comments=total_comments,
            active_comments=active_comments,
            deleted_comments=deleted_comments,
            resolved_comments=resolved_comments,
            pending_comments=pending_comments,
            max_depth=max_depth,
            root_comments_count=root_comments_count,
            comments=threaded_comments
        )

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {total_comments} comments for content version",
            data=response.model_dump()
        )

    except Exception as e:
        logger.error(f"Error retrieving content comments: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving content comments: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test: Get all active comments (not feedback) for a content version
    # print("=== Test: Get Active Comments Only for Content Version ===")
    # comments_request = GetContentCommentsForm(
    #     org_id=1,
    #     protocol_id=2,
    #     section_id=14,
    #     content_version_id=7,
    #     include_deleted=False
    # )
    # result = test_handler(handler, comments_request, stage='dev')
    # print("Active comments result:", result)

    # Test 2: Get all comments including deleted ones
    print("\n=== Test 2: Get All Comments Including Deleted ===")
    all_comments_request = GetContentCommentsForm(
        org_id=1,
        protocol_id=1,
        section_id=1,
        content_version_id=2,
        include_deleted=False
    )
    result = test_handler(handler, all_comments_request, stage='dev')
    print("All comments result:", result)