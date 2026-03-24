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
from typing import Dict, Any, Optional, List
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
    create_message,
    get_messages_paginated,
    validate_conversation_access
)
from my_trials._util.cached_agent_service            import cached_agent_service
from my_trials._util.utils_conversation_summary      import trigger_background_summarization

from common.utils.utils_logging             import logger, log_agent_result
from common.utils.util_ml                   import build_model_settings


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

    async def save_message(
        self,
        conversation_id: int,
        role: str,
        content: str,
        model_id: int,
        metadata: Optional[Dict[str, Any]] = None
    ):
        """
        Save a message to conversation
        
        Args:
            conversation_id: Conversation ID
            role: 'user' or 'agent'
            content: Message content
            model_id: Model ID used
            metadata: Optional additional metadata
        """
        # Create message
        await create_message(
            self.db_session,
            conversation_id=conversation_id,
            role=role,
            content=content,
            model_id=model_id,
            metadata=metadata
        )
        
        # Commit
        await self.db_session.commit()

    async def send_message(
        self,
        conversation_id: int,
        message: str,
        metadata: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Send a message and get agent response
        
        Args:
            conversation_id: Conversation ID
            message: User message content
            metadata: Optional additional metadata
            
        Returns:
            Dict with agent response and metadata
        """
        from _agents._base import create_orchestrator_with_config, ORCHESTRATOR_UTILITY_TOOL_NAMES, TOOL_NAME_FOLLOW_UP_QUESTIONS
        from my_trials._util.utils_knowledge_base import KnowledgeBaseService

        # Validate access
        conversation = await validate_conversation_access(
            self.db_session, conversation_id, self.user_id
        )

        section_uq_id = conversation.section.section_uq_id if conversation.section else None

        # Get orchestrator config from section's assigned agent
        config = await cached_agent_service.get_agent_config(
            conversation.section.agent_id, self.db_session
        )

        # Build orchestrator agent
        kb_service = KnowledgeBaseService(self.db_session, deliverable_id=self.deliverable_id, section_id=conversation.section_id)
        agent, deps = await create_orchestrator_with_config(
            config=config,
            db_session=self.db_session,
            deliverable_id=self.deliverable_id,
            section_id=conversation.section_id,
            section_uq_id=section_uq_id,
            conversation_id=conversation_id,
            knowledge_base_service=kb_service,
        )
        
        # Save user message
        await create_message(
            self.db_session,
            conversation_id=conversation_id,
            role="user",
            content=message,
            model_id=config.model_id,
            metadata=metadata
        )
        
        usage_limits = UsageLimits(tool_calls_limit=4)

        model_settings = build_model_settings(
            model_path=config.model_path,
            max_output_tokens=config.max_output_tokens,
            temperature=config.temperature,
            thinking_budget_tokens=config.thinking_budget_tokens,
        )
        logger.info(f"Running agent with max_output_tokens={config.max_output_tokens}, temperature={model_settings['temperature']}, thinking={config.thinking_budget_tokens or 'off'}")

        result = await agent.run(
            message,
            deps=deps,
            usage_limits=usage_limits,
            model_settings=model_settings,
        )
        
        # Log agent execution with tools and metrics
        log_agent_result(logger, result, conversation_id=conversation_id)

        # Extract thinking steps from result messages (populated when model uses extended thinking)
        thinking_steps: list = []
        try:
            for msg in result.all_messages():
                for part in getattr(msg, "parts", []):
                    part_type = type(part).__name__.lower()
                    if "thinking" not in part_type:
                        continue
                    content = getattr(part, "thinking", None) or getattr(part, "content", "")
                    thinking_steps.append({
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "type": "thinking",
                        "content": content,
                    })
        except Exception as exc:
            logger.warning(f"Could not extract thinking steps: {exc}")
        
        # Extract token count from Pydantic AI result
        # For context tracking, we need the OUTPUT tokens (agent's response content)
        # This is what fills up the context window for future messages
        output_token_count = None
        if hasattr(result, 'usage'):
            usage = result.usage()
            output_token_count = usage.output_tokens  # Output tokens from the LLM response
        
        # All agents use str output type (orchestrator's final summary)
        message_content = str(result.output) if hasattr(result, 'output') else str(result)

        # Extract specialist tool results and follow-up questions from result messages.
        # ToolReturnPart.content keeps its native Python type here (unlike the SSE stream
        # which always serializes via model_response_str). Use ORCHESTRATOR_UTILITY_TOOL_NAMES
        # to skip kb-search and follow-up question tools.
        tool_result_parts: list[str] = []
        follow_up_questions: list[str] = []
        try:
            for msg in result.all_messages():
                for part in getattr(msg, "parts", []):
                    if type(part).__name__ == "ToolReturnPart":
                        part_tool_name = getattr(part, "tool_name", "")
                        content_val = getattr(part, "content", None)
                        if part_tool_name == TOOL_NAME_FOLLOW_UP_QUESTIONS:
                            if isinstance(content_val, dict):
                                follow_up_questions = content_val.get("questions", [])
                            elif isinstance(content_val, str):
                                import json as _json
                                try:
                                    follow_up_questions = _json.loads(content_val).get("questions", [])
                                except Exception:
                                    pass
                        elif part_tool_name not in ORCHESTRATOR_UTILITY_TOOL_NAMES:
                            if isinstance(content_val, str) and content_val:
                                tool_result_parts.append(content_val)
                                logger.info(f"Extracted tool result '{part_tool_name}': {len(content_val)} chars")
        except Exception as exc:
            logger.warning(f"Could not extract tool result parts: {exc}")

        if tool_result_parts:
            message_content = "\n\n".join(tool_result_parts) + ("\n\n" + message_content if message_content else "")

        metadata_dict = {
            "follow_up_questions": follow_up_questions,
            "references_list": [],
        }
        
        # Save agent response with output token count
        await create_message(
            self.db_session,
            conversation_id=conversation_id,
            role="agent",
            content=message_content,
            model_id=config.model_id,
            metadata=metadata_dict,
            token_count=output_token_count,
            thinking_steps=thinking_steps or None,
        )
        
        # Commit all changes atomically
        await self.db_session.commit()
        
        # Trigger background summarization check
        trigger_background_summarization(
            self.deliverable_id, conversation_id, conversation.section_id
        )
        
        # Return standardized response format
        return {
            "type": "message",
            "content": message_content,
            "metadata": metadata_dict
        }


    async def send_message_with_tools_streaming_using_ag_ui(
        self,
        conversation_id: int,
        message: str,
        metadata: Optional[Dict[str, Any]] = None
    ):
        """
        Send a message with ADVANCED tool streaming using AG UI adapter.
        
        This method uses AGUIAdapter to stream events in SSE format, compatible
        with AG UI and CopilotKit frontends. It supports:
        - Text streaming (agent's response)
        - Tool calls (when agent uses tools)
        - Inline citation extraction (automatic from text)
        - Follow-up questions (via tool call)
        
        PERFORMANCE OPTIMIZATION:
        - User message created in memory (not committed immediately)
        - Streaming starts immediately without blocking on DB I/O
        - Both user and agent messages committed together at end (atomic transaction)
        - Result: Maximum streaming responsiveness while maintaining data integrity
        
        Used for WebSocket connections where real-time UX is critical.
        
        Args:
            conversation_id: Conversation ID
            message: User message content
            metadata: Optional additional metadata
            
        Yields:
            Dict with AG UI event types:
            - {"type": "TEXT_DELTA", "delta": "..."} - Response text chunks
            - {"type": "TOOL_CALL_START", "toolCallName": "..."} - Tool execution
            - {"type": "TOOL_CALL_ARGS", "delta": "..."} - Tool arguments
            - {"type": "USAGE", "usage": {...}} - Token usage
            - {"type": "done", "content": "", "metadata": {...}} - Completion
        """
        import json
        from starlette.requests import Request
        from _agents._base import create_orchestrator_with_config, ORCHESTRATOR_UTILITY_TOOL_NAMES, TOOL_NAME_FOLLOW_UP_QUESTIONS
        from _agents.utils_citations import extract_inline_citations
        from my_trials._util.utils_knowledge_base import KnowledgeBaseService
        from pydantic_ai.ui.ag_ui import AGUIAdapter

        # Validate access
        conversation = await validate_conversation_access(
            self.db_session, conversation_id, self.user_id
        )

        section_uq_id = conversation.section.section_uq_id if conversation.section else None

        # Get orchestrator config from section's assigned agent
        config = await cached_agent_service.get_agent_config(
            conversation.section.agent_id, self.db_session
        )

        # Build orchestrator agent
        kb_service = KnowledgeBaseService(self.db_session, deliverable_id=self.deliverable_id, section_id=conversation.section_id)
        agent, deps = await create_orchestrator_with_config(
            config=config,
            db_session=self.db_session,
            deliverable_id=self.deliverable_id,
            section_id=conversation.section_id,
            section_uq_id=section_uq_id,
            conversation_id=conversation_id,
            knowledge_base_service=kb_service,
        )
        
        # Create user message in memory (don't commit yet - will commit with agent message at end)
        await create_message(
            self.db_session,
            conversation_id=conversation_id,
            role="user",
            content=message,
            model_id=config.model_id,
            metadata=metadata
        )
        # Note: No commit here - this starts streaming immediately without blocking on DB I/O
        # Both user and agent messages will be committed together at the end
        
        usage_limits = UsageLimits(tool_calls_limit=4)

        model_settings = build_model_settings(
            model_path=config.model_path,
            max_output_tokens=config.max_output_tokens,
            temperature=config.temperature,
            thinking_budget_tokens=config.thinking_budget_tokens,
        )
        logger.info(f"Running agent with max_output_tokens={config.max_output_tokens}, temperature={model_settings['temperature']}, thinking={config.thinking_budget_tokens or 'off'}")
        
        # ============================================================================
        # AGUIAdapter Setup: Create a Fake HTTP Request
        # ============================================================================
        # AGUIAdapter expects an HTTP request in AG UI/CopilotKit format.
        # Since we're calling from Python (not a real HTTP client), we mock one.
        #
        # Why? AGUIAdapter provides rich streaming with tool visibility, thinking
        # deltas, and standardized SSE events - much better than basic streaming.
        #
        # The fake request components:
        # 1. payload = AG UI protocol (threadId, runId, messages array)
        # 2. body = JSON bytes for the mock request body
        # 3. receive() = Async function that "reads" the body (simulates network)
        # 4. Request() = Starlette request object AGUIAdapter expects
        # ============================================================================
        
        payload = {
            "threadId": f"thread-{conversation_id}",
            "runId": f"run-{conversation_id}",
            "messages": [
                {"id": "m1", "role": "user", "content": message}
            ],
            "state": {},  # State is for user-defined context, not agent deps
            "tools": [],
            "context": [],
            "forwardedProps": {},
        }

        body = json.dumps(payload).encode("utf-8")

        async def receive():
            """Simulates reading the HTTP request body"""
            return {
                "type": "http.request",
                "body": body,
                "more_body": False,
            }

        request = Request(
            scope={
                "type": "http",
                "method": "POST",
                "path": "/",
                "headers": [
                    (b"content-type", b"application/json"),
                ],
            },
            receive=receive,
        )


        try:
            # ============================================================================
            # STREAMING ARCHITECTURE OVERVIEW
            # ============================================================================
            # This method implements a sophisticated dual-purpose streaming system:
            #
            # 1. FRONTEND STREAMING (Real-time UX)
            #    - Events yielded immediately as they arrive
            #    - Frontend sees text deltas, tool calls, thinking in real-time
            #    - Zero delay between LLM generation and frontend display
            #
            # 2. BACKEND ACCUMULATION (Database Storage)
            #    - While streaming to frontend, we accumulate:
            #      * Complete response text (from TEXT_DELTA events)
            #      * Tool call results (from TOOL_CALL_* events)
            #      * Token usage (from USAGE events)
            #    - After streaming completes, save everything to database
            #
            # PERFORMANCE OPTIMIZATION:
            # - User message created in memory before streaming (no DB commit wait)
            # - Streaming starts immediately (no blocking)
            # - Both messages committed atomically at end (data integrity + speed)
            #
            # ERROR HANDLING:
            # - Any error triggers rollback of both uncommitted messages
            # - Ensures database consistency even with partial failures
            # ============================================================================
            
            # Dispatch request to AGUIAdapter and stream events
            response = await AGUIAdapter.dispatch_request(
                request,
                agent=agent,
                deps=deps,
                model_settings=model_settings,
                usage_limits=usage_limits,
            )

            # ============================================================================
            # SSE (Server-Sent Events) Stream Processing
            # ============================================================================
            # AGUIAdapter returns SSE format:
            #   data: {"type": "TEXT_DELTA", "delta": "Hello"}
            #   
            #   data: {"type": "USAGE", "usage": {...}}
            #   
            # Events are separated by blank lines (\n\n)
            # Network chunks can arrive mid-event, so we buffer and parse carefully.
            #
            # Dual Purpose:
            # 1. Pass through events immediately to frontend (real-time streaming)
            # 2. Accumulate data internally for database storage at the end
            # ============================================================================
            
            # Buffers for parsing SSE stream
            sse_buffer = ""  # Accumulates chunks until we have complete events
            
            # Buffers for database storage (accumulated during streaming)
            assistant_text = ""  # Build complete response text from TEXT_DELTA events
            follow_up_questions = []
            # Track tool calls: id -> name (needed to capture display_follow_up_questions args)
            tool_call_id_to_name: dict = {}
            follow_up_tool_call_id = None  # ID of display_follow_up_questions call
            follow_up_args_buffer = ""  # Build complete JSON args for follow-up questions
            output_token_count = None
            metadata_dict = {}
            # Thinking accumulation: each completed thinking block -> one entry
            thinking_steps: list = []   # [{"content": str, "type": "thinking"}]
            _current_thinking_chunks: list = []  # delta buffer for the in-progress block

            # Process streaming response chunk by chunk
            async for chunk in response.body_iterator:
                text = chunk.decode("utf-8") if isinstance(chunk, bytes) else str(chunk)
                sse_buffer += text

                # =========================================================================
                # Parse Complete SSE Events from Buffer
                # =========================================================================
                # SSE events are separated by blank lines (\n\n)
                # We may have 0, 1, or multiple complete events in the buffer
                # Keep processing until no more complete events remain
                # =========================================================================
                while "\n\n" in sse_buffer:
                    raw_event, sse_buffer = sse_buffer.split("\n\n", 1)

                    # Parse each line of the SSE event
                    for line in raw_event.splitlines():
                        if not line.startswith("data:"):
                            continue

                        payload = line.removeprefix("data:").strip()
                        if not payload:
                            continue

                        # Parse JSON payload
                        # OPTIMIZATION: If JSON parsing fails due to incomplete chunk,
                        # the partial data stays in sse_buffer and will be completed
                        # when next chunk arrives. No need to reconstruct buffer.
                        try:
                            event = json.loads(payload)
                        except json.JSONDecodeError:
                            # Incomplete JSON - chunk boundary split a JSON object
                            # Rare edge case: happens when network chunks split mid-JSON
                            # Just skip this iteration - next chunk will complete the buffer
                            logger.debug(f"Incomplete JSON in SSE stream, waiting for next chunk")
                            continue

                        # =================================================================
                        # Process Event and Accumulate Data for DB Storage
                        # =================================================================
                        event_type = event.get("type")
                        
                        # 🔍 DEBUG: Log event types to understand streaming (exclude high-frequency text/thinking events)
                        if event_type not in ["TEXT_MESSAGE_CONTENT", "THINKING_TEXT_MESSAGE_CONTENT"]:
                            logger.info(f"📥 Received event type: {event_type} | Keys: {list(event.keys())}")
                        
                        # Accumulate text deltas (builds the complete response message)
                        if event_type in ["TEXT_DELTA", "TEXT_MESSAGE_CONTENT", "text-delta", "message-delta"]:
                            delta = event.get("delta", "") or event.get("content", "")
                            if delta:
                                assistant_text += delta

                        # Track tool call IDs -> names (needed for follow-up args extraction)
                        elif event_type == "TOOL_CALL_START":
                            tc_id = event.get("toolCallId")
                            tc_name = event.get("toolCallName", "")
                            if tc_id:
                                tool_call_id_to_name[tc_id] = tc_name
                            if tc_name == TOOL_NAME_FOLLOW_UP_QUESTIONS:
                                follow_up_tool_call_id = tc_id
                                follow_up_args_buffer = ""

                        # Tool results: stream and persist specialist section output only.
                        # AG UI always serializes via model_response_str(), so every result is a string.
                        # Utility tools (kb search, follow-up questions) are excluded via ORCHESTRATOR_UTILITY_TOOL_NAMES.
                        elif event_type == "TOOL_CALL_RESULT":
                            tool_call_id = event.get("toolCallId")
                            tool_result = event.get("content")
                            tool_name = tool_call_id_to_name.get(tool_call_id, "")
                            if tool_name not in ORCHESTRATOR_UTILITY_TOOL_NAMES and isinstance(tool_result, str) and tool_result:
                                assistant_text += tool_result
                                # Emit as text so frontend renders it immediately
                                yield {"type": "TEXT_MESSAGE_CONTENT", "delta": tool_result}
                                logger.info(f"✅ Streamed tool result '{tool_name}': {len(tool_result)} chars")

                        # Accumulate follow-up questions tool arguments (to parse questions array)
                        elif event_type == "TOOL_CALL_ARGS":
                            if follow_up_tool_call_id and event.get("toolCallId") == follow_up_tool_call_id:
                                follow_up_args_buffer += event.get("delta", "")
                        
                        # Accumulate extended-thinking deltas into per-block buffers
                        elif event_type == "THINKING_TEXT_MESSAGE_CONTENT":
                            delta = event.get("delta", "")
                            if delta:
                                _current_thinking_chunks.append(delta)

                        elif event_type == "THINKING_END":
                            # A thinking block has concluded — flush to thinking_steps
                            if _current_thinking_chunks:
                                thinking_steps.append({
                                    "content": "".join(_current_thinking_chunks),
                                    "type": "thinking",
                                })
                                _current_thinking_chunks.clear()

                        # =================================================================
                        # Pass Through Event to Frontend (Real-time Streaming)
                        # =================================================================
                        # Frontend sees events immediately for responsive UI updates
                        # This happens while we accumulate data for DB storage above
                        # =================================================================
                        yield event
            
            # ============================================================================
            # Post-Processing: Extract Metadata from Accumulated Data
            # ============================================================================
            
            logger.info(f"Streaming complete: accumulated {len(assistant_text)} chars of text")
            
            # Extract follow-up questions from display_follow_up_questions tool
            if follow_up_tool_call_id and follow_up_args_buffer:
                try:
                    follow_up_data = json.loads(follow_up_args_buffer)
                    follow_up_questions = follow_up_data.get("questions", [])
                    logger.info(f"Extracted {len(follow_up_questions)} follow-up questions from tool")
                except json.JSONDecodeError as e:
                    logger.error(f"Failed to parse follow_up_questions: {e}")
            
            # Extract inline citations from text
            extracted_references = []
            if assistant_text:
                cleaned_text, extracted_references = extract_inline_citations(assistant_text)
                if extracted_references:
                    logger.info(f"Extracted {len(extracted_references)} references from text")
                
                # Use cleaned text (with References section removed if it was there)
                assistant_text = cleaned_text
            
            # Build metadata dictionary for database storage
            metadata_dict = {
                "references_list": extracted_references if extracted_references else [],
                "follow_up_questions": follow_up_questions if follow_up_questions else []
            }
            
            # ============================================================================
            # Save to Database: Agent Response Message
            # ============================================================================
            final_message = assistant_text.strip() or "I apologize, but I encountered an error generating a response."
            
            logger.info(
                f"Saving {len(final_message)} chars to database "
                f"(references={len(metadata_dict['references_list'])}, "
                f"follow_ups={len(metadata_dict['follow_up_questions'])})"
            )
            
            # Flush any trailing unclosed thinking block (defensive — should not happen)
            if _current_thinking_chunks:
                thinking_steps.append({
                    "content": "".join(_current_thinking_chunks),
                    "type": "thinking",
                })
                _current_thinking_chunks.clear()

            if thinking_steps:
                logger.info(f"Persisting {len(thinking_steps)} thinking block(s) with agent message")

            await create_message(
                self.db_session,
                conversation_id=conversation_id,
                role="agent",
                content=final_message,
                model_id=config.model_id,
                metadata=metadata_dict,
                token_count=output_token_count,
                thinking_steps=thinking_steps or None,
            )

            # ============================================================================
            # Atomic Commit: User + Agent Messages Together
            # ============================================================================
            # Both messages created in memory during streaming are now committed in one
            # transaction. This provides:
            # - Maximum streaming responsiveness (no DB I/O blocks streaming start)
            # - Data integrity (both messages saved atomically)
            # - Proper transaction boundaries (rollback on error handles both)
            # ============================================================================
            await self.db_session.commit()

            # Trigger background summarization check (async, non-blocking)
            trigger_background_summarization(
                self.deliverable_id,
                conversation_id,
                conversation.section_id,
            )

            # Final event: Signal completion with metadata to frontend
            yield {
                "type": "done",
                "content": "",
                "metadata": metadata_dict,
            }

        except json.JSONDecodeError as json_err:
            logger.error(f"JSON parsing error: {json_err}", exc_info=True)
            
            # Rollback uncommitted messages on error
            await self.db_session.rollback()
            
            yield {
                "type": "error",
                "content": "I apologize, but I encountered an error processing the response.",
                "metadata": {"error": "json_parse_error", "details": str(json_err)}
            }
            
            yield {
                "type": "done",
                "content": "",
                "metadata": {"error": "json_parse_error"}
            }
        
        except Exception as e:
            logger.error(f"Error in send_message_with_tools_streaming_using_ag_ui: {e}", exc_info=True)
            
            # Rollback uncommitted messages on error
            await self.db_session.rollback()
            
            error_metadata = {"error": str(e), "error_type": type(e).__name__}
            
            yield {
                "type": "error",
                "content": "I apologize, but I encountered an error processing your request.",
                "metadata": error_metadata
            }
            
            yield {
                "type": "done",
                "content": "",
                "metadata": error_metadata
            }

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
        model_id = config.model_id

        greeting = f"Hello! I'm here to help you with **{section_name}**."
        if section_description:
            greeting += f"\n\n{section_description}"
        greeting += "\n\nHow can I assist you today?"

        follow_up_questions = []
        references_list = []
        greeting_token_count = None
        
        # Create initial message with consistent metadata structure
        await create_message(
            self.db_session,
            conversation_id=conversation_id,
            role="agent",
            content=greeting,
            model_id=model_id,
            metadata={
                "follow_up_questions": follow_up_questions,
                "references_list": references_list
            },
            token_count=greeting_token_count
        )

        await self.db_session.commit()
        logger.info(f"Initial greeting saved for conversation {conversation_id}")

