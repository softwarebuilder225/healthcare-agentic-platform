"""
Chat utilities and conversation management - Core business logic
"""
import asyncio
import time
from typing import Dict, List, Any, Optional, Union, AsyncGenerator
from uuid import UUID, uuid4
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update, delete, desc, asc, func
from sqlalchemy.orm import selectinload
from fastapi import HTTPException
from pydantic import BaseModel
import json

from common.db.dependencies import DBSession
from common.models.protocol.chat_models import StartConversationRequest, GetConversationsRequest, SendMessageRequest, ConversationResponse
from common.sqlalchemy_models.protocol.enum import ConversationStatus, SectionType
from common.sqlalchemy_models.protocol.chat import Conversation, ConversationMessage, ConversationSummary
from common.sqlalchemy_models.protocol.agent import AgentRun, AgentState
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol

from protocol.utils.utils_section import SectionAgentFactory, SectionAgentDeps
from protocol.utils.utils_knowledge_base import KnowledgeBaseService
from protocol.utils.utils_protocol import estimate_appr_token_count

from pydantic_ai import RunContext


class ConversationManager:
    """Core conversation management business logic"""
    
    def __init__(self, db_session: AsyncSession):
        self.db_session = db_session
        self.knowledge_service = KnowledgeBaseService(db_session)
        self.agent_factory = SectionAgentFactory()

    async def start_conversation(self, request: StartConversationRequest) -> str:
        """Start a new conversation for a protocol section"""
        # Validate protocol exists
        protocol = await self._get_protocol(request.protocol_id)
        if not protocol:
            raise HTTPException(status_code=404, detail="Protocol not found")

        # Ensure section_type is properly converted to enum object
        if isinstance(request.section_type, str):
            try:
                section_type = SectionType(request.section_type)
            except ValueError:
                raise HTTPException(
                    status_code=404,
                    detail=f"Invalid Section type: {request.section_type}"
                )
        else:
            section_type = request.section_type
        
        # Create new conversation
        conversation = Conversation(
            protocol_id=request.protocol_id,
            section_type=section_type.value,
            title=request.title or f"{section_type.value.replace('_', ' ').title()} Development",
            created_by=request.user_id
        )
        
        self.db_session.add(conversation)
        await self.db_session.commit()

        # Initialize agent state
        await self._initialize_agent_state(conversation.id, section_type)

        # Send initial message from agent
        await self._send_initial_agent_message(conversation.id, section_type)
        
        return str(conversation.id)

    async def send_message(self, request: SendMessageRequest) -> ConversationResponse:
        """Send a message in a conversation"""
        # Validate protocol exists
        protocol = await self._get_protocol(request.protocol_id)
        if not protocol:
            raise HTTPException(status_code=404, detail="Protocol not found")
        
        # Get conversation
        conversation = await self._get_conversation(request.conversation_id)
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
        
        # Update last accessed time
        await self._update_last_accessed(request.conversation_id)
        
        # Save user message
        await self._save_message(request.conversation_id, "user", request.message)
        
        # Get or create agent
        agent = self.agent_factory.create_agent(conversation.section_type.value)
        
        # Prepare agent dependencies
        deps = SectionAgentDeps(
            db_session=self.db_session,
            knowledge_service=self.knowledge_service,
            conversation_id=request.conversation_id,
            protocol_id=request.protocol_id
        )
        
        # Get conversation context
        context = await self._build_conversation_context_with_summary(request.conversation_id)
        
        # Run agent
        start_time = time.time()
        
        try:
            # Construct input for agent
            agent_input = f"""
            User message: {request.message}
            
            Conversation context: {context['messages']}
            
            Current gathered information: {context['gathered_info']}
            
            Knowledge base context: {context['knowledge_context']}
            
            Please respond appropriately and determine if we're ready to finalize this section.
            """
            
            # Use section_agent property instead of agent
            response = await agent.section_agent.run(agent_input, deps=deps)
            execution_time = int((time.time() - start_time) * 1000)
            
            # Save agent response
            await self._save_message(request.conversation_id, "agent", response.data.message)
            
            # Save agent run details
            await self._save_agent_run(
                request.conversation_id,
                conversation.section_type.value,
                request.message,
                response.data,
                execution_time
            )

            # Check if summarization is needed
            await self._check_and_create_summary(request.conversation_id, request.model)
            
            # Update agent state
            await self._update_agent_state(request.conversation_id, response.data)
            
            return response.data
            
        except Exception as e:
            # Save error and return user-friendly message
            await self._save_message(request.conversation_id, "agent", f"I encountered an error: {str(e)}")
            return ConversationResponse(
                message="I'm sorry, I encountered an error processing your request. Please try again.",
                finalization_triggered=False
            )

    async def send_message_streaming(self, request: SendMessageRequest) -> AsyncGenerator[Dict[str, Any], None]:
        """Send a message with streaming response"""
        try:
            # Validate protocol exists
            protocol = await self._get_protocol(request.protocol_id)
            if not protocol:
                yield {"type": "error", "message": "Protocol not found"}
                return
            
            # Get conversation
            conversation = await self._get_conversation(request.conversation_id)
            if not conversation:
                yield {"type": "error", "message": "Conversation not found"}
                return
            
            yield {"type": "status", "message": "Processing your message..."}
            
            # Update last accessed time
            await self._update_last_accessed(request.conversation_id)
            
            # Save user message
            await self._save_message(request.conversation_id, "user", request.message)
            
            # Get or create agent
            agent = self.agent_factory.create_agent(conversation.section_type.value)
            
            # Prepare agent dependencies
            deps = SectionAgentDeps(
                db_session=self.db_session,
                knowledge_service=self.knowledge_service,
                conversation_id=request.conversation_id,
                protocol_id=request.protocol_id
            )
            
            # Get conversation context
            context = await self._build_conversation_context_with_summary(request.conversation_id)
            
            yield {"type": "context_loaded", "message": "Context prepared"}
            
            # Run agent with streaming
            start_time = time.time()
            
            agent_input = f"""
            User message: {request.message}
            
            Conversation context: {context['messages']}
            
            Current gathered information: {context['gathered_info']}
            
            Knowledge base context: {context['knowledge_context']}
            
            Please respond appropriately and determine if we're ready to finalize this section.
            """
            
            # Stream the response
            full_response_message = ""
            async for chunk in self._stream_agent_execution(agent, agent_input, deps):
                if chunk.get("type") == "content":
                    full_response_message += chunk.get("content", "")
                yield chunk
            
            execution_time = int((time.time() - start_time) * 1000)
            
            # Create response object
            response_data = ConversationResponse(
                message=full_response_message,
                finalization_triggered=False
            )
            
            # Save agent response
            await self._save_message(request.conversation_id, "agent", full_response_message)
            
            # Save agent run details
            await self._save_agent_run(
                request.conversation_id,
                conversation.section_type.value,
                request.message,
                response_data,
                execution_time
            )
            
            # Update agent state
            await self._update_agent_state(request.conversation_id, response_data)
            
            yield {
                "type": "complete",
                "message": "Response complete",
                "full_response": full_response_message,
                "execution_time": execution_time
            }
            
        except Exception as e:
            yield {"type": "error", "message": f"Error processing message: {str(e)}"}

    async def _stream_agent_execution(self, agent, agent_input: str, deps) -> AsyncGenerator[Dict[str, Any], None]:
        """Stream agent execution"""
        try:
            yield {"type": "status", "message": "Agent thinking..."}
            
            # Run the agent
            response = await agent.section_agent.run(agent_input, deps=deps)
            
            # Extract the message
            message = response.data.message if hasattr(response.data, 'message') else str(response.data)
            
            # Stream the response in chunks
            words = message.split()
            current_chunk = ""
            
            for i, word in enumerate(words):
                current_chunk += word + " "
                
                # Send chunk every few words
                if (i + 1) % 3 == 0 or i == len(words) - 1:
                    yield {
                        "type": "content",
                        "content": current_chunk,
                        "is_final": i == len(words) - 1
                    }
                    current_chunk = ""
                    await asyncio.sleep(0.02)  # Small delay for streaming effect
                    
        except Exception as e:
            yield {"type": "error", "message": f"Agent execution error: {str(e)}"}

    async def get_conversation_history(self, conversation_id: str) -> Dict[str, Any]:
        """Get conversation history with messages and context"""
        conversation = await self._get_conversation_with_messages(conversation_id)

        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
        
        # Get agent state
        agent_state = await self._get_agent_state(conversation_id)
        
        return {
            "conversation_id": conversation_id,
            "section_type": conversation.section_type.value,
            "status": conversation.status.value,
            "messages": [
                {
                    "id": str(msg.id),
                    "role": msg.role,
                    "content": msg.content,
                    "timestamp": msg.created_at.isoformat(),
                    "metadata": msg.metadata
                }
                for msg in conversation.messages
            ],
            "gathered_information": agent_state.gathered_information if agent_state else {},
            "completeness_score": agent_state.completeness_score if agent_state else 0,
            "ready_for_finalization": agent_state.ready_for_finalization if agent_state else False
        }

    async def get_conversations(self, request: GetConversationsRequest) -> List[Dict[str, Any]]:
        """Get all conversations for a protocol_id and section_type"""
        # Validate protocol exists
        protocol = await self._get_protocol(request.protocol_id)
        if not protocol:
            raise HTTPException(status_code=404, detail="Protocol not found")

        # Ensure section_type is properly converted to enum object
        if isinstance(request.section_type, str):
            try:
                section_type = SectionType(request.section_type)
            except ValueError:
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid Section type: {request.section_type}"
                )
        else:
            section_type = request.section_type
        
        conversations = await self._get_all_conversations(request.protocol_id, request.user_id, section_type)
        
        conversation_list = []
        for conv in conversations:
            conversation_list.append({
                "id": str(conv.id),
                "protocol_id": conv.protocol_id,
                "section_type": conv.section_type.value,
                "title": conv.title,
                "status": conv.status.value,
                "created_at": conv.created_at,
                "updated_at": conv.updated_at,
                "message_count": conv.message_count,
                "total_tokens": conv.total_tokens
            })
        
        return conversation_list



# Factory function for dependency injection
async def get_conversation_manager(db: DBSession) -> ConversationManager:
    """Factory function for conversation manager"""
    return ConversationManager(db)
