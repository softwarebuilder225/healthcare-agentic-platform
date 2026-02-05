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
- send_message_with_tools_streaming(): Advanced streaming with tool calls and thinking deltas ⭐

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
✅ send_message_with_tools_streaming() - Shows thinking, tools, output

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
        from common.models.protocol.chat_models import ConversationResponse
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
        # Other section agents: max 3 tool calls per turn (e.g., 2 KB searches + 1 draft_formal_section)
        if section_type == "knowledge_base":
            usage_limits = UsageLimits(tool_calls_limit=1)
            logger.info(f"Knowledge Base Agent: limiting to 1 tool call (Perplexity search)")
        else:
            usage_limits = UsageLimits(tool_calls_limit=3)
        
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
        
        if hasattr(result, 'output') and isinstance(result.output, ConversationResponse):
            response = result.output
            message_content = response.message
            # Prepare metadata without the message (since it's in content)
            metadata_dict = {
                "follow_up_questions": response.follow_up_questions,
                "references_list": response.references_list
            }
        elif hasattr(result, 'output') and isinstance(result.output, KnowledgeSearchResult):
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

    async def send_message_with_tools_streaming(
        self,
        conversation_id: int,
        message: str,
        metadata: Optional[Dict[str, Any]] = None
    ):
        """
        Send a message with ADVANCED tool streaming - shows thinking deltas and tool calls
        
        This method uses agent.iter() to get granular control over the agent's execution,
        allowing us to stream:
        - "Thinking" deltas (agent's internal reasoning)
        - Tool calls (when agent invokes external tools)
        - Final response output
        - Validation errors gracefully
        
        Used for WebSocket connections where real-time UX is critical.
        
        Args:
            conversation_id: Conversation ID
            message: User message content
            metadata: Optional additional metadata
            
        Yields:
            Dict with type and content:
            - {"type": "thinking_delta", "content": "..."} - Agent reasoning chunks
            - {"type": "tool_call", "content": "tool_name"} - Tool being called
            - {"type": "output", "content": "..."} - Final response chunks
            - {"type": "error", "content": "..."} - Error messages
            - {"type": "done", "conversation_id": int} - Completion signal
        """
        from _agents._main import SectionAgentFactory
        from _agents._base import create_agent_with_config
        from my_trials._util.utils_knowledge_base import KnowledgeBaseService
        from pydantic_ai import (
            Agent,
            FinalResultEvent,
            FunctionToolCallEvent,
            FunctionToolResultEvent,
            PartDeltaEvent,
            PartStartEvent,
            ThinkingPartDelta,
            TextPartDelta,
        )
        from common.models.protocol.chat_models import ConversationResponse
        from common.models.protocol.knowledge_base_models import KnowledgeSearchResult
        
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
        
        # Save user message
        await create_message(
            self.db_session,
            conversation_id=conversation_id,
            role="user",
            content=message,
            model_id=config.model_id,
            metadata=metadata
        )
        await self.db_session.commit()
        
        # Set tool call limits based on agent type
        # Knowledge Base Agent: max 1 Perplexity search (Perplexity synthesizes multiple sources internally)
        # Other section agents: max 3 tool calls per turn (e.g., 2 KB searches + 1 draft_formal_section)
        if section_type == "knowledge_base":
            usage_limits = UsageLimits(tool_calls_limit=1)
            logger.info(f"Knowledge Base Agent: limiting to 1 tool call (Perplexity search)")
        else:
            usage_limits = UsageLimits(tool_calls_limit=3)
        
        # Configure model settings with max_output_tokens from agent config
        # This is CRITICAL - Pydantic AI doesn't use Agent() max_tokens, it needs model_settings
        model_settings = {
            "max_tokens": config.max_output_tokens  # Use the configured max_output_tokens from database
        }
        logger.info(f"Running agent with max_output_tokens={config.max_output_tokens}")
        
        # Stream with granular control using agent.iter()
        # Strategy: Stream detailed intermediary steps (thinking, tool calls) for UX
        # Then send the COMPLETE structured JSON response at the end (not chunks)
        # This ensures we get references, follow-up questions, and full metadata
        full_response_text = ""
        perplexity_results_to_save = None  # Track KB results for DB storage
        agent_response = None
        
        try:
            async with agent.iter(
                message, 
                deps=deps, 
                usage_limits=usage_limits,
                model_settings=model_settings  # Pass max_tokens here!
            ) as run:
                async for node in run:
                    # Model is generating response
                    if Agent.is_model_request_node(node):
                        # Stream status update
                        yield {
                            "type": "status",
                            "content": "Agent is thinking...",
                            "metadata": {}
                        }
                        
                        async with node.stream(run.ctx) as request_stream:
                            
                            # Stream intermediary events ONLY (thinking, not text chunks)
                            async for event in request_stream:
                                if isinstance(event, PartStartEvent):
                                    pass  # New part starting
                                    
                                elif isinstance(event, PartDeltaEvent):
                                    # Stream "thinking" deltas (agent's reasoning) - DETAILED
                                    if isinstance(event.delta, ThinkingPartDelta):
                                        yield {
                                            "type": "thinking_delta",
                                            "content": event.delta.content_delta,
                                            "metadata": {}
                                        }
                                    # ⭐ STREAM text deltas for real-time UX!
                                    elif isinstance(event.delta, TextPartDelta):
                                        # Accumulate for storage
                                        full_response_text += event.delta.content_delta
                                        
                                        # 🚀 ALSO stream to user for real-time feedback
                                        yield {
                                            "type": "output",
                                            "content": event.delta.content_delta,
                                            "metadata": {}
                                        }
                                        
                                elif isinstance(event, FinalResultEvent):
                                    # Don't break! Let the stream complete naturally
                                    pass
                            
                            # Get the final structured output after streaming completes
                            validation_error_occurred = False
                            try:
                                # Status update before final processing
                                yield {
                                    "type": "status",
                                    "content": "Preparing structured response...",
                                    "metadata": {}
                                }
                                
                                # Get the final result from the stream
                                # This will validate the structured output
                                # Note: request_stream.get() is NOT async, it's synchronous
                                agent_response = request_stream.get()
                                
                                # ============================================================================
                                # DEFENSE-IN-DEPTH: Multiple layers to prevent ModelResponse objects from
                                # reaching the frontend. This is a rare race condition where the agent
                                # response contains only tool calls, not text. We have 4 layers of defense:
                                # 1. [HERE] Detect tool-only responses and skip text extraction
                                # 2. [Line ~1031] Safety check after string conversion
                                # 3. [Line ~1039] Final check before sending to frontend
                                # 4. [Line ~870] Protection in exception handlers
                                # ============================================================================
                                
                                # 🔥 LAYER 1: Check if this is a tool call response, not a final answer
                                # If the ModelResponse only contains ToolCallPart objects, skip processing
                                # and let the agent continue to the tool execution phase
                                if hasattr(agent_response, 'parts'):
                                    from pydantic_ai.messages import ToolCallPart, TextPart
                                    # Check if ALL parts are tool calls (no text parts)
                                    all_tool_calls = all(isinstance(p, ToolCallPart) for p in agent_response.parts)
                                    if all_tool_calls:
                                        logger.info(f"🔧 Agent is making {len(agent_response.parts)} tool call(s), skipping text extraction")
                                        # Log which tools are being called for debugging
                                        tool_names = [p.tool_name for p in agent_response.parts if isinstance(p, ToolCallPart)]
                                        logger.info(f"🔧 Tools being called: {', '.join(tool_names)}")
                                        # Don't try to extract text - this is a tool call request
                                        # Continue to the next node (which will be the tool execution node)
                                        continue
                                
                                # Check if response was truncated due to max_tokens
                                if hasattr(agent_response, 'finish_reason') and agent_response.finish_reason == 'length':
                                    logger.warning("⚠️ Response truncated due to max_tokens limit")
                                    logger.warning(f"Token usage: {agent_response.usage if hasattr(agent_response, 'usage') else 'unknown'}")
                                    
                                    # Try to extract any text from the truncated response first
                                    truncated_text = None
                                    if hasattr(agent_response, 'output') and hasattr(agent_response.output, 'parts'):
                                        from pydantic_ai.messages import TextPart
                                        text_parts = [p.content for p in agent_response.output.parts if isinstance(p, TextPart)]
                                        if text_parts:
                                            truncated_text = '\n'.join(text_parts).strip()
                                    
                                    # Combine any streamed text with truncated text
                                    combined_text = full_response_text or truncated_text
                                    
                                    # If we have ANY text, use it
                                    if combined_text:
                                        logger.info(f"Using truncated response text: {len(combined_text)} chars")
                                        error_message = (
                                            "Note: My response was truncated due to length limits. "
                                            "Here's what I managed to generate:"
                                        )
                                        yield {
                                            "type": "warning",
                                            "content": error_message,
                                            "metadata": {"truncated": True, "reason": "max_tokens"}
                                        }
                                        
                                        yield {
                                            "type": "output",
                                            "content": combined_text,
                                            "metadata": {"truncated": True}
                                        }
                                        
                                        full_response_text = combined_text
                                        validation_error_occurred = True
                                    else:
                                        # No text at all (only tool calls), provide helpful message
                                        logger.warning("Response truncated with no text content - only tool calls")
                                        error_message = (
                                            "I apologize, but my response exceeded the maximum length limit before I could "
                                            "provide an answer. Could you please ask a more specific question or break this "
                                            "into smaller parts?"
                                        )
                                        yield {
                                            "type": "error",
                                            "content": error_message,
                                            "metadata": {"truncated": True, "reason": "max_tokens", "no_text": True}
                                        }
                                        validation_error_occurred = True
                                        full_response_text = error_message
                                
                                # Extract the complete structured response with metadata
                                elif hasattr(agent_response, 'output') and isinstance(agent_response.output, ConversationResponse):
                                    full_response_text = agent_response.output.message.strip()
                                elif hasattr(agent_response, 'output'):
                                    # 🔥 IMPORTANT: Extract text from ModelResponse, don't stringify the whole object!
                                    # If it's a ModelResponse with parts, extract the text parts
                                    if hasattr(agent_response.output, 'parts'):
                                        # It's a ModelResponse - extract TextPart content
                                        from pydantic_ai.messages import TextPart
                                        text_parts = [p.content for p in agent_response.output.parts if isinstance(p, TextPart)]
                                        if text_parts:
                                            full_response_text = '\n'.join(text_parts).strip()
                                        else:
                                            # No text parts found, use accumulated streamed text
                                            full_response_text = full_response_text or "I apologize, but I couldn't generate a proper response."
                                    else:
                                        # Try to convert to string as fallback
                                        full_response_text = str(agent_response.output).strip()
                                else:
                                    full_response_text = full_response_text or str(agent_response).strip()
                                    
                            except Exception as validation_error:
                                # Handle Pydantic validation errors gracefully
                                logger.error(f"Validation error during streaming: {validation_error}")
                                logger.error(f"Validation error type: {type(validation_error).__name__}")
                                
                                # 🔥 DEBUG: Capture the raw response that caused the error
                                logger.error(f"🔥 RAW AGENT RESPONSE that failed validation:")
                                logger.error(f"🔥 full_response_text collected so far: {full_response_text[:1000] if full_response_text else 'EMPTY'}")
                                
                                # Try to get the raw response from the stream if possible
                                if hasattr(request_stream, '_raw_response'):
                                    logger.error(f"🔥 Raw stream response: {request_stream._raw_response}")
                                
                                # Log the actual validation error details
                                import traceback
                                logger.error(f"🔥 Full traceback:\n{traceback.format_exc()}")
                                
                                validation_error_occurred = True
                                
                                error_message = (
                                    "I encountered an issue formatting my response. "
                                    "Let me provide you with a simplified answer instead."
                                )
                                
                                logger.info(f"About to yield error message to WebSocket")
                                yield {
                                    "type": "error",
                                    "content": error_message,
                                    "metadata": {}
                                }
                                logger.info(f"Error message yielded successfully")
                                
                                # Send any text we managed to generate
                                if full_response_text:
                                    # 🔥 LAYER 4 DEFENSE: Protection in exception handlers
                                    # Ensure we're not sending ModelResponse strings even during error handling
                                    if 'ModelResponse(' in full_response_text or 'ToolCallPart(' in full_response_text:
                                        logger.error(f"🔥 LAYER 4: ModelResponse object detected in error handler! Replacing.")
                                        full_response_text = "I apologize, but I encountered an error processing that request."
                                    
                                    logger.info(f"Yielding partial response: {len(full_response_text)} chars")
                                    yield {
                                        "type": "output",
                                        "content": full_response_text,
                                        "metadata": {}
                                    }
                                else:
                                    # No text generated, provide fallback
                                    full_response_text = "I apologize, but I encountered an error processing that request."
                                    logger.info(f"Yielding fallback message")
                                    yield {
                                        "type": "output",
                                        "content": full_response_text,
                                        "metadata": {}
                                    }
                            
                            # If validation error occurred, set agent_response to None
                            # so we use full_response_text for saving the message
                            if validation_error_occurred:
                                agent_response = None
                    
                    # Agent is calling tools
                    elif Agent.is_call_tools_node(node):
                        yield {
                            "type": "tool_call_start",
                            "content": "Consulting knowledge base...",
                            "metadata": {}
                        }
                        
                        async with node.stream(run.ctx) as handle_stream:
                            async for event in handle_stream:
                                if isinstance(event, FunctionToolCallEvent):
                                    # Stream detailed tool call information
                                    tool_name = event.part.tool_name
                                    tool_display_name = {
                                        "search_knowledge_base": "Searching clinical trial database",
                                        "search_similar_protocols": "Analyzing similar protocols",
                                        "validate_dosing_regimen": "Validating dosing regimen",
                                        "generate_dose_modifications": "Generating dose modifications",
                                        "assess_drug_interactions": "Assessing drug interactions"
                                    }.get(tool_name, f"Using tool: {tool_name}")
                                    
                                    yield {
                                        "type": "tool_call",
                                        "content": tool_display_name,
                                        "metadata": {
                                            "tool_name": tool_name,
                                            "tool_args": event.part.args if hasattr(event.part, 'args') else {}
                                        }
                                    }
                                
                                elif isinstance(event, FunctionToolResultEvent):
                                    # Stream tool completion status
                                    yield {
                                        "type": "tool_result",
                                        "content": "Retrieved relevant information",
                                        "metadata": {}
                                    }
                    
                    # Agent finished
                    elif Agent.is_end_node(node):
                        assert run.result is not None
                        agent_response = run.result
                        logger.info(f"Agent finished. Result type: {type(agent_response)}")
                        if hasattr(agent_response, 'output'):
                            logger.info(f"Agent output type: {type(agent_response.output)}")
                            # 🔥 DEBUG: Log the raw output content
                            logger.info(f"🔥 Agent raw output: {agent_response.output}")
                            if hasattr(agent_response.output, '__dict__'):
                                logger.info(f"🔥 Agent output dict: {agent_response.output.__dict__}")
            
            # Parse final response
            logger.info(f"Parsing final response. agent_response exists: {agent_response is not None}")
            
            # 🔥 DEBUG: Log full_response_text before parsing
            logger.info(f"🔥 full_response_text length: {len(full_response_text) if full_response_text else 0}")
            logger.info(f"🔥 full_response_text preview: {full_response_text[:500] if full_response_text else 'EMPTY'}")
            
            # Extract token count from Pydantic AI result
            # For context tracking, we need the OUTPUT tokens (agent's response content)
            output_token_count = None
            if agent_response and hasattr(agent_response, 'usage'):
                usage = agent_response.usage()
                output_token_count = usage.output_tokens  # Output tokens from the LLM response
                logger.info(f"Captured output token count: {output_token_count}")
            
            if agent_response and hasattr(agent_response, 'output'):
                logger.info(f"🔥 Attempting to parse agent_response.output")
                logger.info(f"🔥 agent_response.output type: {type(agent_response.output)}")
                logger.info(f"🔥 Is ConversationResponse? {isinstance(agent_response.output, ConversationResponse)}")
                
                if isinstance(agent_response.output, ConversationResponse):
                    logger.info(f"Successfully parsed ConversationResponse with metadata")
                    response_dict = {
                        "message": agent_response.output.message,
                        "follow_up_questions": agent_response.output.follow_up_questions,
                        "references_list": agent_response.output.references_list
                    }
                    logger.info(f"Follow-up questions: {len(agent_response.output.follow_up_questions)}")
                    logger.info(f"References: {len(agent_response.output.references_list)}")
                    final_message = response_dict["message"]
                    # Prepare metadata with ALL structured data
                    metadata_dict = {
                        "follow_up_questions": agent_response.output.follow_up_questions,
                        "references_list": agent_response.output.references_list
                    }
                    
                    # 🔥 FIX: With structured output (ConversationResponse), TextPartDelta events don't fire
                    # So the message was NOT streamed. Send the complete response now!
                    # ALWAYS send output when we have a ConversationResponse (even if message is empty string)
                    yield {
                        "type": "output",
                        "content": final_message,
                        "metadata": metadata_dict  # Include all structured data (refs, follow-ups)
                    }
                    
                elif isinstance(agent_response.output, KnowledgeSearchResult):
                    logger.info(f"Successfully parsed KnowledgeSearchResult with Perplexity data")
                    kb_response = agent_response.output
                    final_message = kb_response.message
                    # Prepare metadata
                    metadata_dict = {
                        "follow_up_questions": kb_response.follow_up_questions or [],
                        "references_list": []
                    }
                    # Store Perplexity results for saving
                    if kb_response.perplexity_results:
                        perplexity_results_to_save = kb_response.perplexity_results
                        logger.info(f"Captured {len(perplexity_results_to_save)} Perplexity result(s) for DB storage")
                    
                    # Send output with metadata
                    yield {
                        "type": "output",
                        "content": final_message,
                        "metadata": metadata_dict
                    }
                    
                else:
                    logger.warning(f"Agent output is not ConversationResponse, type: {type(agent_response.output)}")
                    
                    # 🔥 IMPORTANT: Extract text from ModelResponse, don't stringify the whole object!
                    if hasattr(agent_response.output, 'parts'):
                        # It's a ModelResponse - extract TextPart content
                        from pydantic_ai.messages import TextPart
                        text_parts = [p.content for p in agent_response.output.parts if isinstance(p, TextPart)]
                        if text_parts:
                            final_message = '\n'.join(text_parts)
                        else:
                            # No text parts found, use accumulated streamed text
                            final_message = full_response_text or "I apologize, but I couldn't generate a proper response."
                            logger.warning(f"No TextParts found in ModelResponse, using full_response_text: {len(final_message)} chars")
                    else:
                        # Not a ModelResponse, try string conversion
                        final_message = str(agent_response.output)
                        
                        # 🔥 LAYER 2 DEFENSE: Ensure we didn't stringify a ModelResponse object
                        # This catches rare race conditions where tool calls slip through Layer 1
                        if 'ModelResponse(' in final_message or 'ToolCallPart(' in final_message:
                            logger.error(f"🔥 LAYER 2: Stringified ModelResponse detected in final_message!")
                            logger.error(f"🔥 This should not happen - using full_response_text instead")
                            final_message = full_response_text or "I apologize, but I encountered an error generating a response."
                    
                    metadata_dict = {}
                    
                    # 🔥 LAYER 3 DEFENSE: Final safety check before sending to frontend
                    # Last line of defense - never let ModelResponse objects reach the user
                    if 'ModelResponse(' in final_message or 'ToolCallPart(' in final_message:
                        logger.error(f"🔥 LAYER 3 EMERGENCY: ModelResponse object detected in output! Replacing with error message.")
                        logger.error(f"🔥 Bad content preview: {final_message[:200]}")
                        final_message = "I apologize, but I encountered a technical error. Please try rephrasing your question."
                        metadata_dict["error"] = "model_response_leak"
                    
                    # Send text-only output (no metadata for non-structured responses)
                    yield {
                        "type": "output",
                        "content": final_message,
                        "metadata": metadata_dict
                    }
            else:
                logger.warning(f"No agent_response or no output attribute, using full_response_text")
                
                # 🔥 CRITICAL: If full_response_text looks like a ModelResponse object string, clear it
                if full_response_text and ('ModelResponse(' in full_response_text or 'ToolCallPart(' in full_response_text):
                    logger.error(f"🔥 Detected ModelResponse object in full_response_text! Clearing it.")
                    logger.error(f"🔥 Bad content preview: {full_response_text[:500]}")
                    full_response_text = ""
                
                final_message = full_response_text or "I apologize, but I encountered an error generating a response."
                metadata_dict = {}
                
                # Send whatever text we have as output
                if final_message:
                    yield {
                        "type": "output",
                        "content": final_message,
                        "metadata": metadata_dict
                    }
            
            # Don't try to save empty messages
            if not final_message or final_message.strip() == "":
                logger.warning("Attempted to save empty message, using fallback")
                final_message = "I apologize, but I encountered an error generating a response."
                metadata_dict = {"error": "empty_response"}
            
            # Save agent response with output token count
            await create_message(
                self.db_session,
                conversation_id=conversation_id,
                role="agent",
                content=final_message,
                model_id=config.model_id,
                metadata=metadata_dict,
                token_count=output_token_count  # Use output tokens for context tracking
            )
            
            # Save KB results if present (in SAME transaction)
            if perplexity_results_to_save and section_type == "knowledge_base":
                await kb_service.save_agent_results(
                    perplexity_results_to_save,
                    conversation_id
                )
            
            await self.db_session.commit()
            
            # Trigger background summarization check
            trigger_background_summarization(
                self.deliverable_id, conversation_id, conversation.section_id
            )
            
            # Send done message with metadata so frontend can display it
            yield {
                "type": "done",
                "content": "",
                "metadata": metadata_dict  # Include follow-up questions and references
            }
            
        except json.JSONDecodeError as json_err:
            # Handle JSON parsing errors (usually from truncated responses)
            logger.error(f"JSON parsing error in send_message_with_tools_streaming: {json_err}")
            logger.error(f"Partial response collected: {full_response_text[:500]}...")
            
            error_message = (
                "I apologize, but my response was too long and got cut off. "
                "Let me try to provide a more concise answer. Could you please rephrase your question "
                "or ask about a specific aspect?"
            )
            
            yield {
                "type": "error",
                "content": error_message,
                "metadata": {}
            }
            
            # Save what we have
            if full_response_text:
                await create_message(
                    self.db_session,
                    conversation_id=conversation_id,
                    role="agent",
                    content=full_response_text,
                    model_id=config.model_id,
                    metadata={"truncated": True, "error": "json_parse_error"}
                )
                await self.db_session.commit()
            
            yield {
                "type": "done",
                "content": "",
                "metadata": {"truncated": True, "error": "json_parse_error"}
            }
        
        except Exception as e:
            # Check if it's a retry exhaustion error
            error_str = str(e).lower()
            if "exceeded maximum retries" in error_str or "max retries" in error_str:
                logger.error(f"Agent exceeded validation retries: {e}")
                
                error_message = (
                    "I apologize, but I'm having difficulty formatting my response properly. "
                    "This usually happens when the response is too complex or too long. "
                    "Could you please try asking your question in a more specific way?"
                )
                
                yield {
                    "type": "error",
                    "content": error_message,
                    "metadata": {}
                }
                
                # Save any partial text we collected
                error_metadata = {"error": "validation_retry_exhausted", "raw_error": str(e)}
                if full_response_text:
                    await create_message(
                        self.db_session,
                        conversation_id=conversation_id,
                        role="agent",
                        content=full_response_text,
                        model_id=config.model_id,
                        metadata=error_metadata
                    )
                    await self.db_session.commit()
                else:
                    # No text at all - save a fallback message
                    error_metadata = {"error": "validation_retry_exhausted_no_output", "raw_error": str(e)}
                    await create_message(
                        self.db_session,
                        conversation_id=conversation_id,
                        role="agent",
                        content="I apologize, but I encountered an error processing your request.",
                        model_id=config.model_id,
                        metadata=error_metadata
                    )
                    await self.db_session.commit()
                
                yield {
                    "type": "done",
                    "content": "",
                    "metadata": error_metadata
                }
            else:
                # Generic error handling
                logger.error(f"Error in send_message_with_tools_streaming: {e}")
                
                generic_error_metadata = {"error": str(e)}
                
                # Try to save any partial response
                if full_response_text:
                    try:
                        await create_message(
                            self.db_session,
                            conversation_id=conversation_id,
                            role="agent",
                            content=full_response_text,
                            model_id=config.model_id,
                            metadata=generic_error_metadata
                        )
                        await self.db_session.commit()
                    except Exception as save_err:
                        logger.error(f"Failed to save partial response: {save_err}")
                
                yield {
                    "type": "error",
                    "content": f"An error occurred: {str(e)}",
                    "metadata": generic_error_metadata
                }
                
                yield {
                    "type": "done",
                    "content": "",
                    "metadata": generic_error_metadata
                }

    async def send_message_with_tools_streaming_using_ag_ui(
        self,
        conversation_id: int,
        message: str,
        metadata: Optional[Dict[str, Any]] = None
    ):
        """
        Send a message with ADVANCED tool streaming - shows thinking deltas and tool calls
        
        This method uses agent.iter() to get granular control over the agent's execution,
        allowing us to stream:
        - "Thinking" deltas (agent's internal reasoning)
        - Tool calls (when agent invokes external tools)
        - Final response output
        - Validation errors gracefully
        
        Used for WebSocket connections where real-time UX is critical.
        
        Args:
            conversation_id: Conversation ID
            message: User message content
            metadata: Optional additional metadata
            
        Yields:
            Dict with type and content:
            - {"type": "thinking_delta", "content": "..."} - Agent reasoning chunks
            - {"type": "tool_call", "content": "tool_name"} - Tool being called
            - {"type": "output", "content": "..."} - Final response chunks
            - {"type": "error", "content": "..."} - Error messages
            - {"type": "done", "conversation_id": int} - Completion signal
        """
        import json
        from starlette.requests import Request
        from _agents._main import SectionAgentFactory
        from _agents._base import create_agent_with_config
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
        
        # Save user message
        await create_message(
            self.db_session,
            conversation_id=conversation_id,
            role="user",
            content=message,
            model_id=config.model_id,
            metadata=metadata
        )
        await self.db_session.commit()
        
        # Set tool call limits based on agent type
        # Knowledge Base Agent: max 1 Perplexity search (Perplexity synthesizes multiple sources internally)
        # Other section agents: max 3 tool calls per turn (e.g., 2 KB searches + 1 draft_formal_section)
        if section_type == "knowledge_base":
            usage_limits = UsageLimits(tool_calls_limit=1)
            logger.info(f"Knowledge Base Agent: limiting to 1 tool call (Perplexity search)")
        else:
            usage_limits = UsageLimits(tool_calls_limit=3)
        
        # Configure model settings with max_output_tokens from agent config
        # This is CRITICAL - Pydantic AI doesn't use Agent() max_tokens, it needs model_settings
        model_settings = {
            "max_tokens": config.max_output_tokens  # Use the configured max_output_tokens from database
        }
        logger.info(f"Running agent with max_output_tokens={config.max_output_tokens}")
        
        # Create AGUIAdapter request payload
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
            # Dispatch request to AGUIAdapter and stream events
            response = await AGUIAdapter.dispatch_request(
                request,
                agent=agent,
                deps=deps,
            )

            # Event processing buffers
            sse_buffer = ""
            assistant_text = ""
            metadata_dict = {}
            final_result_flag = False
            final_result_args = ""

            async for chunk in response.body_iterator:
                text = chunk.decode("utf-8") if isinstance(chunk, bytes) else str(chunk)
                sse_buffer += text

                # SSE events are separated by blank lines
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
                            # Incomplete JSON, wait for more chunks
                            sse_buffer = payload + "\n\n" + sse_buffer
                            break

                        # Track assistant text for DB storage only
                        event_type = event.get("type")
                        if event_type == "TOOL_CALL_START":
                            # Detect final_result tool call
                            if event.get("toolCallName") == "final_result":
                                final_result_flag = True
                                final_result_args = ""  # Reset buffer
                                logger.info("Detected final_result tool call - collecting args")
                        elif event_type == "TOOL_CALL_ARGS":
                            # Collect args for final_result tool
                            if final_result_flag:
                                delta = event.get("delta", "")
                                final_result_args += delta

                        # Pass through all events unchanged
                        yield event
                        
            # Extract message from final_result tool if detected
            if final_result_flag and final_result_args:
                try:
                    final_result_data = json.loads(final_result_args)
                    extracted_message = final_result_data.get("message", "")
                    if extracted_message:
                        assistant_text = extracted_message
                    else:
                        logger.warning("final_result parsed but no 'message' key found")
                except json.JSONDecodeError as e:
                    logger.error(f"Failed to parse final_result args: {e}")
            
            # Save agent message to database
            final_message = assistant_text.strip() or "I apologize, but I encountered an error generating a response."
            
            await create_message(
                self.db_session,
                conversation_id=conversation_id,
                role="agent",
                content=final_message,
                model_id=config.model_id,
                metadata=metadata_dict,
                token_count=0,
            )

            await self.db_session.commit()

            trigger_background_summarization(
                self.deliverable_id,
                conversation_id,
                conversation.section_id,
            )

            yield {
                "type": "done",
                "content": "",
                "metadata": metadata_dict,
            }

        except json.JSONDecodeError as json_err:
            logger.error(f"JSON parsing error: {json_err}")
            
            yield {
                "type": "error",
                "content": "I apologize, but I encountered an error processing the response.",
                "metadata": {"error": "json_parse_error"}
            }
            
            yield {
                "type": "done",
                "content": "",
                "metadata": {"error": "json_parse_error"}
            }
        
        except Exception as e:
            logger.error(f"Error in send_message_with_tools_streaming_using_ag_ui: {e}")
            
            error_metadata = {"error": str(e)}
            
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

