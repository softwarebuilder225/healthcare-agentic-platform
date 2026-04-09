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

from common.models.my_trials.chat_models import MessageType
from common.utils.utils_websocket import websocket_manager, Message

logger = logging.getLogger(__name__)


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
    ) -> None:
        self._org_id = org_id
        self._user_id = user_id
        self._job_id = job_id
        self._action = action
        self._conversation_id = conversation_id
        self._seq = 0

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
        # 1. WebSocket broadcast (always — real-time delivery to live tabs)
        # Strip keys the writer owns to avoid duplicate-keyword TypeError
        clean = {k: v for k, v in extra.items() if k not in ("action", "job_id")}
        ws_msg = Message(
            type=event_type,
            action=self._action,
            job_id=self._job_id,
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

        # 2. Redis ConversationCache (only if conversation context exists)
        if self._conversation_id:
            display = content or self._default_content(event_type, extra)
            await self._write_to_cache(event_type, display, extra)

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

    @staticmethod
    def _default_content(event_type: str, extra: dict) -> str:
        """Generate a human-readable default from the event type + fields."""
        template = _DEFAULT_CONTENT.get(event_type, event_type.replace("_", " ").title())
        try:
            return template.format_map({**extra, "event_type": event_type})
        except (KeyError, ValueError):
            return template
