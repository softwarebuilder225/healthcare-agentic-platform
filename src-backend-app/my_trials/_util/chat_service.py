"""
Simplified ChatService - Focused on core conversation management

ARCHITECTURE:
This service handles all conversation and message operations for deliverable section chats.
It uses utility functions for database operations and Redis for agent configuration caching.

DESIGN PRINCIPLES:
1. Single Responsibility: Manages conversations and messages only
2. Dependency Injection: Takes db_session, user_id, deliverable_id
3. Utility Functions: Delegates DB operations to utils_conversation.py
4. Redis Caching: Zero DB queries for agent configurations
5. Clear API: Simple, predictable method names
6. Background Summarization: Automatic conversation summaries when needed

METHODS OVERVIEW:

CONVERSATION LIFECYCLE:
- get_or_create_conversation(): Entry point, get latest or create new
- get_conversation_messages(): Get messages with pagination
- get_conversations_for_section(): List all conversations for a section

MESSAGE HANDLING:
- send_message(): Simple, returns complete response (no streaming)
- send_message_streaming(): Basic streaming, yields response chunks
- send_message_with_tools_streaming_using_ag_ui(): Advanced streaming with tool calls and thinking deltas ⭐

CONVERSATION SUMMARIZATION:
All message methods automatically trigger background summarization when:
- Token count exceeds 80% of context window
- Runs asynchronously (non-blocking)
- Creates ConversationSummary records
- Resets token count to summary size

WHICH METHOD TO USE:

For REST API:
✅ send_message() - Simple, complete response

For basic streaming:
✅ send_message_streaming() - Chunks of response

For advanced WebSocket with tool visibility:
✅ send_message_with_tools_streaming_using_ag_ui() - Shows thinking, tools, output

PERFORMANCE:
All methods use Redis-cached agent configurations:
- Default configs: Loaded at startup, cached 24h
- Section-specific configs: Loaded on-demand, cached 24h
- Result: ZERO DB queries for agent config during chat!

Uses utility functions from utils_conversation.py and utils_section_agents.py
"""
from typing import Dict, Any, Optional, List, AsyncGenerator, Callable
from datetime import datetime, timezone
import json
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import HTTPException
from pydantic_ai import UsageLimits

from my_trials._util.utils_section_agents import (
    get_section_uq_id_from_section_id,
    get_latest_conversation_for_section
)
from my_trials._util.utils_conversation import (
    get_conversation_by_id,
    create_conversation,
    build_message,
    build_turn_messages,
    commit_turn,
    TurnPart,
    get_messages_paginated,
    validate_conversation_access
)
from my_trials._util.cached_agent_service            import cached_agent_service
from my_trials._util.utils_conversation_summary      import trigger_background_summarization

from common.utils.utils_logging             import logger, log_agent_result
from common.utils.util_ml                   import build_model_settings
from common.models.my_trials.chat_models import MessageType
from common.cache.conversation_cache import ConversationCache, message_to_cache_dict, SESS_SCORE_OFFSET


def _format_tool_result_for_display(raw_tool_name: str, result_str: str) -> str:
    """
    Transform raw tool results into user-friendly display strings.

    Only transforms tools that return structured JSON (get_knowledge_context,
    read_scratchpad). All other tools already return human-readable strings
    and pass through unchanged.

    The agent still receives the raw data through pydantic-ai events —
    this only affects what gets stored in TurnPart → Redis/DB → frontend.
    """
    if not result_str:
        return result_str

    if raw_tool_name == "get_knowledge_context":
        try:
            results = json.loads(result_str)
            if not isinstance(results, list) or not results:
                return "No relevant sources found."
            lines = [f"Found {len(results)} source(s):"]
            for item in results:
                title = item.get("title", "Untitled")
                # Truncate long titles
                if len(title) > 120:
                    title = title[:117] + "…"
                # Add identifier — prefer NCT ID, fall back to source type
                nct = item.get("nct_id")
                source = item.get("source_type") or item.get("file_name")
                tag = f" ({nct})" if nct else (f" ({source})" if source else "")
                lines.append(f"  • {title}{tag}")
            return "\n".join(lines)
        except (json.JSONDecodeError, TypeError):
            return result_str

    if raw_tool_name == "read_scratchpad":
        try:
            data = json.loads(result_str) if isinstance(result_str, str) else result_str
            if isinstance(data, dict) and "error" in data:
                return data["error"]
            if not isinstance(data, dict) or "key" not in data:
                return result_str

            key = data["key"]
            value = data.get("value")

            if value is None:
                return f"{key}: (empty)"

            # Unwrap nested {"value": ...} pattern from scratchpad storage
            if isinstance(value, dict) and "value" in value and len(value) == 1:
                value = value["value"]

            # List values — render as bullet points
            if isinstance(value, list):
                if not value:
                    return f"{key}: (empty list)"
                lines = [f"{key}:"]
                for item in value:
                    text = str(item)
                    if len(text) > 150:
                        text = text[:147] + "…"
                    lines.append(f"  • {text}")
                return "\n".join(lines)

            # Dict values — render as key: value pairs
            if isinstance(value, dict):
                if not value:
                    return f"{key}: (empty)"
                lines = [f"{key}:"]
                for k, v in value.items():
                    v_str = str(v)
                    if len(v_str) > 120:
                        v_str = v_str[:117] + "…"
                    lines.append(f"  • {k}: {v_str}")
                return "\n".join(lines)

            # Scalar values
            return f"{key}: {value}"
        except (json.JSONDecodeError, TypeError):
            return result_str

    if raw_tool_name == "display_follow_up_questions":
        try:
            data = json.loads(result_str) if isinstance(result_str, str) else result_str
            questions = data.get("questions", []) if isinstance(data, dict) else []
            if not questions:
                return "Follow-up questions generated."
            lines = ["Suggested follow-up questions:"]
            for q in questions:
                lines.append(f"  • {q}")
            return "\n".join(lines)
        except (json.JSONDecodeError, TypeError):
            return result_str

    # All other tools — pass through unchanged
    return result_str


