import logging
from typing import Optional, List, Dict, Any, Union
from pydantic import BaseModel, Field
from sqlalchemy import select, and_, or_, desc
from datetime import datetime, timezone

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.sections import SectionList
from common.sqlalchemy_models.protocol.approval import (
    SectionContentVersion, 
    SectionEventLog,
    WorkflowStage
)
from common.sqlalchemy_models.user.user import User, UserProfile, UserContact
from common.utils.config_settings import get_settings

logger = logging.getLogger(__name__)

# Get application settings
settings = get_settings()


# Request Model
class GetSectionEventLogs(BaseModel):
    """Get audit history for a section"""
    protocol_id         : int = Field(..., description="Protocol ID")
    section_id          : int = Field(..., description="Section ID")

    user_id             : Optional[int] = Field(None, description="User ID of the requester")
    org_id              : Optional[int] = Field(None, description="Organization ID")
    content_version_id  : Optional[int] = Field(None, description="Optional content version ID to filter by")

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_id": 1,
                "org_id": 1,
                "protocol_id": 4,
                "section_id": 1,
                "content_version_id": None
            }
        }
    }

# Response Models
class EventLogEntry(BaseModel):
    """Single event log entry model"""
    id                  : int
    section_id          : int
    content_version_id  : Optional[int] = None
    version_number      : Optional[Union[int, float]] = None
    version_name        : Optional[str] = None
    content_status      : Optional[str] = None
    action              : str
    user_id             : int
    user_details        : Optional[Dict[str, Any]] = None
    from_status         : Optional[str] = None
    to_status           : Optional[str] = None
    from_stage_id       : Optional[int] = None
    from_stage_name     : Optional[str] = None
    from_stage_type     : Optional[str] = None
    to_stage_id         : Optional[int] = None
    to_stage_name       : Optional[str] = None
    to_stage_type       : Optional[str] = None
    comments            : Optional[str] = None
    action_metadata     : Optional[Dict[str, Any]] = None
    timestamp           : str
    formatted_timestamp : str


class SectionEventLogResponse(BaseModel):
    """Response model for section audit history"""
    section_id: int
    content_version_id: Optional[int] = None
    total_events: int
    events: List[EventLogEntry]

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
    
    # Convert to local timezone if needed
    # This is a basic implementation - adjust based on your timezone requirements
    return timestamp.strftime("%d %b, %Y")


# Main handler function
async def handler(form: GetSectionEventLogs, db: DBSession):
    """Get comprehensive audit history for a section"""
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
        
        query = select(
            SectionEventLog.id,
            SectionEventLog.section_id,
            SectionEventLog.content_version_id,
            SectionEventLog.action,
            SectionEventLog.user_id,
            SectionEventLog.from_status,
            SectionEventLog.to_status,
            SectionEventLog.from_stage_id,
            SectionEventLog.to_stage_id,
            SectionEventLog.comments,
            SectionEventLog.action_metadata,
            SectionEventLog.created_at,
            # Content version details
            SectionContentVersion.version_number,
            SectionContentVersion.version_name,
            SectionContentVersion.status.label('content_status')
        ).select_from(SectionEventLog).outerjoin(
            SectionContentVersion, 
            SectionEventLog.content_version_id == SectionContentVersion.id
        ).where(
            SectionEventLog.section_id == form.section_id
        )

        # Add content version filter if specified
        if form.content_version_id:
            query = query.where(SectionEventLog.content_version_id == form.content_version_id)

        # Order by created_at descending (most recent first)
        query = query.order_by(desc(SectionEventLog.created_at))

        # Execute query
        result = await db.execute(query)
        event_log_rows = result.all()

        if not event_log_rows:
            response = SectionEventLogResponse(
                section_id=form.section_id,
                content_version_id=form.content_version_id,
                total_events=0,
                events=[]
            )
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="No audit history found for the specified section",
                data=response.model_dump()
            )

        # Get user details
        user_ids = list(set([row.user_id for row in event_log_rows if row.user_id]))
        user_details = await _get_user_details(db, user_ids)

        # Get stage details for from_stage_id and to_stage_id
        stage_ids = []
        for row in event_log_rows:
            if row.from_stage_id:
                stage_ids.append(row.from_stage_id)
            if row.to_stage_id:
                stage_ids.append(row.to_stage_id)
        
        stage_details = {}
        if stage_ids:
            stage_ids = list(set(stage_ids))  # Remove duplicates
            stage_query = select(
                WorkflowStage.id,
                WorkflowStage.stage_name,
                WorkflowStage.stage_type
            ).where(WorkflowStage.id.in_(stage_ids))
            
            stage_result = await db.execute(stage_query)
            stages = stage_result.all()
            
            stage_details = {
                stage.id: {
                    "stage_name": stage.stage_name,
                    "stage_type": stage.stage_type.value
                } 
                for stage in stages
            }

        # Build event log entries directly from query results
        event_logs = []
        for row in event_log_rows:
            # Get user info
            user_info = user_details.get(row.user_id, {
                "name": f"Unknown User ({row.user_id})",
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

            # Get stage info
            from_stage_info = stage_details.get(row.from_stage_id, {})
            to_stage_info = stage_details.get(row.to_stage_id, {})

            event_entry = EventLogEntry(
                id=row.id,
                section_id=row.section_id,
                content_version_id=row.content_version_id,
                version_number=row.version_number,
                version_name=row.version_name,
                content_status=row.content_status.value if row.content_status else None,
                action=row.action,
                user_id=row.user_id,
                user_details=user_info,
                from_status=row.from_status.value if row.from_status else None,
                to_status=row.to_status.value if row.to_status else None,
                from_stage_id=row.from_stage_id,
                from_stage_name=from_stage_info.get("stage_name"),
                from_stage_type=from_stage_info.get("stage_type"),
                to_stage_id=row.to_stage_id,
                to_stage_name=to_stage_info.get("stage_name"),
                to_stage_type=to_stage_info.get("stage_type"),
                comments=row.comments,
                action_metadata=row.action_metadata,
                timestamp=row.created_at.isoformat() if row.created_at else None,
                formatted_timestamp=_format_timestamp(row.created_at) if row.created_at else None
            )

            event_logs.append(event_entry)

        # Create response
        response = SectionEventLogResponse(
            section_id=form.section_id,
            content_version_id=form.content_version_id,
            total_events=len(event_logs),
            events=event_logs
        )

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(event_logs)} event log records",
            data=response.model_dump()
        )

    except Exception as e:
        logger.error(f"Error retrieving event logs: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving event logs: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    import os
    # os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler

    # Test 1: Get all event logs for a section
    # print("=== Test 1: Get All Event Logs for Section ===")
    # event_logs_request = GetSectionEventLogs(
    #     org_id=1,
    #     protocol_id=4,
    #     section_id=1
    # )
    # result = test_handler(handler, event_logs_request, stage='dev')
    # print("All event logs result:", result)

    # Test 2: Get event logs for specific content version
    print("\n=== Test 2: Get Event Logs for Specific Content Version ===")
    version_event_logs_request = GetSectionEventLogs(
        user_id=55,
        org_id=1,
        protocol_id=1,
        section_id=1,
        content_version_id=2
    )
    result = test_handler(handler, version_event_logs_request, stage='dev')
    print("Version-specific event logs result:", result)