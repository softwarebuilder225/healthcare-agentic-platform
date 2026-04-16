"""
Pipeline event dual-writer: Redis ConversationCache + WebSocket broadcast.

Replaces direct ``websocket_manager.send_to_user()`` calls in pipeline
handlers (generation + validation). Events land in the **same** Redis
sorted set as chat messages, so ``handler_get_conversation_status`` picks
them up automatically on browser refresh.

When ``conversation_id`` is ``None`` (REST-triggered pipelines, or when
there is no chat context), only the WebSocket broadcast fires — Redis
write is skipped.

Usage inside a pipeline handler::

    event_writer = PipelineEventWriter(
        org_id=org_id, user_id=user_id, job_id=job.id,
        action="my_trials_deliverables_generate_doc",
        conversation_id=conversation_id,
    )
    await event_writer.emit(
        event_type="generation_stage_start",
        content="Planning stage started",
        stage="planning",
    )
"""
import logging
from datetime import datetime, timezone
from typing import Any, Optional

from _agents._constants import MODEL_GENERATION_ID
from common.models.my_trials.chat_models import MessageType
from common.utils.utils_websocket import websocket_manager, Message

logger = logging.getLogger(__name__)


# Event types worth persisting to conversation_messages for long-term history.
# Per-stage / per-check events are live progress only — no historical value.
_PERSIST_EVENT_TYPES: frozenset = frozenset({
    "generation_started",
    "validation_started",
    "awaiting_user",           # new-doc pause
    "generation_question",     # existing-doc pause
    "generation_complete",
    "generation_error",
    "validation_complete",
    "validation_error",
})

# Human-readable defaults for common event types.
_DEFAULT_CONTENT = {
    # Generation — new doc
    "generation_started": "Document generation pipeline started.",
    "generation_stage_start": "Stage started: {stage}",
    "generation_stage_complete": "Stage completed: {stage}",
    "generation_job_status": "Job status: {status}",
    "generation_tool_call": "Tool call: {tool_name}",
    "generation_complete": "Document generation complete.",
    "generation_error": "Generation failed: {error}",
    "awaiting_user": "Waiting for your input.",
    # Generation — existing doc
    "generation_question": "Proposed replacements ready for review.",
    # Validation
    "validation_started": "Document validation pipeline started.",
    "validation_stage_start": "Validation stage started: {stage}",
    "validation_stage_complete": "Validation stage completed: {stage}",
    "validation_check_complete": "Check completed: {check_type}",
    "validation_complete": "Validation complete.",
    "validation_error": "Validation failed: {error}",
}


