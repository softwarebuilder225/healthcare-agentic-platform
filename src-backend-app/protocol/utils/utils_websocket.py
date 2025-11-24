import asyncio
import logging
import json
from typing import Dict
from dataclasses import dataclass, asdict
from unittest import result
from protocol._agents._base import create_agent_with_config, AgentConfigurationError
from pydantic_ai import (
    Agent,
    FinalResultEvent,
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    PartDeltaEvent,
    PartStartEvent,
    RunContext,
    ModelResponse,
    TextPart,   
    ToolCallPart,
    TextPartDelta,
    ThinkingPartDelta,
    ToolCallPartDelta,
)
import traceback
from fastapi import WebSocket
from fastapi import HTTPException
logger = logging.getLogger(__name__)


@dataclass
class Message:
    type: str
    message: str


class ConnectionManager:
    def __init__(self):
        # Map of connection_id -> WebSocket instance
        self.active_connections: Dict[str, WebSocket] = {}

    async def connect(self, websocket: WebSocket, connection_id: str):
        """Connect a websocket. If the connection_id already exists, replace the old
        websocket (user refreshed page) and close the previous socket gracefully.

        Allows clients to persist a connection_id (localStorage/cookie) and reuse it
        after refresh without leaking server-side connections.
        """
        try:
            await websocket.accept()

            if connection_id in self.active_connections:
                old_ws = self.active_connections[connection_id]
                try:
                    await old_ws.close(code=1000)
                    logger.info(f"Closed previous WebSocket for reconnection: {connection_id}")
                except Exception as close_err:
                    logger.warning(f"Failed closing previous WebSocket for {connection_id}: {close_err}")
                logger.info(f"Replacing existing WebSocket with new instance for connection_id={connection_id}")
            else:
                logger.info(f"New WebSocket connection established: {connection_id}")

            self.active_connections[connection_id] = websocket

            # Handshake so client knows definitive connection_id (persist it client-side)
            try:
                await websocket.send_text(json.dumps({"type": "handshake", "connection_id": connection_id}))
            except Exception as handshake_err:
                logger.warning(f"Failed sending handshake for {connection_id}: {handshake_err}")
        except Exception as e:
            logger.error(f"Error connecting WebSocket {connection_id}: {e}")
            raise

    def disconnect(self, connection_id: str):
        try:
            if connection_id in self.active_connections:
                del self.active_connections[connection_id]

            logger.info(f"WebSocket disconnected: {connection_id}")
        except Exception as e:
            logger.error(f"Error disconnecting WebSocket {connection_id}: {e}")

    async def send_message(self, connection_id: str, message: Message):
        """Send message to a specific connection"""
        if connection_id in self.active_connections:
            try:
                await self.active_connections[connection_id].send_text(json.dumps(asdict(message)))
            except Exception as e:
                logger.error(f"Error sending personal message to {connection_id}: {e} for message : {message}")
                # Remove dead connection
                await self._remove_dead_connection(connection_id)


    async def send_message_with_tool_call(self, conv_manager, connection_id: str, request):
        # Get conversation context to derive section info
        logger.info(f"Starting send_message_with_tool_call for connection {connection_id}")
        conversation_context = await conv_manager._get_conversation_context(request.conversation_id)
        if not conversation_context:
            raise HTTPException(status_code=404, detail=f"Conversation {request.conversation_id} not found")
        
        # Validate user has access
        if conversation_context["user_id"] != request.user_id:
            raise HTTPException(status_code=403, detail="Access denied to this conversation")
        
        try:
            # Get configured agent using derived context
            agent, deps, summary_metadata = await conv_manager._get_configured_agent(
                section_type=conversation_context["section_type"],
                section_id=conversation_context["section_id"],
                conversation_id=request.conversation_id # Pass conversation_id for chat history context for agent.run()
            )
            
            # Save user message with model ID from config
            await conv_manager._save_message(
                conversation_id=request.conversation_id,
                role="user",
                content=request.message,
                model_id=deps.config.model_id,
                additional_metadata=request.additional_metadata
            )
            agent_response = ""
            full_response_text = ""
            
            async with agent.iter(request.message, deps=deps) as run:
                async for node in run:
                    if Agent.is_model_request_node(node): 
                        # Stream status update
                        yield self.send_message(
                            connection_id,
                            Message(type="status", message="Agent is thinking...")
                        )
                        
                        async with node.stream(run.ctx) as request_stream:
                            # Stream intermediary events (thinking, NOT text chunks)
                            # Wait for complete JSON response at the end
                            async for event in request_stream:
                                if isinstance(event, PartStartEvent):
                                    pass  # New part starting
                                    
                                elif isinstance(event, PartDeltaEvent):
                                    # Stream thinking deltas - DETAILED
                                    if isinstance(event.delta, ThinkingPartDelta):
                                        yield self.send_message(
                                            connection_id,
                                            Message(type="thinking_delta", message=event.delta.content_delta)
                                        )
                                    # DON'T stream text deltas - accumulate for complete JSON response
                                    elif isinstance(event.delta, TextPartDelta):
                                        text_delta = event.delta.content_delta
                                        if text_delta:
                                            full_response_text += text_delta
                                    
                                elif isinstance(event, FinalResultEvent):
                                    # Don't break! Let the stream complete naturally
                                    pass
                            
                            # Get the final structured output after streaming completes
                            try:
                                # Status update
                                yield self.send_message(
                                    connection_id,
                                    Message(type="status", message="Preparing structured response...")
                                )
                                
                                # Get the final result from the stream
                                # Note: request_stream.get() is synchronous, not async!
                                agent_response = request_stream.get()
                                
                                # Check if response was truncated due to max_tokens
                                if hasattr(agent_response, 'finish_reason') and agent_response.finish_reason == 'length':
                                    logger.warning("⚠️ Response truncated due to max_tokens limit")
                                    logger.warning(f"Token usage: {agent_response.usage if hasattr(agent_response, 'usage') else 'unknown'}")
                                    
                                    # Send warning to user
                                    if full_response_text:
                                        yield self.send_message(
                                            connection_id,
                                            Message(
                                                type="warning",
                                                message="Note: My response was truncated due to length limits. Here's what I managed to generate:"
                                            )
                                        )
                                        yield self.send_message(
                                            connection_id,
                                            Message(type="output", message=full_response_text)
                                        )
                                    else:
                                        yield self.send_message(
                                            connection_id,
                                            Message(
                                                type="error",
                                                message="I apologize, but my response exceeded the maximum length limit. Could you please ask a more specific question or break this into smaller parts?"
                                            )
                                        )
                                        full_response_text = "Response truncated due to length limits."
                                    
                                    # Save and return
                                    await conv_manager._save_message(
                                        conversation_id=request.conversation_id,
                                        role="agent",
                                        content=full_response_text,
                                        model_id=deps.config.model_id,
                                        additional_metadata={"truncated": True, "reason": "max_tokens"}
                                    )
                                    return
                                
                                # Extract the complete structured response
                                if not full_response_text:
                                    if hasattr(agent_response, 'output'):
                                        if hasattr(agent_response.output, 'message'):
                                            full_response_text = agent_response.output.message.strip()
                                        else:
                                            full_response_text = str(agent_response.output).strip()
                                    else:
                                        full_response_text = str(agent_response).strip()
                                
                            except Exception as validation_error:
                                # Handle Pydantic validation errors
                                logger.error(f"Validation error during streaming: {validation_error}")
                                logger.error(f"Full traceback:\n{traceback.format_exc()}")
                                
                                # Send error message to user
                                error_message = (
                                    "I encountered an issue formatting my response. "
                                    "Let me try to provide you with a simplified answer instead."
                                )
                                yield self.send_message(
                                    connection_id,
                                    Message(type="error", message=error_message)
                                )
                                
                                # Try to send any text content that was generated
                                if full_response_text:
                                    yield self.send_message(
                                        connection_id,
                                        Message(type="output", message=full_response_text)
                                    )
                                
                                # Save a simplified response
                                await conv_manager._save_message(
                                    conversation_id=request.conversation_id,
                                    role="agent",
                                    content=full_response_text or "I apologize, but I encountered an error processing that request.",
                                    model_id=deps.config.model_id,
                                    additional_metadata={"validation_error": str(validation_error)}
                                )
                                return

                    elif Agent.is_call_tools_node(node):
                        yield self.send_message(
                            connection_id,
                            Message(type="call_tools_start", message="Consulting knowledge base...")
                        )
                        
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
                                    
                                    yield self.send_message(
                                        connection_id,
                                        Message(type="tool_call", message=tool_display_name)
                                    )
                    
                    elif Agent.is_end_node(node):
                        assert run.result is not None
                        agent_response = run.result
            
            # Parse agent response - serialize all fields
            response = conv_manager.parse_agent_response(agent_response)
            
            # Save agent response
            await conv_manager._save_message(
                conversation_id=request.conversation_id,
                role="agent",
                content=response.get('message', 'No message'),
                model_id=deps.config.model_id,
                additional_metadata=response.get('section_data', {})
            )
            
            response["conversation_id"] = request.conversation_id

            # Create background task directly
            asyncio.create_task(
                conv_manager._background_check_and_create_summary(
                    conversation_id=request.conversation_id
                )
            )

        except AgentConfigurationError as e:
            logger.error(f"Agent configuration error: {e}")
            yield self.send_message(
                connection_id,
                Message(type="error", message=f"Agent configuration error: {str(e)}")
            )
        except Exception as e:
            logger.error(f"Error sending personal message to {connection_id}: {e}")
            traceback.print_exc()
            yield self.send_message(
                connection_id,
                Message(type="error", message=f"An error occurred: {str(e)}")
            )

    async def _remove_dead_connection(self, connection_id: str):
        """Remove a dead connection from all tracking"""
        if connection_id in self.active_connections:
            del self.active_connections[connection_id]
        
        # Remove from all protocol groups
        for protocol_id, connections in self.active_connections.items():
            if connection_id in connections:
                connections.remove(connection_id)
        

websocket_manager = ConnectionManager()
