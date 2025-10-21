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
from protocol.utils.agent_logger import get_agent_logger
from fastapi import HTTPException
logger = logging.getLogger(__name__)


@dataclass
class Message:
    type: str
    message: str


class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}

    async def connect(self, websocket: WebSocket, connection_id: str):
        try:
            await websocket.accept()
            self.active_connections[connection_id] = websocket
            
            logger.info(f"WebSocket connected: {connection_id}")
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

            # Log user message to agent logger
            agent_logger = get_agent_logger()
            agent_logger.log_agent_message(conversation_context["section_type"], request.message, is_user=True)
            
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
                        async with node.stream(run.ctx) as request_stream:
                            final_result_found = False
                            async for event in request_stream:

                                if isinstance(event, PartStartEvent):
                                    if isinstance(event, PartDeltaEvent):
                                        if isinstance(event.delta, ThinkingPartDelta):
                                            yield self.send_message(
                                                connection_id,
                                                Message(type="thinking_delta", message=event.delta.content_delta)
                                            )   
                                elif isinstance(event, FinalResultEvent):
                                    final_result_found = True
                                    break
                            
                            if final_result_found:
                                try:
                                    # Stream the final text output with validation error handling
                                    async for output in request_stream.stream_output():
                                        full_response_text = output.message.strip() # Accumulate full response text
                                        yield self.send_message(
                                            connection_id,
                                            Message(type="output", message=output.message)
                                        )
                                except Exception as validation_error:
                                    # Handle Pydantic validation errors
                                    logger.error(f"Validation error during streaming: {validation_error}")
                                    
                                    # Send error message to user
                                    error_message = (
                                        "I encountered an issue formatting my response. "
                                        "Let me try to provide you with a simplified answer instead."
                                    )
                                    yield self.send_message(
                                        connection_id,
                                        Message(type="error", message=error_message)
                                    )
                                    
                                    # Try to extract any text content that was generated
                                    # before validation failed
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
                            Message(type="call_tools_start", message="Taking help from our Tools...")
                        )
                        
                        async with node.stream(run.ctx) as handle_stream:
                            async for event in handle_stream:
                                if isinstance(event, FunctionToolCallEvent):
                                    yield self.send_message(
                                        connection_id,
                                        Message(type="tool_call", message=event.part.tool_name)
                                    )
                    
                    elif Agent.is_end_node(node):
                        assert run.result is not None
                        agent_response = run.result
            
            # Parse agent response - serialize all fields
            response = conv_manager.parse_agent_response(agent_response)
            agent_logger.log_agent_message(
                conversation_context["section_type"], 
                response.get('message', 'No message'), 
                is_user=False
            )
            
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
