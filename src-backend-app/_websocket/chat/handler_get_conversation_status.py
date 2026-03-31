"""
WebSocket handler for checking conversation status

PURPOSE:
- Pure WebSocket approach for conversation status checking
- No REST API polling needed - frontend requests status via WebSocket
- Handles stuck conversation auto-reset (> 10 minutes)
- Replays in-flight events from Redis buffer for reconnecting clients

USAGE:
Frontend sends:
{
    "action": "my_trials_deliverables_get_chat_status",
    "conversation_id": 123
}

Backend always responds with a final `conversation_status` message.
If a streaming turn was in progress when the client disconnected, any
buffered AG-UI events are sent first as normal `my_trials_deliverables_send_chat`
events, then `conversation_status` follows:

  <- { "type": "status", "action": "my_trials_deliverables_send_chat", "message": "processing", ... }
  <- { "type": "THINKING_TEXT_MESSAGE_CONTENT", "action": "my_trials_deliverables_send_chat", ... }
  ...
  <- { "type": "conversation_status", "action": "my_trials_deliverables_get_chat_status",
       "conversation_id": 123, "status": "in_progress", "can_send_message": false, ... }

If no turn was in progress, only conversation_status is sent:
  <- { "type": "conversation_status", ..., "status": "active", "can_send_message": true, ... }

WHEN TO USE:
- On mount: Check conversation status when opening chat
- After refresh: Recover any in-progress response + learn final status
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
    WebSocket handler for checking conversation status.

    First checks the Redis event buffer: if a streaming turn was in progress
    when the client disconnected, the buffered events are replayed so the user
    does not lose the partial response.

    Falls through to the DB status check when there is no buffered content.
    """
    try:
        from my_trials._util.utils_conversation import validate_conversation_access
        from my_trials._util.chat_event_buffer import ChatEventBuffer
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

        # -------------------------------------------------------------------
        # Standard DB status check
        # -------------------------------------------------------------------
        status_value = conversation.status.value if hasattr(conversation.status, 'value') else str(conversation.status)

        # Ensure conversation.updated_at is timezone-aware
        updated_at = conversation.updated_at
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=timezone.utc)

        time_elapsed = datetime.now(timezone.utc) - updated_at
        time_in_status_seconds = int(time_elapsed.total_seconds())

        is_stuck = False
        if status_value in ['initializing', 'in_progress']:
            if time_elapsed > timedelta(minutes=10):
                is_stuck = True
                logger.warning(
                    "Conversation %d stuck in %s for %s. Auto-resetting to active.",
                    form.conversation_id, status_value, time_elapsed,
                )
                await db_t.execute(
                    update(Conversation)
                    .where(Conversation.id == form.conversation_id)
                    .values(status='active')
                )
                await db_t.commit()
                status_value = 'active'

        can_send_message = status_value == 'active'

        # Send conversation_status FIRST so the frontend history load fires
        # before replay events arrive — the user message is already in DB
        # (committed eagerly) so it will appear above streaming content naturally.
        status_message = Message(
            type='conversation_status',
            action='my_trials_deliverables_get_chat_status',
            conversation_id=form.conversation_id,
            status=status_value,
            can_send_message=can_send_message,
            time_in_current_status_seconds=time_in_status_seconds,
            is_stuck=is_stuck,
        )

        await websocket_manager.send_message(connection_id, status_message)

        # -------------------------------------------------------------------
        # Replay check: if a turn was mid-flight, stream buffered events
        # AFTER conversation_status so they appear below the user message.
        # -------------------------------------------------------------------
        try:
            from common.cache.redis_config import get_redis_client
            redis = await get_redis_client()
            if redis:
                buffer = ChatEventBuffer(redis, form.conversation_id)
                buffered_events = await buffer.get_all()
                if buffered_events:
                    logger.info(
                        "Replaying %d buffered events for conversation %d",
                        len(buffered_events), form.conversation_id,
                    )
                    for event in buffered_events:
                        await websocket_manager.send_message(connection_id, Message(
                            **{
                                **event,
                                "action": "my_trials_deliverables_send_chat",
                                "conversation_id": form.conversation_id,
                            }
                        ))
        except Exception as replay_err:
            logger.warning("Event buffer replay failed for conversation %d: %s", form.conversation_id, replay_err)

        logger.info(
            "Sent conversation status for conversation %d: status=%s, can_send=%s",
            form.conversation_id, status_value, can_send_message,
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
