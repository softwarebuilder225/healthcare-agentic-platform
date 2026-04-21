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

        # -------------------------------------------------------------------
        # Deliver full conversation history from Redis BEFORE sending status
        # so the client can render messages in correct order without a second
        # REST call.  Redis is the single ordered source of truth for the
        # current session — the user message written before streaming and all
        # historical messages are already in the Sorted Set.
        # -------------------------------------------------------------------
        try:
            from common.cache.redis_config import get_redis_client
            from common.cache.conversation_cache import ConversationCache
            redis = await get_redis_client()
            if redis:
                cache = ConversationCache(redis)
                cached_history = await cache.get_messages(form.conversation_id, limit=50)
                if cached_history is not None:
                    # Include the in-flight stream buffer as extra events appended at
                    # the end so the client gets one ordered, authoritative snapshot.
                    buffer = ChatEventBuffer(redis, form.conversation_id)
                    buffered_events = await buffer.get_all()

                    # Also check for an active pipeline buffer (generate/validate)
                    # and attached files rendering data
                    pipeline_events: list = []
                    attached_files: list = []
                    try:
                        import json as _json
                        meta = await cache.get_meta(form.conversation_id)
                        active_job_id = (meta or {}).get("active_pipeline_job_id", "")
                        if active_job_id:
                            from my_trials._util.pipeline_event_buffer import PipelineEventBuffer
                            pipeline_buffer = PipelineEventBuffer(redis, int(active_job_id))
                            pipeline_events = await pipeline_buffer.get_all()
                        # Load attached files rendering data from Redis meta
                        _af_raw = (meta or {}).get("attached_files", "[]")
                        try:
                            attached_files = _json.loads(_af_raw) if isinstance(_af_raw, str) else (_af_raw or [])
                        except (_json.JSONDecodeError, TypeError):
                            attached_files = []

                        # DB fallback: if Redis has no attached_files but DB has IDs,
                        # re-fetch rendering data and warm Redis meta.
                        if not attached_files:
                            try:
                                from sqlalchemy import select as _sa_select
                                from common.sqlalchemy_models.my_trials._agent.chat import Conversation as _Conv
                                _conv_result = await db_t.execute(
                                    _sa_select(_Conv.chat_metadata).where(_Conv.id == form.conversation_id)
                                )
                                _chat_meta = (_conv_result.scalar() or {})
                                _db_dh_ids = _chat_meta.get("attached_data_hub_ids", [])
                                _db_kb_ids = _chat_meta.get("attached_kb_ids", [])
                                if _db_dh_ids or _db_kb_ids:
                                    from my_trials._util.attached_files_service import AttachedFilesService
                                    _afs = AttachedFilesService(db_t)
                                    await _afs.load_from_db(_db_dh_ids or None, _db_kb_ids or None)
                                    if _afs.has_files():
                                        attached_files = _afs.get_scratchpad_data()
                                        # Warm Redis meta so next refresh is fast
                                        await cache.set_meta(
                                            form.conversation_id,
                                            attached_files=_json.dumps(attached_files),
                                        )
                            except Exception as _db_fallback_err:
                                logger.debug("DB fallback for attached_files skipped: %s", _db_fallback_err)

                    except Exception as _pe:
                        logger.debug("Pipeline buffer / attached files replay skipped: %s", _pe)

                    await websocket_manager.send_message(connection_id, Message(
                        type="conversation_history",
                        action="my_trials_deliverables_get_chat_status",
                        conversation_id=form.conversation_id,
                        messages=cached_history.get("messages", []),
                        has_more=cached_history.get("has_more", False),
                        oldest_timestamp=cached_history.get("oldest_timestamp"),
                        stream_events=buffered_events + pipeline_events,
                        attached_files=attached_files,  # full rendering data for refresh
                    ))
                    logger.info(
                        "Sent conversation_history for %d: %d msgs, %d stream events, %d pipeline events",
                        form.conversation_id,
                        len(cached_history.get("messages", [])),
                        len(buffered_events),
                        len(pipeline_events),
                    )
                else:
                    # Redis miss — load from DB, still send conversation_history
                    # so the client doesn't have to wait for a second REST call.
                    from my_trials._util.chat_service import ChatService
                    buffer = ChatEventBuffer(redis, form.conversation_id)
                    buffered_events = await buffer.get_all()
                    try:
                        _fallback_data = await ChatService(
                            db_session=db_t,
                            user_id=user_id,
                            deliverable_id=conversation.deliverable_id,
                        ).get_conversation_messages(
                            conversation_id=form.conversation_id,
                            limit=50,
                        )
                    except Exception as _db_err:
                        logger.warning(
                            "Conversation %d Redis miss and DB fallback failed: %s",
                            form.conversation_id, _db_err,
                        )
                        _fallback_data = None

                    if _fallback_data and _fallback_data.get("messages"):
                        await websocket_manager.send_message(connection_id, Message(
                            type="conversation_history",
                            action="my_trials_deliverables_get_chat_status",
                            conversation_id=form.conversation_id,
                            messages=_fallback_data.get("messages", []),
                            has_more=_fallback_data.get("has_more", False),
                            oldest_timestamp=_fallback_data.get("oldest_timestamp"),
                            stream_events=buffered_events,
                            attached_files=[],
                        ))
                        logger.info(
                            "Sent DB-fallback conversation_history for %d (%d msgs, %d stream events)",
                            form.conversation_id,
                            len(_fallback_data.get("messages", [])),
                            len(buffered_events),
                        )
                    elif buffered_events:
                        # Absolute last resort: replay raw buffered events
                        logger.info(
                            "Redis miss — replaying %d stream events for conversation %d",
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
            logger.warning(
                "History/replay send failed for conversation %d: %s",
                form.conversation_id, replay_err,
            )

        # Send conversation_status after history so the frontend can update
        # its UI state (enable/disable send button, etc.) once rendering is done.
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