class ChatService:
    """Simplified chat service focused on conversation management"""
    
    def __init__(self, db_session: AsyncSession, user_id: int, deliverable_id: int, org_id: Optional[int] = None):
        """
        Initialize ChatService

        Args:
            db_session: Database session
            user_id: User ID for authorization
            deliverable_id: Deliverable ID for scope
            org_id: Organization ID (needed for generate orchestrator pipeline tools)
        """
        self.db_session = db_session
        self.user_id = user_id
        self.deliverable_id = deliverable_id
        self.org_id = org_id

    async def get_or_create_conversation(
        self,
        section_id: int,
        force_new: bool = False,
        title: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Get latest conversation or create new one
        
        Args:
            section_id: Section ID
            force_new: Force creation of new conversation
            title: Optional custom title
            
        Returns:
            Dict with conversation_id, is_new flag, and basic conversation data
        """
        # Try to get existing conversation if not forcing new
        if not force_new:
            existing = await get_latest_conversation_for_section(
                self.db_session, self.deliverable_id, self.user_id, section_id
            )
            if existing:
                return {
                    "conversation_id": existing.id,
                    "is_new": False,
                    "title": existing.title,
                    "status": existing.status.value if hasattr(existing.status, 'value') else existing.status,
                    "message_count": existing.message_count,
                    "chat_metadata": existing.chat_metadata or {},
                }

        # Resolve section identity and agent from section row
        from sqlalchemy import select as _select
        from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialSection
        _sec_stmt = _select(MyTrialSection.section_name, MyTrialSection.section_description, MyTrialSection.section_uq_id, MyTrialSection.agent_id).where(MyTrialSection.id == section_id)
        _sec_result = await self.db_session.execute(_sec_stmt)
        _sec_row = _sec_result.first()
        section_name = _sec_row.section_name if _sec_row and _sec_row.section_name else "Section"
        section_description = _sec_row.section_description if _sec_row else None
        section_uq_id = _sec_row.section_uq_id if _sec_row else None
        agent_id = _sec_row.agent_id if _sec_row else None
        if not agent_id:
            raise HTTPException(
                status_code=404,
                detail=f"No agent configured for section {section_id}"
            )
        conversation_title = title or f"{section_name} Development"

        conversation = await create_conversation(
            self.db_session,
            user_id=self.user_id,
            deliverable_id=self.deliverable_id,
            section_id=section_id,
            agent_id=agent_id,
            title=conversation_title,
            status='initializing'  # Set status to prevent duplicate initialization
        )
        
        # ⭐ COMMIT NOW- This makes the conversation visible to other requests
        # This prevents duplicate creation if user refreshes during initialization
        await self.db_session.commit()
        
        # Send initial greeting message
        try:
            await self._send_initial_message(conversation.id, section_id, section_name, section_description, section_uq_id, agent_id)
            
            # Mark conversation as active now that initialization is complete
            from sqlalchemy import update
            from common.sqlalchemy_models.my_trials._agent.chat import Conversation
            await self.db_session.execute(
                update(Conversation)
                .where(Conversation.id == conversation.id)
                .values(status='active')
            )
            
            # Commit status change
            await self.db_session.commit()

            # Warm Redis with the initial greeting so subsequent tab opens
            # are served from cache without a DB query.
            try:
                from common.cache.redis_config import get_redis_client
                _redis = await get_redis_client()
                if _redis:
                    _cache = ConversationCache(_redis)
                    _result = await get_messages_paginated(
                        self.db_session, conversation.id, limit=1
                    )
                    _meta = {
                        "status": "active",
                        "title": conversation.title,
                        "message_count": 1,
                        "total_tokens": 0,
                        "section_id": section_id,
                        "user_id": self.user_id,
                        "deliverable_id": self.deliverable_id,
                        "agent_id": agent_id,
                    }
                    await _cache.warm_from_db(
                        conversation.id, _meta, _result.get("messages", [])
                    )
            except Exception as _warm_err:
                logger.warning(
                    "Failed to warm Redis for new conversation %d: %s",
                    conversation.id, _warm_err,
                )
            
        except Exception as e:
            logger.error(f"Failed to initialize conversation {conversation.id}: {e}")
            
            # Don't rollback - conversation already created and committed
            # Just mark as active so user can retry
            from sqlalchemy import update
            from common.sqlalchemy_models.my_trials._agent.chat import Conversation
            await self.db_session.execute(
                update(Conversation)
                .where(Conversation.id == conversation.id)
                .values(status='active')
            )
            await self.db_session.commit()
            
            # Re-raise to let handler deal with it
            raise
        
        return {
            "conversation_id": conversation.id,
            "is_new": True,
            "title": conversation.title,
            "status": conversation.status.value if hasattr(conversation.status, 'value') else conversation.status,
            "message_count": 1  # Initial greeting
        }

    async def get_conversation_messages(
        self,
        conversation_id: int,
        limit: int = 50,
        before_timestamp: Optional[datetime] = None
    ) -> Dict[str, Any]:
        """
        Get conversation messages with pagination.

        Redis-first for the initial load (before_timestamp=None):
          - Cache hit  → return from Redis sorted set (no DB query).
          - Cache miss → load from DB, warm Redis, return DB result.
        Pagination (before_timestamp set) always goes to DB so that older
        messages outside the Redis window are still accessible.
        """
        # Validate access (lightweight DB row check)
        await validate_conversation_access(
            self.db_session, conversation_id, self.user_id
        )

        # --- Redis-first path (initial / most-recent load only) ---
        if before_timestamp is None:
            try:
                from common.cache.redis_config import get_redis_client
                redis = await get_redis_client()
                if redis:
                    cache = ConversationCache(redis)
                    cached = await cache.get_messages(conversation_id, limit=limit)
                    if cached is not None:
                        logger.debug(
                            "get_conversation_messages(%d): Redis hit (%d msgs)",
                            conversation_id, len(cached.get("messages", [])),
                        )
                        return cached
            except Exception as _cache_err:
                logger.warning(
                    "get_conversation_messages(%d): Redis read failed, falling back to DB: %s",
                    conversation_id, _cache_err,
                )

        # --- DB fallback ---
        result = await get_messages_paginated(
            self.db_session, conversation_id, limit, before_timestamp
        )

        # Warm Redis on initial-load miss so subsequent accesses are cache hits
        if before_timestamp is None:
            try:
                from common.cache.redis_config import get_redis_client
                redis = await get_redis_client()
                if redis:
                    cache = ConversationCache(redis)
                    conv = await get_conversation_by_id(self.db_session, conversation_id)
                    if conv:
                        meta = {
                            "status": conv.status.value if hasattr(conv.status, "value") else str(conv.status),
                            "title": conv.title,
                            "message_count": conv.message_count,
                            "total_tokens": conv.total_tokens or 0,
                            "section_id": conv.section_id,
                            "user_id": conv.user_id,
                            "deliverable_id": conv.deliverable_id,
                            "agent_id": conv.agent_id,
                        }
                        await cache.warm_from_db(
                            conversation_id, meta, result.get("messages", [])
                        )
            except Exception as _warm_err:
                logger.warning(
                    "get_conversation_messages(%d): Redis warm failed: %s",
                    conversation_id, _warm_err,
                )

        return result

    async def send_message_with_tools_streaming_using_ag_ui(
        self,
        conversation_id: int,
        message: str,
        metadata: Optional[Dict[str, Any]] = None,
        event_buffer=None,  # Optional ChatEventBuffer — passed in by WS handler
        direct_ws_send=None,  # Optional async callable(event_dict) for direct WS forwarding of specialist deltas
        data_hub_ids: Optional[List[int]] = None,
        kb_ids: Optional[List[int]] = None,
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """
        Stream an agent response using the AG UI adapter protocol.

        Architecture
        ------------
        * AGUIAdapter converts the pydantic-ai streaming run into SSE events
          that the frontend understands (TEXT_DELTA, TOOL_CALL_START, etc.).
        * Specialist sub-agents stream their chunks in real time via the
          ws_send callback injected into OrchestratorDeps, bypassing the
          AGUIAdapter body_iterator.
        * All events are accumulated in memory while streaming so that a
          single atomic commit() persists everything at the end.
        * The Redis event_buffer (supplied by the WS handler) receives every
          yielded event for in-flight replay on client reconnect.

        Yields
        ------
        AG-UI event dicts, e.g.:
          {"type": "TEXT_MESSAGE_CONTENT", "delta": "…"}
          {"type": "TOOL_CALL_START", "toolCallName": "…"}
          {"type": "done", "content": "", "metadata": {…}}
          {"type": "error", "content": "…", "metadata": {…}}
        """
        import json
        from starlette.requests import Request
        from _agents._orchestrator import create_orchestrator_with_config
        from _agents._constants import ORCHESTRATOR_UTILITY_TOOL_NAMES, TOOL_NAME_FOLLOW_UP_QUESTIONS, COMMON_TOOL_DISPLAY_NAMES
        from _agents.utils_citations import extract_inline_citations
        from my_trials._util.utils_knowledge_base import KnowledgeBaseService
        from pydantic_ai.ui.ag_ui import AGUIAdapter

        conversation = await validate_conversation_access(
            self.db_session, conversation_id, self.user_id
        )
        section_uq_id = conversation.section.section_uq_id if conversation.section else None

        config = await cached_agent_service.get_agent_config(
            conversation.section.agent_id, self.db_session
        )

        # Build lookup: tool_name/agent_name → friendly display label (for AG-UI events)
        _agent_tools = await cached_agent_service.get_agent_tools(
            conversation.section.agent_id, self.db_session
        )
        tool_display_names: Dict[str, str] = {
            t.tool_name: t.display_name
            for t in _agent_tools
            if t.display_name
        }
        # Include sub-agent display names so SUBAGENT events get friendly labels
        _sub_agents = await cached_agent_service.get_agent_sub_agents(
            conversation.section.agent_id, self.db_session
        )
        for sa in _sub_agents:
            if sa.display_name:
                tool_display_names[sa.agent_type] = sa.display_name
        # Add display names for code-registered tools (kb_search, scratchpad, etc.)
        tool_display_names.update(COMMON_TOOL_DISPLAY_NAMES)

        kb_service = KnowledgeBaseService(
            self.db_session,
            deliverable_id=self.deliverable_id,
            section_id=conversation.section_id,
        )

        # Accumulation state ------------------------------------------------
        assistant_text = ""
        agent_parts: List[TurnPart] = []          # thinking + specialist tool calls/results
        _thinking_chunks: List[str] = []           # buffer for the current thinking block
        _current_text_chunks: List[str] = []       # buffer for the current text segment (between tool calls)
        tool_call_id_to_name: Dict[str, str] = {}   # tc_id → display name
        tool_call_id_to_raw: Dict[str, str] = {}    # tc_id → raw tool name
        follow_up_tool_call_id: Optional[str] = None
        follow_up_args_buffer = ""
        output_token_count: Optional[int] = None
        _run_usage: list = []  # populated by on_complete callback

        async def _on_complete(result) -> None:
            """Capture token usage from the completed agent run."""
            try:
                usage = result.usage()
                _run_usage.append(usage)
                logger.info(
                    "Run usage: input=%s output=%s requests=%s",
                    usage.input_tokens, usage.output_tokens, usage.requests,
                )
            except Exception as exc:
                logger.warning("Failed to capture run usage: %s", exc)

        # Helper: flush a completed block to Redis so a mid-stream refresh
        # shows already-finished thinking blocks, tool calls, and tool results
        # — not just the raw event buffer deltas.
        _flush_seq_counter = 0  # monotonically increasing within this turn

        async def _flush_part_to_redis(part: TurnPart) -> None:
            nonlocal _flush_seq_counter
            if _cache_ref is None:
                return
            try:
                _flush_seq_counter += 1
                cache_dict = {
                    "id": None,
                    "type": "message",
                    "role": "agent",
                    "content": part.content or "",
                    "message_type": part.message_type,
                    "created_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
                    "token_count": None,
                    "metadata": {},
                    "turn_group_id": _turn_group_id,
                    "tool_name": part.tool_name,
                    "sequence_order": _flush_seq_counter,
                }
                await _cache_ref.add_message(conversation_id, cache_dict)
                part._flushed_to_redis = True
                part._flushed_cache_dict = cache_dict
            except Exception:
                pass  # Best-effort — don't break streaming

        async def _seal_text_segment() -> None:
            """Seal the current text buffer into a separate AGENT_TEXT row.

            Called whenever the agent is about to invoke a tool so that the
            text written before the tool call gets its own DB/Redis row with
            the correct sequence_order — preserving the interleaved order seen
            during streaming on a page refresh.
            """
            if not _current_text_chunks:
                return
            seg_text = "".join(_current_text_chunks)
            _current_text_chunks.clear()
            seg_part = TurnPart(message_type=MessageType.AGENT_TEXT, content=seg_text)
            agent_parts.append(seg_part)
            await _flush_part_to_redis(seg_part)

        # ws_send callback --------------------------------------------------
        # Specialist sub-agents and delegated sub-agents call this to stream
        # their output in real time. We accumulate each event as a TurnPart
        # for DB storage. tool_name/agent_name is stored as the friendly
        # display name (falls back to raw id).
        _streamed_capability_tools: set = set()  # display names whose deltas were forwarded
        # Resolve utility tool raw names → display names so the check at
        # TOOL_CALL_RESULT time compares apples-to-apples (both display names).
        _utility_display_names: set = {
            tool_display_names.get(raw, raw) for raw in ORCHESTRATOR_UTILITY_TOOL_NAMES
        }

        async def _ws_send(event: dict) -> None:
            nonlocal assistant_text
            event_type = event.get("type")

            # --- Specialist tool events ---
            if event_type == "SPECIALIST_TOOL_CALL":
                raw_name = event.get("tool_name")
                await _seal_text_segment()  # flush orchestrator text before specialist runs
                part = TurnPart(
                    message_type=MessageType.TOOL_CALL,
                    content=event.get("query", ""),
                    tool_name=tool_display_names.get(raw_name, raw_name),
                )
                agent_parts.append(part)
                await _flush_part_to_redis(part)
            elif event_type == "SPECIALIST_TEXT_DELTA":
                raw_name = event.get("tool_name")
                display_name = tool_display_names.get(raw_name, raw_name)
                delta = event.get("delta", "")
                if delta:
                    assistant_text += delta
                    _current_text_chunks.append(delta)  # specialist text flows into current segment
                    _streamed_capability_tools.add(display_name)
                    if direct_ws_send:
                        await direct_ws_send({"type": "TEXT_MESSAGE_CONTENT", "delta": delta})
            elif event_type == "SPECIALIST_TOOL_RESULT":
                raw_name = event.get("tool_name")
                part = TurnPart(
                    message_type=MessageType.TOOL_RESULT,
                    content=event.get("content", ""),
                    tool_name=tool_display_names.get(raw_name, raw_name),
                )
                agent_parts.append(part)
                await _flush_part_to_redis(part)

            # --- Sub-agent delegation events ---
            elif event_type == "SUBAGENT_TOOL_CALL":
                agent_name = event.get("agent_name", "")
                display_name = tool_display_names.get(agent_name, agent_name)
                await _seal_text_segment()  # flush orchestrator text before sub-agent runs
                part = TurnPart(
                    message_type=MessageType.TOOL_CALL,
                    content=event.get("query", ""),
                    tool_name=display_name,
                )
                agent_parts.append(part)
                await _flush_part_to_redis(part)
            elif event_type == "SUBAGENT_TEXT_DELTA":
                agent_name = event.get("agent_name", "")
                display_name = tool_display_names.get(agent_name, agent_name)
                delta = event.get("delta", "")
                if delta:
                    assistant_text += delta
                    _current_text_chunks.append(delta)  # sub-agent text flows into current segment
                    _streamed_capability_tools.add(display_name)
                    if direct_ws_send:
                        await direct_ws_send({"type": "TEXT_MESSAGE_CONTENT", "delta": delta})
            elif event_type == "SUBAGENT_TOOL_RESULT":
                agent_name = event.get("agent_name", "")
                display_name = tool_display_names.get(agent_name, agent_name)
                part = TurnPart(
                    message_type=MessageType.TOOL_RESULT,
                    content=event.get("content", ""),
                    tool_name=display_name,
                )
                agent_parts.append(part)
                await _flush_part_to_redis(part)

        # Build orchestrator with ws_send -----------------------------------
        # Pass user_message for adaptive tool loading (Haiku pre-classification)
        from _agents._orchestrator import estimate_output_budget
        agent, deps, query_intent = await create_orchestrator_with_config(
            config=config,
            db_session=self.db_session,
            deliverable_id=self.deliverable_id,
            section_id=conversation.section_id,
            section_uq_id=section_uq_id,
            conversation_id=conversation_id,
            knowledge_base_service=kb_service,
            ws_send=_ws_send,
            user_message=message,
            data_hub_ids=data_hub_ids,
            kb_ids=kb_ids,
            user_id=self.user_id,
            org_id=self.org_id,
        )

        _scratchpad_ref = deps.scratchpad

        # Dynamic output token budgeting based on intent classification
        needs_specialist = query_intent.needs_specialist if query_intent else True
        output_budget = estimate_output_budget(
            message, needs_specialist, default_max=config.max_output_tokens or 8000,
        )

        usage_limits = UsageLimits(tool_calls_limit=10)
        model_settings = build_model_settings(
            model_path=config.model_path,
            max_output_tokens=output_budget,
            temperature=config.temperature,
            thinking_budget_tokens=config.thinking_budget_tokens,
        )
        logger.info(
            "Running agent max_output_tokens=%s (budget=%s) temperature=%s thinking=%s specialist=%s",
            config.max_output_tokens,
            output_budget,
            model_settings.get("temperature"),
            config.thinking_budget_tokens or "off",
            needs_specialist,
        )

        # Write the user message to Redis immediately so it is visible to all
        # tabs before streaming starts.  A synchronous DB commit is no longer
        # needed here — DB persistence happens asynchronously in _bg_persist_turn
        # after streaming completes.
        import uuid as _uuid_mod
        import datetime as _dt
        from common.utils.util_ml import estimate_appr_token_count
        _turn_group_id = str(_uuid_mod.uuid4())
        _user_token_count = estimate_appr_token_count(message)
        _user_msg_dict = {
            "id": None,  # assigned after background DB persist
            "type": "message",
            "role": "user",
            "content": message,
            "message_type": MessageType.USER_INPUT,
            "created_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
            "token_count": _user_token_count,
            "metadata": {},
            "turn_group_id": _turn_group_id,
            "tool_name": None,
            "sequence_order": 0,
        }
        _redis_write_ok = False
        _cache_ref: Optional[ConversationCache] = None
        try:
            from common.cache.redis_config import get_redis_client
            _redis_client = await get_redis_client()
            if _redis_client:
                _cache_ref = ConversationCache(_redis_client)

                # If Redis is cold for this conversation (no meta), warm from DB
                # first so the full history is available before we append the new message.
                _meta = await _cache_ref.get_meta(conversation_id)
                if _meta is None:
                    conv = await get_conversation_by_id(self.db_session, conversation_id)
                    if conv:
                        existing_msgs = await get_messages_paginated(
                            self.db_session, conversation_id, limit=200, before_timestamp=None,
                        )
                        meta_fields = {
                            "status": conv.status.value if hasattr(conv.status, "value") else str(conv.status),
                            "title": conv.title,
                            "message_count": conv.message_count,
                            "total_tokens": conv.total_tokens or 0,
                            "section_id": conv.section_id,
                            "user_id": conv.user_id,
                            "deliverable_id": conv.deliverable_id,
                            "agent_id": conv.agent_id,
                        }
                        await _cache_ref.warm_from_db(
                            conversation_id, meta_fields, existing_msgs.get("messages", []),
                        )
                        logger.info(
                            "Warmed Redis for conversation %d (%d messages from DB)",
                            conversation_id, len(existing_msgs.get("messages", [])),
                        )

                _redis_write_ok = await _cache_ref.add_message(conversation_id, _user_msg_dict)
                if _redis_write_ok:
                    await _cache_ref.update_status(conversation_id, "in_progress")
        except Exception as _cache_write_err:
            logger.warning("Could not write user message to Redis: %s", _cache_write_err)

        if not _redis_write_ok:
            # Redis unavailable — fall back to eager synchronous DB commit
            logger.info(
                "Redis unavailable for conversation %d — falling back to eager DB commit",
                conversation_id,
            )
            from common.sqlalchemy_models.my_trials._agent.chat import Conversation as _Conversation
            _user_msg_obj = await build_message(
                conversation_id=conversation_id,
                role="user",
                content=message,
                model_id=config.model_id,
                message_type=MessageType.USER_INPUT,
                sequence_order=0,
                turn_group_id=_turn_group_id,
            )
            self.db_session.add(_user_msg_obj)
            await self.db_session.execute(
                _Conversation.__table__.update()
                .where(_Conversation.__table__.c.id == conversation_id)
                .values(message_count=_Conversation.__table__.c.message_count + 1)
            )
            await self.db_session.commit()

        # AGUIAdapter request -----------------------------------------------
        messages_payload = [{"id": f"msg-{conversation_id}", "role": "user", "content": message}]
        payload_bytes = json.dumps({
            "threadId": str(conversation_id),
            "runId": f"run-{conversation_id}",
            "messages": messages_payload,
            "state": {},
            "tools": [],
            "context": [],
            "forwardedProps": {},
        }).encode("utf-8")

        async def receive():
            return {"type": "http.request", "body": payload_bytes, "more_body": False}

        request = Request(
            scope={
                "type": "http",
                "method": "POST",
                "path": "/",
                "headers": [(b"content-type", b"application/json")],
            },
            receive=receive,
        )

        try:
            response = await AGUIAdapter.dispatch_request(
                request,
                agent=agent,
                deps=deps,
                model_settings=model_settings,
                usage_limits=usage_limits,
                on_complete=_on_complete,
            )

            sse_buffer = ""

            async for chunk in response.body_iterator:
                text = chunk.decode("utf-8") if isinstance(chunk, bytes) else str(chunk)
                sse_buffer += text

                while "\n\n" in sse_buffer:
                    raw_event, sse_buffer = sse_buffer.split("\n\n", 1)

                    for line in raw_event.splitlines():
                        if not line.startswith("data:"):
                            continue
                        payload = line.removeprefix("data:").strip()
                        if not payload:
                            continue
                        try:
                            event = json.loads(payload)
                        except json.JSONDecodeError:
                            logger.debug("Incomplete JSON in SSE stream, buffering")
                            continue

                        event_type = event.get("type")

                        if event_type not in ("TEXT_MESSAGE_CONTENT", "THINKING_TEXT_MESSAGE_CONTENT"):
                            logger.info("Event: %s | keys: %s", event_type, list(event.keys()))

                        # Accumulate final response text
                        if event_type in ("TEXT_DELTA", "TEXT_MESSAGE_CONTENT", "text-delta", "message-delta"):
                            delta = event.get("delta", "") or event.get("content", "")
                            if delta:
                                assistant_text += delta
                                _current_text_chunks.append(delta)

                        # Track tool call id → display name (friendly label stored in DB)
                        elif event_type == "TOOL_CALL_START":
                            tc_id = event.get("toolCallId")
                            tc_name = event.get("toolCallName", "")
                            display_name = tool_display_names.get(tc_name, tc_name)
                            if tc_id:
                                tool_call_id_to_name[tc_id] = display_name
                                tool_call_id_to_raw[tc_id] = tc_name
                            # Always inject display name for all tool calls
                            if tc_name:
                                event = {**event, "toolCallDisplayName": display_name}
                            if tc_name == TOOL_NAME_FOLLOW_UP_QUESTIONS:
                                follow_up_tool_call_id = tc_id
                                follow_up_args_buffer = ""
                            else:
                                # Seal any accumulated text so it gets its own row BEFORE
                                # the tool call — preserving interleaved order on refresh.
                                await _seal_text_segment()
                                part = TurnPart(
                                    message_type=MessageType.TOOL_CALL,
                                    content=event.get("toolCallName", ""),
                                    tool_name=display_name,
                                )
                                agent_parts.append(part)
                                await _flush_part_to_redis(part)

                        # Tool results: persist all tool results to agent_parts for DB storage.
                        # Frontend decides how to render each tool's output based on tool name.
                        elif event_type == "TOOL_CALL_RESULT":
                            tc_id = event.get("toolCallId")
                            tool_result = event.get("content")
                            tool_name = tool_call_id_to_name.get(tc_id or "", "")
                            if tool_name:
                                event = {**event, "toolCallDisplayName": tool_name}

                            result_str = ""
                            if isinstance(tool_result, str):
                                result_str = tool_result
                            elif tool_result is not None:
                                result_str = json.dumps(tool_result, default=str)

                            if tool_name:
                                raw_name = tool_call_id_to_raw.get(tc_id or "", "")
                                display_content = _format_tool_result_for_display(
                                    raw_name, result_str,
                                )
                                part = TurnPart(
                                    message_type=MessageType.TOOL_RESULT,
                                    content=display_content,
                                    tool_name=tool_name,
                                )
                                agent_parts.append(part)
                                await _flush_part_to_redis(part)
                                # Also rewrite the forwarded event so the frontend sees
                                # formatted content during streaming (not just in DB).
                                if display_content != result_str:
                                    event = {**event, "content": display_content}

                            # Non-streamed tool results: also emit as inline text
                            if (
                                tool_name not in _streamed_capability_tools
                                and tool_name not in _utility_display_names
                                and result_str
                            ):
                                assistant_text += result_str
                                yield {"type": "TEXT_MESSAGE_CONTENT", "delta": result_str}
                                logger.info("Streamed tool result '%s': %d chars", tool_name, len(result_str))

                        # Accumulate follow-up question args
                        elif event_type == "TOOL_CALL_ARGS":
                            if follow_up_tool_call_id and event.get("toolCallId") == follow_up_tool_call_id:
                                follow_up_args_buffer += event.get("delta", "")

                        # Seal completed text message into its own Redis row so a
                        # mid-stream refresh shows in-progress text, not a blank screen.
                        elif event_type == "TEXT_MESSAGE_END":
                            await _seal_text_segment()

                        # Accumulate thinking deltas
                        elif event_type == "THINKING_TEXT_MESSAGE_CONTENT":
                            delta = event.get("delta", "")
                            if delta:
                                _thinking_chunks.append(delta)

                        elif event_type == "THINKING_END":
                            if _thinking_chunks:
                                part = TurnPart(
                                    message_type=MessageType.AGENT_THINKING,
                                    content="".join(_thinking_chunks),
                                )
                                agent_parts.append(part)
                                await _flush_part_to_redis(part)
                                _thinking_chunks.clear()

                        yield event

            # Flush any trailing thinking block
            if _thinking_chunks:
                agent_parts.append(TurnPart(
                    message_type=MessageType.AGENT_THINKING,
                    content="".join(_thinking_chunks),
                ))
                _thinking_chunks.clear()

            # Apply token counts from completed run.
            # If the model doesn't report output_tokens (e.g., some Bedrock models),
            # estimate from the accumulated text to keep conversation token accounting accurate.
            if _run_usage:
                usage = _run_usage[0]
                output_token_count = usage.output_tokens or None

            if not output_token_count and assistant_text:
                from common.utils.util_ml import estimate_appr_token_count
                output_token_count = estimate_appr_token_count(assistant_text)
                logger.info("Output tokens estimated from text: %d", output_token_count)

            logger.info("Streaming complete: %d chars accumulated, output_tokens=%s", len(assistant_text), output_token_count)

            # Extract follow-up questions
            follow_up_questions: List[str] = []
            if follow_up_tool_call_id and follow_up_args_buffer:
                try:
                    follow_up_questions = json.loads(follow_up_args_buffer).get("questions", [])
                    logger.info("Extracted %d follow-up question(s)", len(follow_up_questions))
                except json.JSONDecodeError as exc:
                    logger.error("Failed to parse follow_up_questions: %s", exc)

            # Extract inline citations from the full accumulated text (for references metadata).
            # Use only the last text segment (after the last tool call) as the agent_final content
            # — all earlier text segments are already stored as AGENT_TEXT rows in agent_parts.
            extracted_references = []
            if assistant_text:
                _, extracted_references = extract_inline_citations(assistant_text)

            last_segment = "".join(_current_text_chunks)
            _current_text_chunks.clear()
            if last_segment:
                last_segment, _ = extract_inline_citations(last_segment)

            # Empty last_segment is valid when TEXT_MESSAGE_END already sealed all
            # text into AGENT_TEXT parts during streaming. build_turn_messages
            # handles the empty case by promoting the last AGENT_TEXT to AGENT_FINAL.
            final_message = last_segment.strip()
            metadata_dict = {
                "references_list": extracted_references,
                "follow_up_questions": follow_up_questions,
            }

            # Build turn messages (in-memory, not yet in DB) ----------------
            turn_messages = build_turn_messages(
                conversation_id=conversation_id,
                user_content=message,
                model_id=config.model_id,
                agent_parts=agent_parts,
                final_text=final_message,
                final_metadata=metadata_dict,
                final_token_count=output_token_count,
                turn_group_id=_turn_group_id,
                include_user_message=False,
            )

            # Write agent turn to Redis immediately so all tabs see the
            # completed response before any DB round-trip.
            # Skip parts already flushed during streaming (via _flush_part_to_redis)
            # to avoid duplicate entries in the Redis sorted set.
            if _cache_ref is not None:
                try:
                    # Fix up promoted parts: build_turn_messages changes the
                    # ConversationMessage type (e.g. AGENT_TEXT → AGENT_FINAL) but
                    # not the original TurnPart. At most one part is ever promoted,
                    # so break immediately after finding it.
                    for part, msg in zip(agent_parts, turn_messages):
                        if (part._flushed_to_redis
                                and part._flushed_cache_dict
                                and part.message_type != msg.message_type):
                            await _cache_ref.replace_message(
                                conversation_id, part._flushed_cache_dict, message_to_cache_dict(msg),
                            )
                            break

                    # Write parts not yet in Redis. Parts already flushed during
                    # streaming are skipped to avoid duplicates.
                    unflushed_cache_dicts = [
                        message_to_cache_dict(m)
                        for idx, m in enumerate(turn_messages)
                        if not (idx < len(agent_parts) and agent_parts[idx]._flushed_to_redis)
                    ]
                    if unflushed_cache_dicts:
                        await _cache_ref.add_messages_bulk(conversation_id, unflushed_cache_dicts)
                    await _cache_ref.update_status(conversation_id, "active")
                except Exception as _turn_cache_err:
                    logger.warning(
                        "Failed to write turn messages to Redis for conversation %d: %s",
                        conversation_id, _turn_cache_err,
                    )

            # Persist to DB asynchronously (non-blocking background task).
            # Also clears the Redis messages cache so the next load re-warms
            # from DB (all messages get real primary-key IDs).
            # Background summarisation is triggered from inside the task
            # AFTER the commit succeeds.
            import asyncio as _asyncio
            _asyncio.create_task(
                self._bg_persist_turn(
                    conversation_id=conversation_id,
                    messages_data=[
                        {
                            "conversation_id": m.conversation_id,
                            "role": m.role,
                            "content": m.content,
                            "model_id": m.model_id,
                            "message_type": m.message_type,
                            "sequence_order": m.sequence_order,
                            "turn_group_id": m.turn_group_id,
                            "tool_name": m.tool_name,
                            "token_count": m.token_count,
                            "additional_metadata": m.additional_metadata or {},
                        }
                        for m in turn_messages
                    ],
                    user_message_data={
                        "conversation_id": conversation_id,
                        "role": "user",
                        "content": message,
                        "model_id": config.model_id,
                        "message_type": MessageType.USER_INPUT,
                        "sequence_order": 0,
                        "turn_group_id": _turn_group_id,
                        "tool_name": None,
                        "token_count": _user_token_count,
                        "additional_metadata": {},
                    } if _redis_write_ok else None,  # Only pass if not already in DB
                    event_buffer_key=f"chat:stream:{conversation_id}",
                    deliverable_id=self.deliverable_id,
                    section_id=conversation.section_id,
                    scratchpad=deps.scratchpad,
                    user_message=message,
                    assistant_text=assistant_text,
                    data_hub_ids=data_hub_ids,
                    kb_ids=kb_ids,
                )
            )

            # Write full attached-files rendering data to Redis conversation meta.
            # DB stores IDs-only (in _bg_persist_turn); Redis stores the full rendering
            # payload (title, file_type, summary, etc.) so the frontend can render
            # attached files on page refresh without a DB join.
            # Accumulative: merges new files with previously cached ones (dedup by ref).
            if deps.attached_files and deps.attached_files.has_files() and _cache_ref is not None:
                try:
                    import json as _json
                    # Load existing cached files and merge (dedup by ref key)
                    _meta = await _cache_ref.get_meta(conversation_id)
                    _existing_raw = (_meta or {}).get("attached_files", "[]")
                    try:
                        _existing_files = _json.loads(_existing_raw) if isinstance(_existing_raw, str) else (_existing_raw or [])
                    except (_json.JSONDecodeError, TypeError):
                        _existing_files = []
                    _existing_by_ref = {f.get("ref"): f for f in _existing_files if isinstance(f, dict)}
                    for new_file in deps.attached_files.get_scratchpad_data():
                        _existing_by_ref[new_file.get("ref")] = new_file
                    _merged = list(_existing_by_ref.values())
                    await _cache_ref.set_meta(
                        conversation_id,
                        attached_files=_json.dumps(_merged),
                    )
                except Exception as _af_cache_err:
                    logger.debug("Failed to cache attached_files in Redis meta: %s", _af_cache_err)

            yield {"type": "done", "content": "", "metadata": metadata_dict}

        except Exception as exc:
            logger.error("Error in send_message_with_tools_streaming_using_ag_ui: %s", exc, exc_info=True)
            await self.db_session.rollback()
            if event_buffer is not None:
                await event_buffer.clear()
            error_metadata = {"error": str(exc), "error_type": type(exc).__name__}

            # Write an error message to Redis so all tabs see the failure.
            if _cache_ref is not None:
                import datetime as _dt_err
                _error_cache_dict = {
                    "id": None,
                    "type": "message",
                    "role": "agent",
                    "content": "I apologize, but I encountered an error processing your request.",
                    "message_type": MessageType.AGENT_ERROR,
                    "created_at": _dt_err.datetime.now(_dt_err.timezone.utc).isoformat(),
                    "token_count": None,
                    "metadata": {"error": str(exc), "follow_up_questions": [], "references_list": []},
                    "turn_group_id": _turn_group_id,
                    "tool_name": None,
                    "sequence_order": 1,
                }
                try:
                    await _cache_ref.add_message(conversation_id, _error_cache_dict)
                    await _cache_ref.update_status(conversation_id, "active")
                except Exception:
                    pass

            # Persist error turn to DB asynchronously
            import asyncio as _asyncio_err
            _asyncio_err.create_task(
                self._bg_persist_turn(
                    conversation_id=conversation_id,
                    messages_data=[{
                        "conversation_id": conversation_id,
                        "role": "agent",
                        "content": "I apologize, but I encountered an error processing your request.",
                        "model_id": config.model_id,
                        "message_type": MessageType.AGENT_ERROR,
                        "sequence_order": 1,
                        "turn_group_id": _turn_group_id,
                        "tool_name": None,
                        "token_count": None,
                        "additional_metadata": {"error": str(exc), "follow_up_questions": [], "references_list": []},
                    }],
                    user_message_data={
                        "conversation_id": conversation_id,
                        "role": "user",
                        "content": message,
                        "model_id": config.model_id,
                        "message_type": MessageType.USER_INPUT,
                        "sequence_order": 0,
                        "turn_group_id": _turn_group_id,
                        "tool_name": None,
                        "token_count": _user_token_count,
                        "additional_metadata": {},
                    } if _redis_write_ok else None,
                    event_buffer_key=None,  # Already cleared above
                    deliverable_id=self.deliverable_id,
                    section_id=conversation.section_id,
                    scratchpad=_scratchpad_ref,
                    data_hub_ids=data_hub_ids,
                    kb_ids=kb_ids,
                )
            )

            yield {"type": "error", "content": "I apologize, but I encountered an error processing your request.", "metadata": error_metadata}
            yield {"type": "done", "content": "", "metadata": error_metadata}

    _BG_PERSIST_MAX_RETRIES = 3
    _BG_PERSIST_BACKOFF_BASE = 2  # seconds: 2, 4, 8

    @staticmethod
    async def _bg_persist_turn(
        conversation_id: int,
        messages_data: List[Dict],
        user_message_data: Optional[Dict],
        event_buffer_key: Optional[str],
        deliverable_id: int,
        section_id: Optional[int],
        scratchpad: Optional[Any] = None,
        user_message: Optional[str] = None,
        assistant_text: Optional[str] = None,
        data_hub_ids: Optional[List[int]] = None,
        kb_ids: Optional[List[int]] = None,
    ) -> None:
        """
        Background task: persist a completed turn to DB, then clean up Redis.

        Called via asyncio.create_task() after streaming completes so the
        main request path is not blocked by DB I/O.

        Retries up to 3 times with exponential backoff (2s, 4s, 8s) on DB failure.
        Redis messages survive with 7-day TTL as safety net.

        Steps:
          1. Open an independent DB session (portal DB).
          2. INSERT user message (if not already in DB) + all agent-turn rows.
          3. UPDATE conversation counters (message_count, total_tokens).
          4. Delete the messages Sorted Set from Redis so the next access
             re-warms from DB with real primary-key IDs.
          5. Clear the stream event buffer (chat:stream:{id}).
          6. Trigger background conversation summarisation.
          7. Fire auto-insights extraction.
        """
        import asyncio as _aio
        from common.db.multi_db_session import get_multi_db_session
        from common.sqlalchemy_models.my_trials._agent.chat import (
            Conversation, ConversationMessage,
        )

        last_error: Optional[Exception] = None

        for attempt in range(1, ChatService._BG_PERSIST_MAX_RETRIES + 1):
            try:
                async with get_multi_db_session("portal") as db_session:
                    all_rows: List[ConversationMessage] = []

                    if user_message_data:
                        all_rows.append(ConversationMessage(**user_message_data))

                    for md in messages_data:
                        all_rows.append(ConversationMessage(**md))

                    for row in all_rows:
                        db_session.add(row)

                    _VISIBLE_TYPES = {MessageType.USER_INPUT, MessageType.AGENT_FINAL, MessageType.AGENT_TEXT, MessageType.AGENT_ERROR}
                    visible_count = sum(1 for r in all_rows if r.message_type in _VISIBLE_TYPES)
                    total_new_tokens = sum(r.token_count or 0 for r in all_rows)
                    update_values = {
                        "message_count": Conversation.__table__.c.message_count + visible_count,
                    }
                    if total_new_tokens:
                        update_values["total_tokens"] = (
                            Conversation.__table__.c.total_tokens + total_new_tokens
                        )

                    # Merge attached file IDs into chat_metadata (accumulative across turns)
                    if data_hub_ids or kb_ids:
                        from sqlalchemy import text as _sa_text
                        _conv_result = await db_session.execute(
                            Conversation.__table__.select()
                            .where(Conversation.__table__.c.id == conversation_id)
                        )
                        _conv_row = _conv_result.first()
                        _existing_meta = dict(_conv_row.chat_metadata) if _conv_row and _conv_row.chat_metadata else {}

                        # Merge: accumulate unique IDs (dedup via set)
                        _existing_dh = set(_existing_meta.get("attached_data_hub_ids", []))
                        _existing_kb = set(_existing_meta.get("attached_kb_ids", []))
                        if data_hub_ids:
                            _existing_dh.update(data_hub_ids)
                        if kb_ids:
                            _existing_kb.update(kb_ids)
                        _existing_meta["attached_data_hub_ids"] = sorted(_existing_dh)
                        _existing_meta["attached_kb_ids"] = sorted(_existing_kb)
                        update_values["chat_metadata"] = _existing_meta

                    await db_session.execute(
                        Conversation.__table__.update()
                        .where(Conversation.__table__.c.id == conversation_id)
                        .values(**update_values)
                    )
                    await db_session.commit()
                    logger.info(
                        "_bg_persist_turn(%d): committed %d rows to DB (attempt %d)",
                        conversation_id, len(all_rows), attempt,
                    )

                    # Persist scratchpad from Redis to DB (same session, same commit pattern)
                    if scratchpad:
                        try:
                            from my_trials._util.scratchpad_service import ScratchpadService
                            _persist_sp = ScratchpadService(db_session, scratchpad.scope_type, scratchpad.scope_id)
                            await _persist_sp.persist_to_db(db_session)
                            await db_session.commit()
                        except Exception as _sp_err:
                            logger.warning("_bg_persist_turn(%d): scratchpad persist failed: %s", conversation_id, _sp_err)

                # DB commit succeeded — clear only the stream event buffer.
                # Redis conversation cache (meta + messages) is kept as the
                # primary read source. Messages stay in Redis with their
                # session scores; the DB serves as durable backup and is
                # only queried when Redis TTL expires or for old-message pagination.
                # Clear the stream event buffer only. Redis conversation cache
                # (meta + messages) is left intact from the streaming phase.
                try:
                    from common.cache.redis_config import get_redis_client
                    redis = await get_redis_client()
                    if redis and event_buffer_key:
                        await redis.delete(event_buffer_key)
                except Exception as _redis_post_err:
                    logger.warning(
                        "_bg_persist_turn(%d): event buffer cleanup failed: %s",
                        conversation_id, _redis_post_err,
                    )

                trigger_background_summarization(deliverable_id, conversation_id, section_id)

                # Fire auto-insights with a FRESH scratchpad instance.
                # The scratchpad passed from the request holds a dead db_session
                # (the request's session is closed after streaming). We create a
                # new ScratchpadService inside extract_conversation_insights using
                # its own independent DB session.
                if scratchpad and user_message and assistant_text:
                    try:
                        from my_trials._util.scratchpad_service import extract_conversation_insights
                        _aio.create_task(
                            extract_conversation_insights(
                                scope_type=scratchpad.scope_type,
                                scope_id=scratchpad.scope_id,
                                user_message=user_message,
                                agent_response=assistant_text,
                            )
                        )
                    except Exception as _insights_err:
                        logger.debug("Auto-insights task scheduling failed: %s", _insights_err)

                return  # Success — exit retry loop

            except Exception as exc:
                last_error = exc
                if attempt < ChatService._BG_PERSIST_MAX_RETRIES:
                    backoff = ChatService._BG_PERSIST_BACKOFF_BASE ** attempt
                    logger.warning(
                        "_bg_persist_turn(%d): attempt %d/%d failed, retrying in %ds: %s",
                        conversation_id, attempt, ChatService._BG_PERSIST_MAX_RETRIES,
                        backoff, exc,
                    )
                    await _aio.sleep(backoff)

        # All retries exhausted
        logger.error(
            "_bg_persist_turn(%d): all %d attempts failed — messages in Redis (7-day TTL). Error: %s",
            conversation_id, ChatService._BG_PERSIST_MAX_RETRIES, last_error,
            exc_info=True,
        )

    async def get_conversations_for_section(self, section_id: int) -> List[Dict[str, Any]]:
        """
        Get all conversations for a section
        
        Args:
            section_id: Section ID
            
        Returns:
            List of conversation summaries
        """
        from my_trials._util.utils_section_agents import get_conversations_for_section
        
        return await get_conversations_for_section(
            self.db_session,
            self.deliverable_id,
            self.user_id,
            section_id
        )

    async def delete_conversation(self, conversation_id: int) -> None:
        """
        Delete a conversation and all associated data
        
        Args:
            conversation_id: Conversation ID to delete
            
        Raises:
            HTTPException: If conversation not found or user lacks permission
        """
        from my_trials._util.utils_conversation import (
            validate_conversation_access,
            delete_conversation_data
        )
        
        # Validate user has access to this conversation
        conversation = await validate_conversation_access(
            self.db_session, conversation_id, self.user_id
        )
        
        # Delete conversation and all associated data
        await delete_conversation_data(self.db_session, conversation_id)
        
        # Commit the deletion
        await self.db_session.commit()
        
        logger.info(f"Deleted conversation {conversation_id} for user {self.user_id}")

    # Private helper methods

    async def _send_initial_message(
        self,
        conversation_id: int,
        section_id: int,
        section_name: str,
        section_description: Optional[str],
        section_uq_id: Optional[str],
        agent_id: str,
    ):
        """
        Generate and save a context-aware initial greeting for a new conversation.

        Uses the orchestrator with trial/deliverable/section context injected as
        dynamic instructions, so the greeting is specific to this trial and section.
        The orchestrator is also asked to call display_follow_up_questions so the
        first message already contains relevant suggested next steps.
        """
        import uuid
        from _agents._orchestrator import create_orchestrator_with_config
        from _agents._constants import TOOL_NAME_FOLLOW_UP_QUESTIONS
        from _agents.utils_citations import extract_inline_citations
        from my_trials._util.utils_knowledge_base import KnowledgeBaseService
        from common.utils.util_ml import build_model_settings
        from pydantic_ai import UsageLimits

        config = await cached_agent_service.get_agent_config(agent_id, self.db_session)

        kb_service = KnowledgeBaseService(
            self.db_session,
            deliverable_id=self.deliverable_id,
            section_id=section_id,
        )

        agent, deps, _ = await create_orchestrator_with_config(
            config=config,
            db_session=self.db_session,
            deliverable_id=self.deliverable_id,
            section_id=section_id,
            section_uq_id=section_uq_id,
            conversation_id=None,
            knowledge_base_service=kb_service,
            user_id=self.user_id,
            org_id=self.org_id,
        )

        section_header = f"SECTION: {section_name}"
        if section_description:
            section_header += f"\nSECTION DESCRIPTION: {section_description}"

        greeting_prompt = (
            f"This is the very start of a new conversation for the following section:\n"
            f"{section_header}\n\n"
            "Review the trial background, deliverable context, and any section-specific "
            "instructions provided above, then write an opening message that:\n"
            "1. Briefly introduces what this specific section covers and why it matters for this trial\n"
            "2. Highlights 1-2 key trial-specific details you noticed (disease area, "
            "phase, endpoints, etc.) that will shape THIS section\n"
            "3. Clearly states what information or decisions you'll need from the user "
            "to get started on THIS section\n"
            "4. Calls display_follow_up_questions with 2-3 concrete, focused questions "
            "that will unblock the drafting process for THIS section\n\n"
            "Be warm, professional, and specific — avoid generic placeholders. "
        )

        model_settings = build_model_settings(
            model_path=config.model_path,
            max_output_tokens=1500,
            temperature=config.temperature,
        )

        try:
            result = await agent.run(
                greeting_prompt,
                deps=deps,
                model_settings=model_settings,
                usage_limits=UsageLimits(tool_calls_limit=3),
            )
            greeting_text = result.output if hasattr(result, 'output') else str(result)

            # Extract follow-up questions from the display_follow_up_questions tool call
            follow_up_questions: List[str] = []
            try:
                for msg in result.all_messages():
                    if hasattr(msg, 'parts'):
                        for part in msg.parts:
                            if (
                                hasattr(part, 'tool_name')
                                and part.tool_name == TOOL_NAME_FOLLOW_UP_QUESTIONS
                            ):
                                content = getattr(part, 'content', None)
                                if isinstance(content, dict):
                                    follow_up_questions = content.get('questions', [])
                                elif isinstance(content, str):
                                    import json as _json
                                    try:
                                        follow_up_questions = _json.loads(content).get('questions', [])
                                    except (_json.JSONDecodeError, ValueError):
                                        pass
            except Exception as _fq_err:
                logger.warning("Failed to extract follow-up questions from greeting: %s", _fq_err)

            # Strip inline citations
            references_list: List[dict] = []
            try:
                cleaned_text, references_list = extract_inline_citations(greeting_text)
                if references_list:
                    greeting_text = cleaned_text
            except Exception:
                pass

        except Exception as exc:
            logger.error("Contextual greeting generation failed, falling back to static: %s", exc)
            greeting_text = f"Hello! I'm here to help you with **{section_name}**."
            if section_description:
                greeting_text += f"\n\n{section_description}"
            greeting_text += "\n\nHow can I assist you today?"
            follow_up_questions = []
            references_list = []

        greeting_msg = await build_message(
            conversation_id=conversation_id,
            role='agent',
            content=greeting_text,
            model_id=config.model_id,
            message_type=MessageType.AGENT_FINAL,
            sequence_order=0,
            turn_group_id=str(uuid.uuid4()),
            metadata={"follow_up_questions": follow_up_questions, "references_list": references_list},
        )
        await commit_turn(self.db_session, conversation_id, [greeting_msg])
        logger.info(
            "Contextual greeting saved for conversation %d (%d follow-up questions)",
            conversation_id, len(follow_up_questions),
        )


