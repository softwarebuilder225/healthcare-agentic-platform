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
from fastapi import HTTPException, BackgroundTasks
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
            async with agent.iter(request.message, deps=deps) as run:
                async for node in run:
                    if Agent.is_user_prompt_node(node):
                        yield self.send_message(
                            connection_id,
                            Message(type="user_prompt", message=node.user_prompt)
                        )

                    elif Agent.is_model_request_node(node):
                        yield self.send_message(
                            connection_id,
                            Message(type="model_request_start", message="Model is processing request...")
                        )
                        
                        async with node.stream(run.ctx) as request_stream:
                            final_result_found = False
                            async for event in request_stream:

                                if isinstance(event, PartStartEvent):
                                    yield self.send_message(
                                        connection_id,
                                        Message(type="part_start", message=str(event.part))
                                    )

                                elif isinstance(event, PartDeltaEvent):
                                    if isinstance(event.delta, TextPartDelta):
                                        yield self.send_message(
                                            connection_id,
                                            Message(type="text_delta", message=event.delta.content_delta)
                                        )
                                    elif isinstance(event.delta, ThinkingPartDelta):
                                        yield self.send_message(
                                            connection_id,
                                            Message(type="thinking_delta", message=event.delta.content_delta)
                                        )   
                                    elif isinstance(event.delta, ToolCallPartDelta):
                                        yield self.send_message(
                                            connection_id,
                                            Message(type="tool_args_delta", message=event.delta.args_delta)
                                        )
                                
                                elif isinstance(event, FinalResultEvent):
                                    yield self.send_message(
                                        connection_id,
                                        Message(type="final_result_start", message=event.tool_name)
                                    )
                                    final_result_found = True
                                    break
                            
                            if final_result_found:
                                # Stream the final text output
                                async for output in request_stream.stream_responses():
                                    if isinstance(output, TextPart):
                                        yield self.send_message(
                                            connection_id,
                                            Message(type="output", message=output.parts[-1].content)
                                        )
                                    elif isinstance(output, ModelResponse):
                                        output_parts = output.parts[0]
                                        if isinstance(output_parts, ToolCallPart):
                                            yield self.send_message(
                                                connection_id,
                                                Message(type="tool_call", message=f'Tool: {output_parts.tool_name}, Args: {output_parts.args}')
                                            )
                                    else:
                                        yield self.send_message(
                                            connection_id,
                                            Message(type="output", message=output)
                                        )

                    elif Agent.is_call_tools_node(node):
                        yield self.send_message(
                            connection_id,
                            Message(type="call_tools_start", message="Processing tool calls...")
                        )
                        
                        async with node.stream(run.ctx) as handle_stream:
                            async for event in handle_stream:
                                logger.info(f"Received event: {event}")
                                if isinstance(event, FunctionToolCallEvent):
                                    # yield {
                                    #     'type': 'tool_call',
                                    #     'tool_name': event.part.tool_name,
                                    #     'args': event.part.args,
                                    #     'tool_call_id': event.part.tool_call_id
                                    # }
                                    yield self.send_message(connection_id,Message(type="tool_call", message=event.part.tool_name))

                                elif isinstance(event, FunctionToolResultEvent):
                                    # yield {
                                    #     'type': 'tool_result',
                                    #     'tool_call_id': event.tool_call_id,
                                    #     'result': event.result.content
                                    # }
                                    yield self.send_message(
                                        connection_id,Message(type="tool_result", message=event.result.content))
                    
                    elif Agent.is_end_node(node):
                        assert run.result is not None
                        # yield {
                        #     'type': 'final_output',
                        #     'content': run.result.output
                        # } 
                        yield self.send_message(
                            connection_id,Message(type="final_output", message=run.result.output.message))
                        agent_response = run.result
            # Parse agent response - serialize all fields
            response = conv_manager.parse_agent_response(agent_response)
            agent_logger.log_agent_message(conversation_context["section_type"], response.get('message', 'No message'), is_user=False)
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

        except Exception as e:
            logger.error(f"Error sending personal message to {connection_id}: {e}")
            traceback.print_exc()
            # Remove dead connection
            # await self._remove_dead_connection(connection_id)

    async def _remove_dead_connection(self, connection_id: str):
        """Remove a dead connection from all tracking"""
        if connection_id in self.active_connections:
            del self.active_connections[connection_id]
        
        # Remove from all protocol groups
        for protocol_id, connections in self.protocol_connections.items():
            if connection_id in connections:
                connections.remove(connection_id)
        

websocket_manager = ConnectionManager()
