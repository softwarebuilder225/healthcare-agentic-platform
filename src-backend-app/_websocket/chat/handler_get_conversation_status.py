"""
WebSocket handler for checking conversation status

PURPOSE:
- Pure WebSocket approach for conversation status checking
- No REST API polling needed - frontend requests status via WebSocket
- Handles stuck conversation auto-reset (> 10 minutes)

USAGE:
Frontend sends:
{
    "action": "my_trials_deliverables_get_chat_status",
    "conversation_id": 123
}

Backend responds:
{
    "type": "conversation_status",
    "conversation_id": 123,
    "status": "active",  # or "initializing", "in_progress"
    "can_send_message": true,
    "time_in_current_status_seconds": 45,
    "is_stuck": false
}

WHEN TO USE:
- On mount: Check conversation status when opening chat
- After refresh: Check if conversation still processing
- Late-joining tab: Second tab checks status of ongoing conversation
- Periodic checks: Optional - check every 30-60 seconds if UI is blocked
"""
import logging
from typing import Optional
from pydantic import BaseModel, Field
from datetime import datetime, timezone, timedelta

from common.utils.utils_websocket import websocket_manager, Message

logger = logging.getLogger(__name__)


class GetConversationStatusForm(BaseModel):
    """Form for getting conversation status via WebSocket"""
    action: str
    conversation_id: int


async def handler(
    form: GetConversationStatusForm,
    db_m,  # Website database (WebsiteDB) - like REST API pattern
    db_t,  # Portal database (PortalDB) - like REST API pattern
    connection_id: str,
    user_id: int,
    org_id: Optional[int]
) -> None:
    """
    WebSocket handler for checking conversation status
    
    FLOW:
    1. Validate user has access to conversation
    2. Check conversation status and time in current state
    3. Auto-reset if stuck (> 10 minutes in initializing/in_progress)
    4. Send status response via WebSocket
    
    EDGE CASES:
    - Conversation not found: Send error message
    - Stuck conversation: Auto-reset to active and notify user
    - Multi-tab: All tabs get the same status (use send_to_user if needed)
    
    Args:
        form: Validated GetConversationStatusForm from client
        db_m: Website database session (not used, but follows REST API pattern)
        db_t: Portal database session (where chat data lives)
        connection_id: WebSocket connection ID
        user_id: Current user ID (from JWT token)
        org_id: Current org ID (from JWT token)
    """
    try:
        from my_trials._util.utils_conversation import validate_conversation_access
        from sqlalchemy import update
        from common.sqlalchemy_models.my_trials._agent.chat import Conversation
        
        # Validate access using db_t (portal database where chat data lives)
        conversation = await validate_conversation_access(
            db_t, form.conversation_id, user_id
        )
        
        if not conversation:
            await websocket_manager.send_message(
                connection_id,
                Message(
                    type='error',
                    action='my_trials_deliverables_get_chat_status',
                    message='Conversation not found or access denied'
                )
            )
            return
        
        # Get status value (handle both enum and string)
        status_value = conversation.status.value if hasattr(conversation.status, 'value') else str(conversation.status)
        
        # Ensure conversation.updated_at is timezone-aware
        updated_at = conversation.updated_at
        if updated_at.tzinfo is None:
            # Assume UTC if no timezone info
            updated_at = updated_at.replace(tzinfo=timezone.utc)
        
        # Calculate time in current status
        time_elapsed = datetime.now(timezone.utc) - updated_at
        time_in_status_seconds = int(time_elapsed.total_seconds())
        
        # Check if stuck (> 10 minutes in initializing/in_progress)
        is_stuck = False
        if status_value in ['initializing', 'in_progress']:
            if time_elapsed > timedelta(minutes=10):
                is_stuck = True
                logger.warning(
                    f"Conversation {form.conversation_id} stuck in {conversation.status.value} "
                    f"for {time_elapsed}. Auto-resetting to active."
                )
                # Auto-reset to active using db_t
                await db_t.execute(
                    update(Conversation)
                    .where(Conversation.id == form.conversation_id)
                    .values(status='active')
                )
                await db_t.commit()
                
                # Update status for response
                status_value = 'active'
        
        # Determine if can send message
        can_send_message = status_value == 'active'
        
        # Prepare response
        status_message = Message(
            type='conversation_status',
            action='my_trials_deliverables_get_chat_status',  # ✅ Which action this belongs to
            conversation_id=form.conversation_id,
            status=status_value,
            can_send_message=can_send_message,
            time_in_current_status_seconds=time_in_status_seconds,
            is_stuck=is_stuck
        )
        
        # Send to single connection (not multi-tab, since status is per-request)
        await websocket_manager.send_message(connection_id, status_message)
        
        logger.info(
            f"Sent conversation status for conversation {form.conversation_id}: "
            f"status={status_value}, can_send={can_send_message}"
        )
    
    except Exception as e:
        logger.error(f"Error checking conversation status: {str(e)}", exc_info=True)
        await websocket_manager.send_message(
            connection_id,
            Message(
                type='error',
                action='my_trials_deliverables_get_chat_status',
                message=f'Failed to check conversation status: {str(e)}'
            )
        )
