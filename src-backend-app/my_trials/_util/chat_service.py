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


class ChatService:
    """Simplified chat service focused on conversation management"""
    
    def __init__(self, db_session: AsyncSession, user_id: int, deliverable_id: int):
        """
        Initialize ChatService
        
        Args:
            db_session: Database session
            user_id: User ID for authorization
            deliverable_id: Deliverable ID for scope
        """
        self.db_session = db_session
        self.user_id = user_id
        self.deliverable_id = deliverable_id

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
                    "message_count": existing.message_count
                }

        # Resolve section identity and agent from section row
        from sqlalchemy import select as _select
        from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialSection
        _sec_stmt = _select(MyTrialSection.section_name, MyTrialSection.section_description, MyTrialSection.section_uq_id, MyTrialSection.agent_id).where(MyTrialSection.id == section_id)
        _sec_result = await self.db_session.execute(_sec_stmt)
        _sec_row = _sec_result.first()
        section_name = (_sec_row.section_name if _sec_row and _sec_row.section_name else "Section").replace('_', ' ').title()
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
            await self._send_initial_message(conversation.id, section_name, section_description, section_uq_id, agent_id)
            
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
        Get conversation messages with pagination
        
        Args:
            conversation_id: Conversation ID
            limit: Number of messages to return
            before_timestamp: Get messages before this timestamp
            
        Returns:
            Dict with messages and pagination info
        """
        # Validate access
        conversation = await validate_conversation_access(
            self.db_session, conversation_id, self.user_id
        )

        # Get paginated messages
        return await get_messages_paginated(
            self.db_session, conversation_id, limit, before_timestamp
        )

    async def send_message_with_tools_streaming_using_ag_ui(
        self,
        conversation_id: int,
        message: str,
        metadata: Optional[Dict[str, Any]] = None,
        event_buffer=None,  # Optional ChatEventBuffer — passed in by WS handler
        direct_ws_send=None,  # Optional async callable(event_dict) for direct WS forwarding of specialist deltas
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
        from _agents._base import create_orchestrator_with_config, ORCHESTRATOR_UTILITY_TOOL_NAMES, TOOL_NAME_FOLLOW_UP_QUESTIONS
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

        # Build lookup: tool_name → friendly display label (for AG-UI events)
        _agent_tools = await cached_agent_service.get_agent_tools(
            conversation.section.agent_id, self.db_session
        )
        tool_display_names: Dict[str, str] = {
            t.tool_name: t.display_name
            for t in _agent_tools
            if t.display_name
        }

        kb_service = KnowledgeBaseService(
            self.db_session,
            deliverable_id=self.deliverable_id,
            section_id=conversation.section_id,
        )

        # Accumulation state ------------------------------------------------
        assistant_text = ""
        agent_parts: List[TurnPart] = []          # thinking + specialist tool calls/results
        _thinking_chunks: List[str] = []           # buffer for the current thinking block
        tool_call_id_to_name: Dict[str, str] = {}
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

        # ws_send callback --------------------------------------------------
        # Specialist sub-agents call this to stream their output in real time.
        # We also accumulate each event as a TurnPart for DB storage.
        # tool_name is stored as the friendly display name (falls back to raw id).
        _streamed_specialist_tools: set = set()  # display names of tools whose deltas were forwarded

        async def _ws_send(event: dict) -> None:
            nonlocal assistant_text
            event_type = event.get("type")
            if event_type == "SPECIALIST_TOOL_CALL":
                raw_name = event.get("tool_name")
                agent_parts.append(TurnPart(
                    message_type=MessageType.TOOL_CALL,
                    content=event.get("query", ""),
                    tool_name=tool_display_names.get(raw_name, raw_name),
                ))
            elif event_type == "SPECIALIST_TEXT_DELTA":
                # Stream specialist output in real-time via direct WS send.
                # Accumulate into assistant_text so DB persistence is correct.
                # Mark this tool as streamed so TOOL_CALL_RESULT is not re-emitted.
                raw_name = event.get("tool_name")
                display_name = tool_display_names.get(raw_name, raw_name)
                delta = event.get("delta", "")
                if delta:
                    assistant_text += delta
                    _streamed_specialist_tools.add(display_name)
                    if direct_ws_send:
                        await direct_ws_send({"type": "TEXT_MESSAGE_CONTENT", "delta": delta})
            elif event_type == "SPECIALIST_TOOL_RESULT":
                raw_name = event.get("tool_name")
                agent_parts.append(TurnPart(
                    message_type=MessageType.TOOL_RESULT,
                    content=event.get("content", ""),
                    tool_name=tool_display_names.get(raw_name, raw_name),
                ))

        # Build orchestrator with ws_send -----------------------------------
        agent, deps = await create_orchestrator_with_config(
            config=config,
            db_session=self.db_session,
            deliverable_id=self.deliverable_id,
            section_id=conversation.section_id,
            section_uq_id=section_uq_id,
            conversation_id=conversation_id,
            knowledge_base_service=kb_service,
            ws_send=_ws_send,
        )

        usage_limits = UsageLimits(tool_calls_limit=10)
        model_settings = build_model_settings(
            model_path=config.model_path,
            max_output_tokens=config.max_output_tokens,
            temperature=config.temperature,
            thinking_budget_tokens=config.thinking_budget_tokens,
        )
        logger.info(
            "Running agent max_output_tokens=%s temperature=%s thinking=%s",
            config.max_output_tokens,
            model_settings.get("temperature"),
            config.thinking_budget_tokens or "off",
        )

        # Eagerly commit the user message so it is visible in DB immediately.
        # A page refresh during streaming will show the user's question via
        # the normal history load — no special frontend handling needed.
        import uuid as _uuid_mod
        from common.sqlalchemy_models.my_trials._agent.chat import Conversation as _Conversation
        _turn_group_id = str(_uuid_mod.uuid4())
        _user_msg = await build_message(
            conversation_id=conversation_id,
            role='user',
            content=message,
            model_id=config.model_id,
            message_type=MessageType.USER_INPUT,
            sequence_order=0,
            turn_group_id=_turn_group_id,
        )
        self.db_session.add(_user_msg)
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

                        # Track tool call id → display name (friendly label stored in DB)
                        elif event_type == "TOOL_CALL_START":
                            tc_id = event.get("toolCallId")
                            tc_name = event.get("toolCallName", "")
                            # display_name falls back to raw tool name if no mapping
                            display_name = tool_display_names.get(tc_name, tc_name)
                            if tc_id:
                                # Store resolved display name so TOOL_CALL_RESULT uses it too
                                tool_call_id_to_name[tc_id] = display_name
                            if tc_name == TOOL_NAME_FOLLOW_UP_QUESTIONS:
                                follow_up_tool_call_id = tc_id
                                follow_up_args_buffer = ""
                            # Always inject toolCallDisplayName (except internal follow-up tool)
                            elif tc_name:
                                event = {**event, "toolCallDisplayName": display_name}

                        # Non-utility tool results: emit as text too
                        elif event_type == "TOOL_CALL_RESULT":
                            tc_id = event.get("toolCallId")
                            tool_result = event.get("content")
                            # tool_call_id_to_name now holds the resolved display name
                            tool_name = tool_call_id_to_name.get(tc_id or "", "")
                            # Inject friendly display label for the frontend
                            if tool_name:
                                event = {**event, "toolCallDisplayName": tool_name}
                            if (
                                tool_name not in ORCHESTRATOR_UTILITY_TOOL_NAMES
                                and tool_name not in _streamed_specialist_tools
                                and isinstance(tool_result, str)
                                and tool_result
                            ):
                                assistant_text += tool_result
                                yield {"type": "TEXT_MESSAGE_CONTENT", "delta": tool_result}
                                logger.info("Streamed tool result '%s': %d chars", tool_name, len(tool_result))

                        # Accumulate follow-up question args
                        elif event_type == "TOOL_CALL_ARGS":
                            if follow_up_tool_call_id and event.get("toolCallId") == follow_up_tool_call_id:
                                follow_up_args_buffer += event.get("delta", "")

                        # Accumulate thinking deltas
                        elif event_type == "THINKING_TEXT_MESSAGE_CONTENT":
                            delta = event.get("delta", "")
                            if delta:
                                _thinking_chunks.append(delta)

                        elif event_type == "THINKING_END":
                            if _thinking_chunks:
                                agent_parts.append(TurnPart(
                                    message_type=MessageType.AGENT_THINKING,
                                    content="".join(_thinking_chunks),
                                ))
                                _thinking_chunks.clear()

                        yield event

            # Flush any trailing thinking block
            if _thinking_chunks:
                agent_parts.append(TurnPart(
                    message_type=MessageType.AGENT_THINKING,
                    content="".join(_thinking_chunks),
                ))
                _thinking_chunks.clear()

            # Apply token counts from completed run
            if _run_usage:
                usage = _run_usage[0]
                output_token_count = usage.output_tokens or None

            logger.info("Streaming complete: %d chars accumulated, output_tokens=%s", len(assistant_text), output_token_count)

            # Extract follow-up questions
            follow_up_questions: List[str] = []
            if follow_up_tool_call_id and follow_up_args_buffer:
                try:
                    follow_up_questions = json.loads(follow_up_args_buffer).get("questions", [])
                    logger.info("Extracted %d follow-up question(s)", len(follow_up_questions))
                except json.JSONDecodeError as exc:
                    logger.error("Failed to parse follow_up_questions: %s", exc)

            # Extract inline citations
            cleaned_text, extracted_references = assistant_text, []
            if assistant_text:
                cleaned_text, extracted_references = extract_inline_citations(assistant_text)

            final_message = cleaned_text.strip() or "I apologize, but I encountered an error generating a response."
            metadata_dict = {
                "references_list": extracted_references,
                "follow_up_questions": follow_up_questions,
            }

            # Persist -------------------------------------------------------
            messages = build_turn_messages(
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
            await commit_turn(
                self.db_session,
                conversation_id=conversation_id,
                messages=messages,
                event_buffer=event_buffer,
            )

            trigger_background_summarization(
                self.deliverable_id, conversation_id, conversation.section_id,
            )

            yield {"type": "done", "content": "", "metadata": metadata_dict}

        except Exception as exc:
            logger.error("Error in send_message_with_tools_streaming_using_ag_ui: %s", exc, exc_info=True)
            await self.db_session.rollback()
            if event_buffer is not None:
                await event_buffer.clear()
            error_metadata = {"error": str(exc), "error_type": type(exc).__name__}

            # The user message was already committed before streaming started.
            # Commit a companion agent error message so the turn is complete in
            # DB — no orphaned user row, and the user can see what they asked.
            try:
                _error_msg = await build_message(
                    conversation_id=conversation_id,
                    role='agent',
                    content="I apologize, but I encountered an error processing your request.",
                    model_id=config.model_id,
                    message_type=MessageType.AGENT_ERROR,
                    sequence_order=1,
                    turn_group_id=_turn_group_id,
                    metadata={"error": str(exc), "follow_up_questions": [], "references_list": []},
                )
                await commit_turn(
                    self.db_session,
                    conversation_id=conversation_id,
                    messages=[_error_msg],
                    event_buffer=None,
                )
            except Exception as _commit_exc:
                logger.error("Failed to commit agent error message: %s", _commit_exc)

            yield {"type": "error", "content": "I apologize, but I encountered an error processing your request.", "metadata": error_metadata}
            yield {"type": "done", "content": "", "metadata": error_metadata}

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
        section_name: str,
        section_description: Optional[str],
        section_uq_id: Optional[str],
        agent_id: str,
    ):
        """Send the initial greeting message for a new conversation."""
        config = await cached_agent_service.get_agent_config(
            agent_id, self.db_session
        )

        greeting = f"Hello! I'm here to help you with **{section_name}**."
        if section_description:
            greeting += f"\n\n{section_description}"
        greeting += "\n\nHow can I assist you today?"

        import uuid
        greeting_msg = await build_message(
            conversation_id=conversation_id,
            role='agent',
            content=greeting,
            model_id=config.model_id,
            message_type=MessageType.AGENT_FINAL,
            sequence_order=0,
            turn_group_id=str(uuid.uuid4()),
            metadata={"follow_up_questions": [], "references_list": []},
        )
        await commit_turn(self.db_session, conversation_id, [greeting_msg])
        logger.info(f"Initial greeting saved for conversation {conversation_id}")


