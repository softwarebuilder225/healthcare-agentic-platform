import logging
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field
from sqlalchemy import select, and_, or_, desc, aliased
from datetime import datetime, timezone

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.sections import ProtocolSections
from common.sqlalchemy_models.protocol.approval import (
    SectionContentVersion, 
    WorkflowStageInstance, 
    SectionWorkflowHistory,
    SectionApprovalStatus,
    WorkflowDefinition,
    WorkflowStage
)
from common.sqlalchemy_models.protocol.enum import (
    ContentVersionStatus, 
    WorkflowStatus, 
    WorkflowAction, 
    ContentLockStatus,
    WorkflowStageType,
    WorkflowType
)

logger = logging.getLogger(__name__)


# Request Model
class GetAuditHistoryForm(BaseModel):
    """Get audit history for a section"""
    org_id              : int = Field(..., description="Organization ID")
    protocol_id         : int = Field(..., description="Protocol ID")
    section_id          : int = Field(..., description="Section ID")
    content_version_id  : Optional[int] = Field(None, description="Optional content version ID to filter by")

    model_config = {
        "json_schema_extra": {
            "example": {
                "org_id": 1,
                "protocol_id": 4,
                "section_id": 1,
                "content_version_id": None
            }
        }
    }

# Response Models
class AuditHistoryEntry(BaseModel):
    """Single audit history entry model"""
    id: int
    section_id: int
    content_version_id: Optional[int] = None
    version_number: Optional[int] = None
    version_name: Optional[str] = None
    content_status: Optional[str] = None
    action: str
    action_display_name: str
    user_id: int
    user_name: str
    user_email: Optional[str] = None
    from_status: Optional[str] = None
    to_status: Optional[str] = None
    from_stage_id: Optional[int] = None
    from_stage_name: Optional[str] = None
    from_stage_type: Optional[str] = None
    to_stage_id: Optional[int] = None
    to_stage_name: Optional[str] = None
    to_stage_type: Optional[str] = None
    comments: Optional[str] = None
    action_metadata: Optional[Dict[str, Any]] = None
    timestamp: str
    formatted_timestamp: str


class SectionAuditHistoryResponse(BaseModel):
    """Response model for section audit history"""
    section_id: int
    content_version_id: Optional[int] = None
    total_records: int
    audit_history: List[AuditHistoryEntry]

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
    
    section_query = select(ProtocolSections).where(
        ProtocolSections.id == section_id,
        ProtocolSections.protocol_id == protocol_id
    )
    section_result = await db.execute(section_query)
    section = section_result.scalar_one_or_none()
    
    if not section:
        return protocol, None, "Protocol section not found or access denied"
    
    return protocol, section, None


async def _get_user_details(db: DBSession, user_ids: List[int]) -> Dict[int, Dict[str, Any]]:
    """
    Get user details for the given user IDs
    Note: This is a placeholder - replace with your actual user table query
    """
    # TODO: Replace this with actual user table query
    # Example:
    # query = select(User.id, User.name, User.email).where(User.id.in_(user_ids))
    # result = await db.execute(query)
    # users = result.all()
    # return {user.id: {"name": user.name, "email": user.email} for user in users}
    
    # Placeholder return
    return {user_id: {"name": f"User {user_id}", "email": f"user{user_id}@example.com"} for user_id in user_ids}



