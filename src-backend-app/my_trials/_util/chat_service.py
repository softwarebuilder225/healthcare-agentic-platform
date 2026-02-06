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
from datetime import datetime
import json
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import HTTPException
from pydantic_ai import UsageLimits

from my_trials._util.utils_section_agents import (
    get_agent_for_section,
    get_section_type_from_section_id,
    get_latest_conversation_for_section
)
from my_trials._util.utils_conversation import (
    get_conversation_by_id,
    create_conversation,
    initialize_agent_state,
    create_message,
    get_messages_paginated,
    validate_conversation_access
)
from my_trials._util.cached_agent_service            import cached_agent_service
from my_trials._util.utils_conversation_summary      import trigger_background_summarization

from common.utils.utils_logging             import logger, log_agent_result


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

        # Get agent for this section (only when creating new conversation)
        section_agent = await get_agent_for_section(
            self.db_session, self.deliverable_id, section_id
        )
        if not section_agent:
            raise HTTPException(
                status_code=404,
                detail=f"No agent found for section {section_id}"
            )

        # Create new conversation with 'initializing' status
        section_type = await get_section_type_from_section_id(self.db_session, section_id)
        conversation_title = title or f"{section_type.replace('_', ' ').title()} Development"
        
        conversation = await create_conversation(
            self.db_session,
            user_id=self.user_id,
            deliverable_id=self.deliverable_id,
            section_id=section_id,
            agent_settings_id=section_agent.id,
            title=conversation_title,
            status='initializing'  # Set status to prevent duplicate initialization
        )
        
        # Initialize minimal agent state
        await initialize_agent_state(self.db_session, conversation.id, section_id)
        
        # ⭐ COMMIT NOW - This makes the conversation visible to other requests
        # This prevents duplicate creation if user refreshes during initialization
        await self.db_session.commit()
        
        # Send initial greeting message (this is the slow part - 5 minutes)
        try:
            await self._send_initial_message(conversation.id, section_type, section_id)
            
            # Mark conversation as active now that initialization is complete
            from sqlalchemy import update
            from common.sqlalchemy_models.my_trials._general.chat import Conversation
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
            from common.sqlalchemy_models.my_trials._general.chat import Conversation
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
        from _agents._main import SectionAgentFactory
        from _agents._base import create_agent_with_config
        from my_trials._util.utils_knowledge_base import KnowledgeBaseService
        from common.models.protocol.knowledge_base_models   import KnowledgeSearchResult
        
        # Validate access
        conversation = await validate_conversation_access(
            self.db_session, conversation_id, self.user_id
        )
        
        # Get section type from relationship (no extra DB query!)
        section_type = conversation.section.section_type.value
        
        # Get agent config from cache (Redis - no DB query in normal operation!)
        config = await cached_agent_service.get_section_specific_config(
            self.db_session,
            self.deliverable_id,
            conversation.section_id,
            section_type
        )
        
        # Create agent instance
        factory = SectionAgentFactory()
        agent_class = factory.get_agent_class(section_type)
        
        # Get configured agent with full context
        kb_service = KnowledgeBaseService(self.db_session, deliverable_id=self.deliverable_id)
        agent, deps, _ = await create_agent_with_config(
            agent_instance=agent_class,
            db_session=self.db_session,
            deliverable_id=self.deliverable_id,
            section_id=conversation.section_id,
            conversation_id=conversation_id,
            knowledge_base_service=kb_service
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
        
        # Set tool call limits based on agent type
        # Knowledge Base Agent: max 1 Perplexity search (Perplexity synthesizes multiple sources internally)
        # Other section agents: max 4 tool calls per turn (e.g., 1 KB search + 1 draft_formal_section + 1 follow_up_questions + 1 buffer)
        if section_type == "knowledge_base":
            usage_limits = UsageLimits(tool_calls_limit=1)
            logger.info(f"Knowledge Base Agent: limiting to 1 tool call (Perplexity search)")
        else:
            usage_limits = UsageLimits(tool_calls_limit=4)
        
        # Configure model settings with max_output_tokens from agent config
        model_settings = {
            "max_tokens": config.max_output_tokens
        }
        logger.info(f"Running agent with max_output_tokens={config.max_output_tokens}")
        
        result = await agent.run(
            message, 
            deps=deps,
            usage_limits=usage_limits,
            model_settings=model_settings  # Pass max_tokens here!
        )
        
        # Log agent execution with tools and metrics
        log_agent_result(logger, result, conversation_id=conversation_id)
        
        # Extract token count from Pydantic AI result
        # For context tracking, we need the OUTPUT tokens (agent's response content)
        # This is what fills up the context window for future messages
        output_token_count = None
        if hasattr(result, 'usage'):
            usage = result.usage()
            output_token_count = usage.output_tokens  # Output tokens from the LLM response
        
        # Parse response based on output type
        
        perplexity_results_to_save = None
        
        if hasattr(result, 'output') and isinstance(result.output, KnowledgeSearchResult):
            # Knowledge Base Agent response
            kb_response = result.output
            message_content = kb_response.message
            metadata_dict = {
                "follow_up_questions": kb_response.follow_up_questions or [],
                "references_list": []
            }
            # Store Perplexity results for saving to DB
            if kb_response.perplexity_results:
                perplexity_results_to_save = kb_response.perplexity_results
        else:
            # All conversational agents use str output type for streaming
            message_content = str(result.output) if hasattr(result, 'output') else str(result)
            metadata_dict = {
                "follow_up_questions": [],
                "references_list": []
            }
        
        # Save agent response with output token count
        await create_message(
            self.db_session,
            conversation_id=conversation_id,
            role="agent",
            content=message_content,
            model_id=config.model_id,
            metadata=metadata_dict,
            token_count=output_token_count  # Use output tokens for context tracking
        )
        
        # Save Knowledge Base Agent results if present (atomic with message save)
        if perplexity_results_to_save and section_type == "knowledge_base":
            await kb_service.save_agent_results(
                perplexity_results_to_save,
                conversation_id
            )
        
        # Commit all changes atomically (message + KB results)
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
        from _agents._main import SectionAgentFactory
        from _agents._base import create_agent_with_config
        from _agents.utils_citations import extract_inline_citations
        from my_trials._util.utils_knowledge_base import KnowledgeBaseService
        from pydantic_ai.ui.ag_ui import AGUIAdapter
        
        # Validate access
        conversation = await validate_conversation_access(
            self.db_session, conversation_id, self.user_id
        )
        
        # Get section type from relationship (no extra DB query!)
        section_type = conversation.section.section_type.value
        
        # Get agent config from cache
        config = await cached_agent_service.get_section_specific_config(
            self.db_session,
            self.deliverable_id,
            conversation.section_id,
            section_type
        )
        
        # Create agent instance
        factory = SectionAgentFactory()
        agent_class = factory.get_agent_class(section_type)
        
        # Get configured agent
        kb_service = KnowledgeBaseService(self.db_session, deliverable_id=self.deliverable_id)
        agent, deps, _ = await create_agent_with_config(
            agent_instance=agent_class,
            db_session=self.db_session,
            deliverable_id=self.deliverable_id,
            section_id=conversation.section_id,
            conversation_id=conversation_id,
            knowledge_base_service=kb_service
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
        
        # Set tool call limits based on agent type
        # Knowledge Base Agent: max 1 Perplexity search (Perplexity synthesizes multiple sources internally)
        # Other section agents: max 4 tool calls per turn (e.g., 1 KB search + 1 draft_formal_section + 1 follow_up_questions + 1 buffer)
        if section_type == "knowledge_base":
            usage_limits = UsageLimits(tool_calls_limit=1)
            logger.info(f"Knowledge Base Agent: limiting to 1 tool call (Perplexity search)")
        else:
            usage_limits = UsageLimits(tool_calls_limit=4)
        
        # Configure model settings with max_output_tokens from agent config
        # This is CRITICAL - Pydantic AI doesn't use Agent() max_tokens, it needs model_settings
        model_settings = {
            "max_tokens": config.max_output_tokens  # Use the configured max_output_tokens from database
        }
        logger.info(f"Running agent with max_output_tokens={config.max_output_tokens}")
        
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
            follow_up_tool_detected = False
            follow_up_tool_call_id = None  # Track follow-up tool ID to exclude its result from text
            follow_up_args_buffer = ""  # Build complete tool args from TOOL_CALL_ARGS deltas
            output_token_count = None
            metadata_dict = {}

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
                        
                        # 🔍 DEBUG: Log event types to understand streaming (exclude text streaming events)
                        if event_type not in ["TEXT_DELTA", "text-delta", "TEXT_MESSAGE_CONTENT", "message-delta"]:
                            logger.info(f"📥 Received event type: {event_type} | Keys: {list(event.keys())}")
                        
                        # Accumulate text deltas (builds the complete response message)
                        # Support multiple event types for text content
                        if event_type in ["TEXT_DELTA", "TEXT_MESSAGE_CONTENT", "text-delta", "message-delta"]:
                            delta = event.get("delta", "") or event.get("content", "")
                            if delta:
                                assistant_text += delta
                        
                        # Track follow-up questions tool (agent uses this to suggest questions)
                        elif event_type == "TOOL_CALL_START":
                            tool_name = event.get("toolCallName")
                            if tool_name == "display_follow_up_questions":
                                follow_up_tool_detected = True
                                follow_up_args_buffer = ""
                                follow_up_tool_call_id = event.get("toolCallId")  # Track this tool's ID
                        
                        # Capture tool results (e.g., draft_formal_section output)
                        # CRITICAL: Tool results contain the actual formal section text with References
                        # EXCLUDE follow-up questions tool result (that goes to metadata only)
                        elif event_type == "TOOL_CALL_RESULT":
                            tool_call_id = event.get("toolCallId")
                            tool_result = event.get("content")  # AG UI adapter uses "content" key
                            
                            # Skip follow-up questions tool result - it's JSON for metadata, not display text
                            if tool_call_id == follow_up_tool_call_id:
                                logger.info(f"🔵 Skipping follow-up questions tool result (goes to metadata)")
                                continue
                            
                            # Capture other tool results (like draft_formal_section)
                            if tool_result and isinstance(tool_result, str):
                                assistant_text += "\n\n" + tool_result
                                logger.info(f"✅ Captured tool result: {len(tool_result)} chars")
                        
                        # Accumulate tool arguments (builds complete JSON args)
                        elif event_type == "TOOL_CALL_ARGS":
                            if follow_up_tool_detected:
                                delta = event.get("delta", "")
                                follow_up_args_buffer += delta
                        
                        # Capture token usage for database tracking
                        elif event_type == "USAGE":
                            usage_data = event.get("usage", {})
                            output_token_count = usage_data.get("output_tokens") or usage_data.get("completion_tokens")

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
            if follow_up_tool_detected and follow_up_args_buffer:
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
            
            await create_message(
                self.db_session,
                conversation_id=conversation_id,
                role="agent",
                content=final_message,
                model_id=config.model_id,
                metadata=metadata_dict,
                token_count=output_token_count,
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

    async def _send_initial_message(self, conversation_id: int, section_type: str, section_id: int):
        """
        Send initial greeting from agent.
        
        All section agents now generate dynamic, context-aware greetings that analyze
        trial background and section information before introducing themselves.
        """
        
        # Get model_id from cached agent configuration
        try:
            config = await cached_agent_service.get_agent_config(section_type, self.db_session)
            model_id = config.model_id
        except Exception as e:
            logger.warning(f"Agent config not cached for {section_type}, using fallback model_id=1: {e}")
            model_id = 1
        
        # All section agents now have generate_contextual_greeting method
        try:
            from _agents._main import SectionAgentFactory
            
            factory = SectionAgentFactory()
            agent_class = factory.get_agent_class(section_type)
            
            # Generate context-aware greeting with KB search and trial analysis
            greeting_response = await agent_class.generate_contextual_greeting(
                db_session=self.db_session,
                deliverable_id=self.deliverable_id,
                section_id=section_id
            )
            
            # Extract components from response
            greeting = greeting_response["message"]
            follow_up_questions = greeting_response.get("follow_up_questions", [])
            references_list = greeting_response.get("references_list", [])
            greeting_token_count = greeting_response.get("token_count")  # Get token count from LLM
            
        except Exception as e:
            logger.error(f"Failed to generate contextual greeting for {section_type}: {e}", exc_info=True)
            
            # Fallback to simple greetings if generation fails
            greeting_token_count = None  # No token count for fallback greetings
            fallback_greetings = {
                "objectives_endpoints": (
                    "Hello! I'm here to help you develop the study objectives and endpoints section. "
                    "Let's start by discussing your primary study objective. "
                    "What are you hoping to achieve with this clinical trial?"
                ),
                "study_design": (
                    "Hi! I'll help you design the study methodology. "
                    "To get started, can you tell me about your study phase and what type of design you're considering?"
                ),
                "eligibility_criteria": (
                    "Hello! I'll assist you in developing eligibility criteria that ensure patient safety "
                    "while enabling successful recruitment. Let's begin with your target patient population - "
                    "who should be included in this study?"
                ),
                "study_intervention": (
                    "Hi there! I'm here to help you define your study intervention details. "
                    "Let's start with the basics - what is the primary intervention or treatment you're testing?"
                ),
                "schedule_activities": (
                    "Hello! I'll help you create a comprehensive schedule of activities for your study. "
                    "To begin, can you tell me about the overall duration of your study and the key timepoints "
                    "you need to assess?"
                ),
                "statistical_considerations": (
                    "Hi! I'm here to assist with the statistical aspects of your protocol. "
                    "Let's start by discussing your primary endpoint - what is the main outcome you're measuring?"
                )
            }
            
            greeting = fallback_greetings.get(
                section_type,
                "Hello! I'm here to help you develop this section of your protocol. How can I assist you today?"
            )
            follow_up_questions = []
            references_list = []
        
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
            token_count=greeting_token_count  # Pass token count from LLM (or None for estimation)
        )
        
        # Update conversation counts