class PipelineEventWriter:
    """
    Dual-writes pipeline progress events to:
      1. WebSocket (via ``websocket_manager.send_to_user``) — real-time delivery
      2. Redis ``ConversationCache`` sorted set — persistence for browser refresh

    Events use ``message_type = "pipeline_event"`` so the frontend can render
    them as progress indicators rather than chat bubbles.

    All Redis writes are best-effort / fire-and-forget — a Redis failure
    degrades refresh recovery but does not block the pipeline.
    """

    def __init__(
        self,
        *,
        org_id: int,
        user_id: int,
        job_id: int,
        action: str,
        conversation_id: Optional[int] = None,
        model_id: str = MODEL_GENERATION_ID,
        min_progress_pct: int = 0,
    ) -> None:
        self._org_id = org_id
        self._user_id = user_id
        self._job_id = job_id
        self._action = action
        self._conversation_id = conversation_id
        self._model_id = model_id
        self._seq = 0
        self._buffer = None  # PipelineEventBuffer — initialized lazily on first emit
        self._meta_tagged = False  # Whether conv meta has been tagged with job_id
        # High-water mark: progress_pct is clamped to max(value, hwm) so that
        # a resume run starting at a lower stage never regresses the progress bar.
        self._progress_hwm: int = min_progress_pct

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def emit(
        self,
        *,
        event_type: str,
        content: str = "",
        **extra: Any,
    ) -> None:
        """
        Emit a pipeline event to WebSocket + Redis.

        Args:
            event_type: Event name (e.g. ``"generation_stage_start"``).
            content: Human-readable summary for the Redis message body.
                     Falls back to a template based on ``event_type``.
            **extra: Additional fields forwarded to both the WebSocket
                     ``Message`` and the Redis ``metadata`` dict.
        """
        # Clamp progress_pct to the high-water mark so a resumed pipeline never
        # regresses the progress bar (e.g. re-running planning emits 5% after
        # the user already saw 15% before the pause).
        if "progress_pct" in extra:
            clamped = max(int(extra["progress_pct"]), self._progress_hwm)
            extra = {**extra, "progress_pct": clamped}
            self._progress_hwm = clamped

        # 1. WebSocket broadcast (always — real-time delivery to live tabs)
        # Strip keys the writer owns to avoid duplicate-keyword TypeError.
        # conversation_id is always injected so the frontend can correlate
        # every generation_* event back to its conversation without extra
        # plumbing at each call site.
        clean = {k: v for k, v in extra.items() if k not in ("action", "job_id")}
        ws_msg = Message(
            type=event_type,
            action=self._action,
            job_id=self._job_id,
            conversation_id=self._conversation_id,
            **clean,
        )
        try:
            await websocket_manager.send_to_user(
                org_id=self._org_id,
                user_id=self._user_id,
                message=ws_msg.to_dict(),
            )
        except Exception as exc:
            logger.warning("Pipeline WS broadcast failed (non-fatal): %s", exc)

        # 2. Redis (only if conversation context exists)
        if self._conversation_id:
            display = content or self._default_content(event_type, extra)

            # 2a. ConversationCache sorted set (durable — survives refresh)
            await self._write_to_cache(event_type, display, extra)

            # 2b. PipelineEventBuffer list (in-flight — for reconnect mid-stage)
            await self._push_to_buffer(ws_msg.to_dict())

            # 2c. Tag conversation metadata with active job_id (once, on first emit)
            if not self._meta_tagged:
                await self._tag_conversation_meta()
                self._meta_tagged = True

            # 2d. Persist milestone events to DB for long-term history (>7-day TTL)
            if event_type in _PERSIST_EVENT_TYPES:
                await self._persist_to_db(event_type, display, extra)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    async def _write_to_cache(
        self,
        event_type: str,
        content: str,
        extra: dict,
    ) -> None:
        """Best-effort append to the Redis conversation sorted set."""
        try:
            from common.cache.redis_config import get_redis_client
            from common.cache.conversation_cache import ConversationCache

            redis = await get_redis_client()
            if not redis:
                return

            cache = ConversationCache(redis)
            cache_dict = {
                "id": f"pipeline-{self._job_id}-{self._seq}",
                "type": "message",
                "role": "assistant",
                "content": content,
                "message_type": MessageType.PIPELINE_EVENT,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "token_count": 0,
                "metadata": {
                    "event_type": event_type,
                    "job_id": self._job_id,
                    **extra,
                },
                "turn_group_id": f"pipeline-job-{self._job_id}",
                "tool_name": None,
                "sequence_order": self._seq,
            }
            self._seq += 1
            await cache.add_message(self._conversation_id, cache_dict)
        except Exception as exc:
            logger.warning(
                "Pipeline event Redis write failed (non-fatal) for job %d: %s",
                self._job_id, exc,
            )

    async def _persist_to_db(
        self,
        event_type: str,
        content: str,
        extra: dict,
    ) -> None:
        """Best-effort persist a milestone event to the conversation_messages DB table.

        Uses model_id='system' (a sentinel row in agent_model_list) to satisfy
        the non-nullable FK without tying the record to any specific LLM model.
        """
        try:
            from common.db.multi_db_session import get_multi_db_session
            from common.sqlalchemy_models.my_trials._agent.chat import ConversationMessage

            async with get_multi_db_session("portal") as db:
                row = ConversationMessage(
                    conversation_id=self._conversation_id,
                    role="assistant",
                    content=content,
                    token_count=0,
                    model_id=self._model_id,
                    message_type=MessageType.PIPELINE_EVENT,
                    sequence_order=self._seq,
                    turn_group_id=f"pipeline-job-{self._job_id}",
                    tool_name=None,
                    additional_metadata={
                        "event_type": event_type,
                        "job_id": self._job_id,
                        **extra,
                    },
                )
                db.add(row)
                await db.commit()
        except Exception as exc:
            logger.warning(
                "Pipeline event DB persist failed (non-fatal) for job %d event %s: %s",
                self._job_id, event_type, exc,
            )

    async def _push_to_buffer(self, event_dict: dict) -> None:
        """Push event to the in-flight PipelineEventBuffer (Redis List)."""
        try:
            from common.cache.redis_config import get_redis_client
            from my_trials._util.pipeline_event_buffer import PipelineEventBuffer

            if self._buffer is None:
                redis = await get_redis_client()
                if not redis:
                    return
                self._buffer = PipelineEventBuffer(redis, self._job_id)

            await self._buffer.push(event_dict)
        except Exception as exc:
            logger.warning("Pipeline buffer push failed (non-fatal): %s", exc)

    async def _tag_conversation_meta(self) -> None:
        """Store active_pipeline_job_id in ConversationCache metadata.

        The reconnect handler reads this to know which PipelineEventBuffer
        to replay alongside the conversation history.
        """
        try:
            from common.cache.redis_config import get_redis_client
            from common.cache.conversation_cache import ConversationCache

            redis = await get_redis_client()
            if not redis:
                return
            cache = ConversationCache(redis)
            await cache.set_meta(
                self._conversation_id,
                active_pipeline_job_id=str(self._job_id),
            )
        except Exception as exc:
            logger.warning("Pipeline meta tag failed (non-fatal): %s", exc)

    async def clear_buffer(self) -> None:
        """Clear the in-flight buffer. Call after pipeline completes or fails."""
        try:
            if self._buffer:
                await self._buffer.clear()
            # Also clear the active_pipeline_job_id from conversation meta
            if self._conversation_id:
                from common.cache.redis_config import get_redis_client
                from common.cache.conversation_cache import ConversationCache
                redis = await get_redis_client()
                if redis:
                    cache = ConversationCache(redis)
                    await cache.set_meta(
                        self._conversation_id,
                        active_pipeline_job_id="",
                    )
        except Exception as exc:
            logger.warning("Pipeline buffer clear failed (non-fatal): %s", exc)

    @staticmethod
    def _default_content(event_type: str, extra: dict) -> str:
        """Generate a human-readable default from the event type + fields."""
        template = _DEFAULT_CONTENT.get(event_type, event_type.replace("_", " ").title())
        try:
            return template.format_map({**extra, "event_type": event_type})
        except (KeyError, ValueError):
            return template