# Main handler function
async def handler(form: GetAuditHistoryForm, db: DBSession):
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
        

        from_stage = aliased(WorkflowStage)
        to_stage = aliased(WorkflowStage)
        
        query = select(
            SectionWorkflowHistory.id,
            SectionWorkflowHistory.section_id,
            SectionWorkflowHistory.content_version_id,
            SectionWorkflowHistory.action,
            SectionWorkflowHistory.user_id,
            SectionWorkflowHistory.from_status,
            SectionWorkflowHistory.to_status,
            SectionWorkflowHistory.from_stage_id,
            SectionWorkflowHistory.to_stage_id,
            SectionWorkflowHistory.comments,
            SectionWorkflowHistory.action_metadata,
            SectionWorkflowHistory.created_at,
            # Content version details
            SectionContentVersion.version_number,
            SectionContentVersion.version_name,
            SectionContentVersion.status.label('content_status'),
            # From stage details
            from_stage.stage_name.label('from_stage_name'),
            from_stage.stage_type.label('from_stage_type'),
            # To stage details
            to_stage.stage_name.label('to_stage_name'),
            to_stage.stage_type.label('to_stage_type')
        ).select_from(SectionWorkflowHistory).outerjoin(
            SectionContentVersion, 
            SectionWorkflowHistory.content_version_id == SectionContentVersion.id
        ).outerjoin(
            from_stage,
            SectionWorkflowHistory.from_stage_id == from_stage.id
        ).outerjoin(
            to_stage,
            SectionWorkflowHistory.to_stage_id == to_stage.id
        ).where(
            SectionWorkflowHistory.section_id == form.section_id
        )

        # Add content version filter if specified
        if form.content_version_id:
            query = query.where(SectionWorkflowHistory.content_version_id == form.content_version_id)

        # Order by created_at descending (most recent first)
        query = query.order_by(desc(SectionWorkflowHistory.created_at))

        # Execute query
        result = await db.execute(query)
        history_rows = result.all()

        if not history_rows:
            response = SectionAuditHistoryResponse(
                section_id=form.section_id,
                content_version_id=form.content_version_id,
                total_records=0,
                audit_history=[]
            )
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="No audit history found for the specified section",
                data=response.model_dump()
            )

        # Get user details (still need this for names)
        user_ids = list(set([row.user_id for row in history_rows if row.user_id]))
        user_details = await _get_user_details(db, user_ids)

        # Build audit history entries directly from query results
        audit_history = []
        for row in history_rows:
            # Get user info
            user_info = user_details.get(row.user_id, {
                "name": f"Unknown User ({row.user_id})",
                "email": None
            })

            audit_entry = AuditHistoryEntry(
                id=row.id,
                section_id=row.section_id,
                content_version_id=row.content_version_id,
                version_number=row.version_number,
                version_name=row.version_name,
                content_status=row.content_status.value if row.content_status else None,
                action=row.action.value,
                action_display_name=_get_action_display_name(row.action),
                user_id=row.user_id,
                user_name=user_info["name"],
                user_email=user_info["email"],
                from_status=row.from_status.value if row.from_status else None,
                to_status=row.to_status.value if row.to_status else None,
                from_stage_id=row.from_stage_id,
                from_stage_name=row.from_stage_name,
                from_stage_type=row.from_stage_type.value if row.from_stage_type else None,
                to_stage_id=row.to_stage_id,
                to_stage_name=row.to_stage_name,
                to_stage_type=row.to_stage_type.value if row.to_stage_type else None,
                comments=row.comments,
                action_metadata=row.action_metadata,
                timestamp=row.created_at.isoformat() if row.created_at else None,
                formatted_timestamp=_format_timestamp(row.created_at) if row.created_at else None
            )
            
            audit_history.append(audit_entry)

        # Create response
        response = SectionAuditHistoryResponse(
            section_id=form.section_id,
            content_version_id=form.content_version_id,
            total_records=len(audit_history),
            audit_history=audit_history
        )

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message=f"Retrieved {len(audit_history)} audit history records",
            data=response.model_dump()
        )

    except Exception as e:
        logger.error(f"Error retrieving audit history: {str(e)}")
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error retrieving audit history: {str(e)}",
            data=None
        )


# ========================================
# Utility Functions
# ========================================

def _get_action_display_name(action: WorkflowAction) -> str:
    """Get user-friendly display name for workflow actions"""
    action_names = {
        WorkflowAction.START_WORKFLOW: "Started Workflow",
        WorkflowAction.SUBMIT_FOR_REVIEW: "Submitted for Review",
        WorkflowAction.APPROVE_AND_FORWARD: "Approved and Forwarded",
        WorkflowAction.REJECT_AND_RETURN: "Rejected and Returned",
        WorkflowAction.REQUEST_CHANGES: "Requested Changes",
        WorkflowAction.FINALIZE: "Finalized",
        WorkflowAction.LOCK_CONTENT: "Locked Content",
        WorkflowAction.UNLOCK_CONTENT: "Unlocked Content"
    }
    return action_names.get(action, action.value.replace('_', ' ').title())


def _format_timestamp(timestamp: datetime) -> str:
    """Format timestamp for display"""
    if not timestamp:
        return None
    
    # Convert to local timezone if needed
    # This is a basic implementation - adjust based on your timezone requirements
    return timestamp.strftime("%d %b, %Y")


# ========================================
# Test Examples
# ========================================

if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    from common.utils.utils_test import test_handler
    
    # Test 1: Get all audit history for a section
    print("=== Test 1: Get All Audit History for Section ===")
    audit_request = GetAuditHistoryForm(
        org_id=1,
        protocol_id=4,
        section_id=1
    )
    result = test_handler(handler, audit_request, stage='dev')
    print("All audit history result:", result)
    
    # Test 2: Get audit history for specific content version
    print("\n=== Test 2: Get Audit History for Specific Content Version ===")
    version_audit_request = GetAuditHistoryForm(
        org_id=1,
        protocol_id=4,
        section_id=1,
        content_version_id=1
    )
    result = test_handler(handler, version_audit_request, stage='dev')
    print("Version-specific audit history result:", result)