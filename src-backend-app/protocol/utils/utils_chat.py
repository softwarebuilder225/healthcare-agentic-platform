"""
Conversation Manager and API Layer for Protocol Development System
"""
import logging
import asyncio
from typing import Dict, List, Any, Optional, AsyncGenerator
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update, delete, desc, func, and_, or_
from sqlalchemy.orm import selectinload
from fastapi import HTTPException, BackgroundTasks
from pydantic import BaseModel

from common.models.protocol.knowledge_base_models import KnowledgeBaseDeps
from common.models.protocol.chat_models import SendMessageForm, ConversationResponse, GetConversationsForSectionForm, ConversationSummaryResponse
from common.sqlalchemy_models.protocol.chat import Conversation, ConversationMessage, ConversationSummary
from common.sqlalchemy_models.protocol.sections import SectionList, SectionAgentRelation
from common.sqlalchemy_models.protocol.agent import AgentState, AgentMaster
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.enum import AgentType
from common.models.protocol.knowledge_base_models  import KnowledgeSearchResult
from common.sqlalchemy_models.protocol.knowledge_base import (
    KnowledgeBaseAgentResults,
    ResearchQuery
)

from protocol._agents._main import SectionAgentFactory
from protocol._agents._base import create_agent_with_config, AgentConfigurationError
from protocol.utils.utils_knowledge_base import KnowledgeBaseService
from protocol.knowledge_base.knowledge_base_helper_functions import KnowledgeBaseHelper
from protocol.utils.utils_protocol import estimate_appr_token_count
from protocol.utils.agent_logger import get_agent_logger

logger = logging.getLogger(__name__)


class UpdateConversationRequest(BaseModel):
    title: Optional[str] = None
    status: Optional[str] = None
    max_context_length: Optional[int] = None
    temperature: Optional[float] = None


class ConversationManager:
    def __init__(self, db_session: AsyncSession, user_id: int, protocol_id: int):
        """
        Initialize ConversationManager with protocol and user context
        
        Args:
            db_session: Database session
            user_id: User ID for authorization and ownership
            protocol_id: Protocol ID for scope (required, not Optional)
        """
        self.db_session = db_session
        self.user_id = user_id
        self.protocol_id = protocol_id
        self.knowledge_service = KnowledgeBaseService(db_session, protocol_id=protocol_id)
        self.agent_factory = SectionAgentFactory()

    async def get_primary_agent_for_section(self, section_id: int) -> Optional[SectionAgentRelation]:
        """Get the primary agent for a section"""
        stmt = select(SectionAgentRelation).where(
            SectionAgentRelation.protocol_id == self.protocol_id,
            SectionAgentRelation.section_id == section_id,
            SectionAgentRelation.is_primary == True
        )
        result = await self.db_session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_section_type_from_section_id(self, section_id: int) -> str:
        """Get section_type from section_id"""
        stmt = select(SectionList.section_type).where(SectionList.id == section_id)
        result = await self.db_session.execute(stmt)
        section_type_enum = result.scalar_one_or_none()
        
        if not section_type_enum:
            raise HTTPException(status_code=404, detail=f"Section with ID {section_id} not found")
        
        # Convert enum to string value
        return section_type_enum.value

    async def _get_configured_agent(self, section_type: str, section_id: Optional[int]=None, conversation_id: Optional[int]=None) -> Any:
        """Get an agent with strict database configuration"""
        try:
            agent_instance = self.agent_factory.get_agent_class(section_type)

            agent, deps, summary_metadata = await create_agent_with_config(
                agent_instance=agent_instance,
                db_session=self.db_session,
                protocol_id=self.protocol_id,
                section_id=section_id,
                conversation_id=conversation_id,
                knowledge_base_service=self.knowledge_service
            )

            return agent, deps, summary_metadata

        except AgentConfigurationError as e:
            logger.error(f"Agent configuration error: {e}")
            raise
        except Exception as e:
            logger.error(f"Error getting configured agent: {e}")
            raise AgentConfigurationError(f"Failed to configure {section_type} agent: {str(e)}")

    async def get_or_create_latest_conversation(
        self, 
        section_id: int, 
        message_limit: int = 50, 
        force_new: bool = False,
        title: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Get or create the latest conversation for a section
        
        Args:
            section_id: Section ID
            message_limit: Number of messages to return
            force_new: If True, always create a new conversation
            title: Optional custom title for new conversations
        """

        # Get the primary agent for this section
        primary_agent = await self.get_primary_agent_for_section(section_id)
        if not primary_agent:
            raise HTTPException(status_code=404, detail=f"No primary agent found for section {section_id}")

        # If not forcing new, try to get existing conversation
        if not force_new:
            latest_conversation_data = await self._get_latest_conversation_with_full_data(
                primary_agent.id, 
                section_id, 
                message_limit=message_limit
            )

            if latest_conversation_data:
                return {
                    "conversation_id": latest_conversation_data["conversation_id"],
                    "conversation": latest_conversation_data,
                    "is_new": False,
                }

        # Create a new conversation
        section_type = await self.get_section_type_from_section_id(section_id)
        
        # Get configured agent to get model_id
        try:
            agent, deps, summary_metadata = await self._get_configured_agent(
                section_type=section_type,
                section_id=section_id
            )
            model_id = deps.config.model_id
        except AgentConfigurationError as e:
            raise HTTPException(status_code=500, detail=f"Agent configuration error: {str(e)}")
        
        # Create new conversation with custom or default title
        conversation_title = title or f"{section_type.replace('_', ' ').title()} Development"
        conversation = Conversation(
            user_id=self.user_id,
            protocol_id=self.protocol_id,
            agent_id=primary_agent.id,
            title=conversation_title
        )
        
        self.db_session.add(conversation)
        await self.db_session.commit()

        # Initialize agent state
        await self._initialize_agent_state(conversation.id, section_id)

        # Send initial message from agent
        await self._send_initial_agent_message(conversation.id, section_type, model_id, section_id)

        # Get the full conversation data with the single optimized query
        conversation_history = await self._get_latest_conversation_with_full_data(
            primary_agent.id, 
            section_id, 
            message_limit=message_limit
        )
        return {
            "conversation_id": conversation.id,
            "conversation": conversation_history,
            "is_new": True,
        }

    async def get_conversation_history(self, conversation_id: int, limit: int = 50, before_timestamp: Optional[str] = None, include_metadata: bool = True) -> Dict[str, Any]:
        """Get conversation history with timestamp-based pagination - OPTIMIZED VERSION"""
        
        # Base columns that are always selected
        base_columns = [
            Conversation.id.label('conversation_id'),
            Conversation.agent_id,
            Conversation.status,
            Conversation.title,
            Conversation.message_count,
            SectionAgentRelation.section_id,
        ]

        # Add metadata columns conditionally
        if include_metadata:
            metadata_columns = [
                AgentState.gathered_information,
                AgentState.missing_elements,
                AgentState.completeness_score,
                AgentState.ready_for_finalization
            ]
            all_columns = base_columns + metadata_columns
        else:
            all_columns = base_columns

        conversation_stmt = select(*all_columns).select_from(
            Conversation
        ).join(
            SectionAgentRelation, Conversation.agent_id == SectionAgentRelation.id
        )
        
        if include_metadata:
            conversation_stmt = conversation_stmt.outerjoin(
                AgentState, Conversation.id == AgentState.conversation_id
            )
        
        conversation_stmt = conversation_stmt.where(Conversation.id == conversation_id)
        
        result = await self.db_session.execute(conversation_stmt)
        conv_row = result.fetchone()
        
        if not conv_row:
            raise HTTPException(status_code=404, detail="Conversation not found")
        
        # Parse before_timestamp if provided
        before_dt = None
        if before_timestamp:
            try:
                before_dt = datetime.fromisoformat(before_timestamp.replace('Z', '+00:00'))
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid timestamp format. Use ISO format.")
        
        # Get messages with timestamp-based pagination
        messages_data = await self._get_messages_paginated(conversation_id, limit, before_dt)
        
        return {
            "conversation_id": conversation_id,
            "agent_id": conv_row.agent_id,
            "section_id": conv_row.section_id,
            "status": conv_row.status.value,
            "title": conv_row.title,
            "messages": messages_data["messages"],
            "has_more_messages": messages_data["has_more_messages"],
            "total_message_count": conv_row.message_count,
            "oldest_timestamp": messages_data["oldest_timestamp"],
            "newest_timestamp": messages_data["newest_timestamp"],
            "gathered_information": conv_row.gathered_information if include_metadata else {},
            "missing_elements": conv_row.missing_elements if include_metadata else {},
            "completeness_score": conv_row.completeness_score if include_metadata else 0,
            "ready_for_finalization": conv_row.ready_for_finalization if include_metadata else False
        }

    async def load_more_messages(self, conversation_id: int, before_timestamp: str, limit: int = 50) -> Dict[str, Any]:
        """Load more messages for a conversation - timestamp-based pagination"""
        
        # Validate conversation exists and user has access
        conversation = await self._get_conversation(conversation_id)
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
        
        # Parse timestamp
        try:
            before_dt = datetime.fromisoformat(before_timestamp.replace('Z', '+00:00'))
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid timestamp format. Use ISO format.")
        
        # Get paginated messages
        messages_data = await self._get_messages_paginated(conversation_id, limit, before_dt)
        
        return {
            "conversation_id": conversation_id,
            "messages": messages_data["messages"],
            "has_more_messages": messages_data["has_more_messages"],
            "oldest_timestamp": messages_data["oldest_timestamp"],
            "newest_timestamp": messages_data["newest_timestamp"],
            "total_loaded": len(messages_data["messages"])
        }

    async def _get_messages_paginated(self, conversation_id: int, limit: int, before_timestamp: Optional[datetime] = None) -> Dict[str, Any]:
        """Get paginated messages using timestamp-based pagination"""
        
        # Build the messages query with pagination
        messages_stmt = select(
            ConversationMessage.id,
            ConversationMessage.role,
            ConversationMessage.content,
            ConversationMessage.created_at,
            ConversationMessage.additional_metadata
        ).where(
            ConversationMessage.conversation_id == conversation_id
        )
        
        # Add timestamp filter for pagination
        if before_timestamp:
            messages_stmt = messages_stmt.where(
                ConversationMessage.created_at < before_timestamp
            )
        
        # Order by timestamp (newest first), then by ID for consistency
        messages_stmt = messages_stmt.order_by(
            desc(ConversationMessage.created_at),
            desc(ConversationMessage.id)  # Secondary sort for tie-breaking
        ).limit(limit + 1)  # Get one extra to check if there are more
        
        result = await self.db_session.execute(messages_stmt)
        message_rows = result.fetchall()
        
        # Check if there are more messages
        has_more_messages = len(message_rows) > limit
        if has_more_messages:
            message_rows = message_rows[:-1]  # Remove the extra message
        
        # Reverse to get chronological order (oldest first)
        message_rows = list(reversed(message_rows))
        
        # Build response
        messages = [
            {
                "id": msg.id,
                "role": msg.role,
                "content": msg.content,
                "timestamp": msg.created_at.isoformat(),
                "metadata": msg.additional_metadata or {}
            }
            for msg in message_rows
        ]
        
        return {
            "messages": messages,
            "has_more_messages": has_more_messages,
            "oldest_timestamp": message_rows[0].created_at.isoformat() if message_rows else None,
            "newest_timestamp": message_rows[-1].created_at.isoformat() if message_rows else None,
        }

    async def _get_latest_conversation_with_full_data(self, agent_id: int, section_id: int, message_limit: int = 50) -> Optional[Dict[str, Any]]:
        """Get the most recent conversation with configurable message limit"""
        
        # Get conversation and agent state
        conversation_stmt = select(
            Conversation.id,
            Conversation.agent_id,
            Conversation.status,
            Conversation.title,
            Conversation.message_count,
            AgentState.gathered_information,
            AgentState.missing_elements,
            AgentState.completeness_score,
            AgentState.ready_for_finalization
        ).select_from(
            Conversation
        ).outerjoin(
            AgentState, Conversation.id == AgentState.conversation_id
        ).where(
            Conversation.protocol_id == self.protocol_id,
            Conversation.agent_id == agent_id,
            Conversation.user_id == self.user_id
        ).order_by(desc(Conversation.updated_at)).limit(1)
        
        result = await self.db_session.execute(conversation_stmt)
        conv = result.fetchone()
        
        if not conv:
            return None
        
        # Get recent messages with timestamp-based pagination
        messages_data = await self._get_messages_paginated(conv.id, message_limit)
        
        return {
            "conversation_id": conv.id,
            "agent_id": conv.agent_id,
            "section_id": section_id,
            "status": conv.status.value,
            "title": conv.title,
            "messages": messages_data["messages"],
            "has_more_messages": messages_data["has_more_messages"],
            "total_message_count": conv.message_count,
            "oldest_timestamp": messages_data["oldest_timestamp"],
            "newest_timestamp": messages_data["newest_timestamp"],
            "gathered_information": conv.gathered_information or {},
            "missing_elements": conv.missing_elements or {},
            "completeness_score": conv.completeness_score or 0,
            "ready_for_finalization": conv.ready_for_finalization or False
        }

    async def get_conversations_for_section(self, section_id: int) -> List[Dict[str, Any]]:
        """Get all conversations for a specific protocol section"""
        # Get all agents for this section
        agents_stmt = select(SectionAgentRelation).where(
            SectionAgentRelation.protocol_id == self.protocol_id,
            SectionAgentRelation.section_id == section_id
        )
        agents_result = await self.db_session.execute(agents_stmt)
        agents = agents_result.scalars().all()
        
        if not agents:
            return []
        
        # Get conversations for all agents of this section
        agent_ids = [agent.id for agent in agents]
        conversations = await self._get_all_conversations_for_agents(agent_ids)
        
        conversation_list = []
        for conv in conversations:
            conversation_list.append({
                "conversation_id": conv.id,
                "title": conv.title,
                "status": conv.status.value,
                "last_updated": conv.updated_at.isoformat(),
                "message_count": conv.message_count
            })
        
        return conversation_list

    async def _get_latest_conversation_for_agent(self, agent_id: int) -> Optional[Conversation]:
        """Get the most recent conversation for a specific agent"""
        stmt = select(Conversation).where(
            Conversation.protocol_id == self.protocol_id,
            Conversation.agent_id == agent_id,
            Conversation.user_id == self.user_id
        ).order_by(desc(Conversation.updated_at)).limit(1)
        
        result = await self.db_session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_conversations(self, request: GetConversationsForSectionForm) -> List[Dict[str, Any]]:
        """Get all conversations for a protocol_id and section_id"""
        # Validate protocol exists (using stored protocol_id)
        protocol = await self._get_protocol()
        if not protocol:
            raise HTTPException(status_code=404, detail=f"Protocol {self.protocol_id} not found")
        
        return await self.get_conversations_for_section(request.section_id)
    
    async def delete_conversation(self, conversation_id: int) -> bool:
        """Delete a conversation"""
        delete_stmt = delete(Conversation).where(Conversation.id == conversation_id)
        result = await self.db_session.execute(delete_stmt)
        await self.db_session.commit()
        return result.rowcount > 0
        
    async def get_conversation_summaries(self, conversation_id: int) -> List[Dict[str, Any]]:
        """Get all summaries for a conversation"""
        conversation = await self._get_conversation(conversation_id)
        if not conversation:
            raise HTTPException(status_code=404, detail=f"Conversation {conversation_id} not found")
        
        summaries_query = select(ConversationSummary).where(
            ConversationSummary.conversation_id == conversation_id
        ).order_by(desc(ConversationSummary.version))
        
        result = await self.db_session.execute(summaries_query)
        summaries = result.scalars().all()

        return [
            {
                "id": summary.id,
                "content": summary.content,
                "summary_type": summary.summary_type,
                "version": summary.version,
                "created_at": summary.created_at.isoformat()
            }
            for summary in summaries
        ]

    # Helper Methods
    async def _get_protocol(self) -> Optional[MyProtocol]:
        """Get protocol by stored protocol_id"""
        stmt = select(MyProtocol).where(MyProtocol.id == self.protocol_id)
        result = await self.db_session.execute(stmt)
        return result.scalar_one_or_none()
    
    async def _get_conversation(self, conversation_id: int) -> Optional[Conversation]:
        """Get conversation by ID"""
        stmt = select(Conversation).where(Conversation.id == conversation_id)
        result = await self.db_session.execute(stmt)
        return result.scalar_one_or_none()

    async def _get_all_conversations_for_agents(self, agent_ids: List[int]) -> List[Conversation]:
        """Get all conversations for multiple agents"""
        stmt = select(Conversation).where(
            Conversation.protocol_id == self.protocol_id,
            Conversation.user_id == self.user_id,
            Conversation.agent_id.in_(agent_ids)
        ).order_by(desc(Conversation.updated_at))
        
        result = await self.db_session.execute(stmt)
        return result.scalars().all()

    async def _save_message(self, conversation_id: int, role: str, content: str, model_id: int, additional_metadata: Dict[str, Any] = None):
        """Save a new message to the conversation"""
        estimated_tokens = estimate_appr_token_count(content)
        
        message = ConversationMessage(
            conversation_id=conversation_id,
            role=role,
            content=content,
            model_id=model_id,
            token_count=estimated_tokens,
            additional_metadata=additional_metadata or {}
        )
        
        self.db_session.add(message)
        
        # Update conversation message count and token count
        stmt = update(Conversation).where(
            Conversation.id == conversation_id
        ).values(
            message_count=Conversation.message_count + 1,
            total_tokens=Conversation.total_tokens + estimated_tokens,
            updated_at=func.now()
        )
        
        await self.db_session.execute(stmt)
        await self.db_session.commit()
        
        return message

    async def _initialize_agent_state(self, conversation_id: int, section_id: Optional[int]=None):
        """Initialize agent state for a new conversation"""
        state = AgentState(
            conversation_id=conversation_id,
            section_id=section_id,
            gathered_information={},
            completeness_score=0,
            missing_elements={},
            ready_for_finalization=False
        )

        self.db_session.add(state)
        await self.db_session.commit()

    async def _send_initial_agent_message(self, conversation_id: int, section_type: str, model_id: int, section_id: Optional[int]=None):
        """Send initial greeting message from agent"""
        initial_messages = {
            "objectives_endpoints": "Hello! I'm here to help you develop the study objectives and endpoints section. Let's start by discussing your primary study objective. What are you hoping to achieve with this clinical trial?",
            "study_design": "Hi! I'll help you design the study methodology. To get started, can you tell me about your study phase and what type of design you're considering?",
            "eligibility_criteria": "Hello! I'll assist you in developing eligibility criteria that ensure patient safety while enabling successful recruitment. Let's begin with your target patient population - who should be included in this study?",
            "study_intervention": "Hi there! I'm here to help you define your study intervention details. Let's start with the basics - what is the primary intervention or treatment you're testing?",
            "schedule_activities": "Hello! I'll help you create a comprehensive schedule of activities for your study. To begin, can you tell me about the overall duration of your study and the key timepoints you need to assess?",
            "statistical_considerations": "Hi! I'm here to assist with the statistical aspects of your protocol. Let's start by discussing your primary endpoint - what is the main outcome you're measuring?"
        }
        
        initial_message = initial_messages.get(section_type, "Hello! I'm here to help you develop this section of your protocol. How can I assist you today?")
        await self._save_message(conversation_id, "agent", initial_message, model_id)

    async def send_message(self, request: SendMessageForm) -> ConversationResponse:
        """
        Send a message and get agent response - UPDATED TO USE agent.run() with logging
        """
        # Get conversation context to derive section info
        conversation_context = await self._get_conversation_context(request.conversation_id)
        if not conversation_context:
            raise HTTPException(status_code=404, detail=f"Conversation {request.conversation_id} not found")
        
        # Validate user has access
        if conversation_context["user_id"] != request.user_id:
            raise HTTPException(status_code=403, detail="Access denied to this conversation")
        
        try:
            # Get configured agent using derived context
            agent, deps, summary_metadata = await self._get_configured_agent(
                section_type=conversation_context["section_type"],
                section_id=conversation_context["section_id"],
                conversation_id=request.conversation_id # Pass conversation_id for chat history context for agent.run()
            )

            # Log user message to agent logger
            agent_logger = get_agent_logger()
            agent_logger.log_agent_message(conversation_context["section_type"], request.message, is_user=True)
            
            # Save user message with model ID from config
            await self._save_message(
                conversation_id=request.conversation_id,
                role="user",
                content=request.message,
                model_id=deps.config.model_id,
                additional_metadata=request.additional_metadata
            )
            
            # Run agent with message using correct PydanticAI method
            result = await agent.run(request.message, deps=deps)

            # Parse agent response - serialize all fields
            response = self.parse_agent_response(result)
            # Log agent response
            agent_logger.log_agent_message(conversation_context["section_type"], response.get('message', 'No message'), is_user=False)

            # Save agent response
            await self._save_message(
                conversation_id=request.conversation_id,
                role="agent",
                content=response.get('message', 'No message'),
                model_id=deps.config.model_id,
                additional_metadata=response.get('section_data', {})
            )

            response["conversation_id"] = request.conversation_id

            # Create background task directly
            asyncio.create_task(
                self._background_check_and_create_summary(
                    conversation_id=request.conversation_id
                )
            )

            return response
            
        except AgentConfigurationError as e:
            logger.error(f"Agent configuration error: {e}")
            raise HTTPException(status_code=500, detail=f"Agent configuration error: {str(e)}")
        except Exception as e:
            logger.error(f"Error sending message: {e}")
            raise HTTPException(status_code=500, detail=f"Failed to send message: {str(e)}")

    async def send_message_streaming(self, request: SendMessageForm) -> AsyncGenerator[Dict[str, Any], None]:
        """
        Send a message and get streaming agent response - UPDATED TO USE agent.run()
        """
        # Get conversation context
        conversation_context = await self._get_conversation_context(request.conversation_id)
        if not conversation_context:
            yield {"type": "error", "error": f"Conversation {request.conversation_id} not found"}
            return
        
        # Validate user access
        if conversation_context["user_id"] != request.user_id:
            yield {"type": "error", "error": "Access denied to this conversation"}
            return
        
        try:
            # Get configured agent using derived context
            agent, deps, summary_metadata = await self._get_configured_agent(
                section_type=conversation_context["section_type"],
                section_id=conversation_context["section_id"],
            )
            
            # Save user message
            await self._save_message(
                conversation_id=request.conversation_id,
                role="user",
                content=request.message,
                model_id=deps.config.model_id,
                additional_metadata=request.additional_metadata
            )
            
            # Check if agent supports streaming
            full_response = ""
            if hasattr(agent, 'run_stream'):
                # Use streaming if available
                async for chunk in agent.run_stream(request.message, deps=deps):
                    chunk_content = chunk.data if hasattr(chunk, 'data') else str(chunk)
                    full_response += chunk_content
                    yield {
                        "type": "chunk",
                        "content": chunk_content,
                        "conversation_id": request.conversation_id
                    }
            else:
                # Fall back to regular run and yield all at once
                result = await agent.run(request.message, deps=deps)
                full_response = result.data if hasattr(result, 'data') else str(result)
                yield {
                    "type": "complete",
                    "content": full_response,
                    "conversation_id": request.conversation_id
                }
            
            # Save final agent response
            await self._save_message(
                conversation_id=request.conversation_id,
                role="agent",
                content=full_response,
                model_id=deps.config.model_id
            )
            
            yield {"type": "done", "conversation_id": request.conversation_id}
            
        except AgentConfigurationError as e:
            logger.error(f"Agent configuration error in streaming: {e}")
            yield {"type": "error", "error": f"Agent configuration error: {str(e)}"}
        except Exception as e:
            logger.error(f"Error in send_message_streaming: {e}")
            yield {"type": "error", "error": str(e)}

    async def _get_conversation_context(self, conversation_id: int) -> Optional[Dict[str, Any]]:
        """
        Get conversation context - SIMPLIFIED to just get section info
        """
        stmt = select(
            Conversation.id,
            Conversation.user_id,
            SectionAgentRelation.section_id,
            SectionList.section_type
        ).select_from(
            Conversation
        ).join(
            SectionAgentRelation, Conversation.agent_id == SectionAgentRelation.id
        ).join(
            SectionList, SectionAgentRelation.section_id == SectionList.id
        ).where(
            Conversation.id == conversation_id
        )
        
        result = await self.db_session.execute(stmt)
        row = result.fetchone()
        
        if not row:
            return None
        
        return {
            "conversation_id": row.id,
            "user_id": row.user_id,
            "section_id": row.section_id,
            "section_type": row.section_type.value
        }

    def parse_agent_response(self, result) -> Dict[str, Any]:
        """
        Parse agent response from PydanticAI result and extract all relevant data
        Args:
            result: PydanticAI result object
        Returns:
            Dict containing parsed response data with all fields
        """
        try:
            # Extract the ConversationResponse from result.output
            if hasattr(result, 'output') and isinstance(result.output, ConversationResponse):
                conversation_response = result.output
                
                # Extract all fields from ConversationResponse
                response_data = {
                    "message": conversation_response.message,
                    # "section_data": conversation_response.section_data.model_dump_json() if conversation_response.section_data else None,
                    "questions_for_user": conversation_response.questions_for_user,
                    "suggestions": conversation_response.suggestions,
                    "should_finalize": conversation_response.should_finalize,
                    "finalization_triggered": conversation_response.finalization_triggered,
                    "completeness_info": conversation_response.completeness_info,
                    "knowledge_items_referenced": conversation_response.knowledge_items_referenced
                }
                
            else:
                # Fallback for non-ConversationResponse results
                response_content = str(result.output) if hasattr(result, 'output') else str(result)

                response_data = {
                    "message": response_content,
                    # "section_data": None,
                    "questions_for_user": [],
                    "suggestions": [],
                    "should_finalize": False,
                    "finalization_triggered": False,
                    "completeness_info": {},
                    "knowledge_items_referenced": []
                }
                
            return response_data
                
        except Exception as e:
            logger.error(f"Error parsing agent response: {e}")
            error_response = {
                "message": f"Error processing agent response: {str(e)}"
            }
            
            return error_response
    
    # BACKGROUND TASK FUNCTIONS
    async def _background_check_and_create_summary(self, conversation_id: int):
        """
        Background task to check if summarization is needed and create summary if required
        """
        try:
            logger.info(f"Background task: Checking summarization need for conversation {conversation_id}")

            # Get conversation stats
            query = select(Conversation.message_count, Conversation.total_tokens, Conversation.max_context_length).where(
                Conversation.id == conversation_id
            )
            result = await self.db_session.execute(query)
            stats = result.first()
            
            if not stats:
                logger.warning(f"No conversation stats found for conversation {conversation_id}")
                return False
            
            # Check if summarization is needed
            should_summarize = (
                stats.total_tokens > stats.max_context_length * 0.8
            )
            
            if should_summarize:
                logger.info(f"Message token length exceeds context window. Creating summary for conversation {conversation_id}")
                await self._create_conversation_summary(conversation_id)
            else:
                logger.info(f"No summarization needed for conversation {conversation_id}")
                
        except Exception as e:
            # Log error but don't fail - this is a background task
            logger.error(f"Background summarization task failed for conversation {conversation_id}: {str(e)}")

    async def _create_conversation_summary(self, conversation_id: int) -> bool:
        """
        Create a summary for the conversation using a summarization agent
        """
        try:
            # Get conversation context
            conversation_context = await self._get_conversation_context(conversation_id)
            if not conversation_context:
                logger.warning(f"Conversation {conversation_id} not found for summarization")
                return False
            
            # Get configured summarization agent
            agent, deps, summary_metadata = await self._get_configured_agent(
                section_type="conversation_summary",
                section_id=conversation_context["section_id"],
                conversation_id=conversation_id
            )

            # Run agent with message using correct PydanticAI method
            result = await agent.run("summarize the conversations", deps=deps)
            logger.info(f"Summarization agent run completed for conversation {conversation_id}")
            
            # Parse summary response
            if hasattr(result, 'output') and isinstance(result.output, ConversationSummaryResponse):
                summary_response = result.output

                summary_content_token_count = estimate_appr_token_count(summary_response.content)

                # Save summary to database
                summary = ConversationSummary(
                    conversation_id=conversation_id,
                    content=summary_response.content,
                    summary_type=summary_response.summary_type,
                    key_topics=summary_response.key_topics,
                    important_facts=summary_response.important_facts,
                    user_preferences=summary_response.user_preferences,
                    start_message_id=summary_metadata["start_message_index"],
                    end_message_id=summary_metadata["last_message_index"],
                    message_count=summary_metadata["message_count"],
                    token_count=summary_content_token_count,
                    version=summary_metadata["summary_version"] + 1
                )

                
                self.db_session.add(summary)
                await self.db_session.commit()

                # refresh the db to get the summary id
                await self.db_session.refresh(summary)

                # Update conversation with summary token length
                update_query = update(Conversation).where(
                    Conversation.id == conversation_id
                ).values(
                    total_tokens=summary.token_count,
                    last_summary_message_id=summary.id,
                )
                
                await self.db_session.execute(update_query)
                await self.db_session.commit()
                
                logger.info(f"Summary created for conversation {conversation_id}")
                return True
            else:
                logger.warning(f"Summarization agent did not return a valid ConversationSummaryResponse for conversation {conversation_id}")
                return False
            
        except Exception as e:
            logger.error(f"Error creating summary for conversation {conversation_id}: {str(e)}")
            return False
        
    # functions for knowledge base agent chat operations
    async def _get_latest_conversation_for_research_agent(self) -> Optional[Conversation]:
        """Get the most recent conversation for a research agent"""
        stmt = select(Conversation).where(
            Conversation.protocol_id == self.protocol_id,
            Conversation.user_id == self.user_id
        ).order_by(desc(Conversation.updated_at)).limit(1)
        
        result = await self.db_session.execute(stmt)
        return result.scalar_one_or_none()

    async def _get_research_conversation_context(self, conversation_id: int) -> Optional[Dict[str, Any]]:
        """
        Get conversation context - SIMPLIFIED to just get section info
        """
        stmt = select(
            Conversation.id,
            Conversation.user_id
        ).select_from(
            Conversation
        ).where(
            Conversation.id == conversation_id
        )
        
        result = await self.db_session.execute(stmt)
        row = result.fetchone()
        
        if not row:
            return None
        
        return {
            "conversation_id": row.id,
            "user_id": row.user_id
        }
    

    async def get_research_agent_conversations_for_protocol(self) -> List[Dict[str, Any]]:
        """Get all conversations for a specific protocol - research agent"""

        conversations_stmt = select(Conversation).where(
            Conversation.protocol_id == self.protocol_id,
            Conversation.user_id == self.user_id,
            Conversation.agent_id == None  # Assuming research agent has no specific section agent_id
        ).order_by(desc(Conversation.updated_at))

        results = await self.db_session.execute(conversations_stmt)
        conversations = results.scalars().all()

        conversation_list = []
        for conv in conversations:
            conversation_list.append({
                "conversation_id": conv.id,
                "title": conv.title,
                "status": conv.status.value,
                "last_updated": conv.updated_at.isoformat(),
                "message_count": conv.message_count
            })
        
        return conversation_list
    
    async def get_research_agent_conversation_history(self, conversation_id: int, limit: int = 50, before_timestamp: Optional[str] = None, include_metadata: bool = True) -> Dict[str, Any]:
        """Get conversation history with timestamp-based pagination - OPTIMIZED VERSION"""
        
        # Base columns that are always selected
        base_columns = [
            Conversation.id.label('conversation_id'),
            Conversation.agent_id,
            Conversation.status,
            Conversation.title,
            Conversation.message_count
        ]

        # Add metadata columns conditionally
        if include_metadata:
            metadata_columns = [
                AgentState.gathered_information,
                AgentState.missing_elements,
                AgentState.completeness_score,
                AgentState.ready_for_finalization
            ]
            all_columns = base_columns + metadata_columns
        else:
            all_columns = base_columns

        conversation_stmt = select(*all_columns).select_from(
            Conversation
        )
        
        if include_metadata:
            conversation_stmt = conversation_stmt.outerjoin(
                AgentState, Conversation.id == AgentState.conversation_id
            )
        
        conversation_stmt = conversation_stmt.where(Conversation.id == conversation_id)
        
        result = await self.db_session.execute(conversation_stmt)
        conv_row = result.fetchone()
        
        if not conv_row:
            raise HTTPException(status_code=404, detail="Conversation not found")
        
        # Parse before_timestamp if provided
        before_dt = None
        if before_timestamp:
            try:
                before_dt = datetime.fromisoformat(before_timestamp.replace('Z', '+00:00'))
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid timestamp format. Use ISO format.")
        
        # Get messages with timestamp-based pagination
        messages_data = await self._get_messages_paginated(conversation_id, limit, before_dt)
        
        return {
            "conversation_id": conversation_id,
            "agent_id": conv_row.agent_id,
            "status": conv_row.status.value,
            "title": conv_row.title,
            "messages": messages_data["messages"],
            "has_more_messages": messages_data["has_more_messages"],
            "total_message_count": conv_row.message_count,
            "oldest_timestamp": messages_data["oldest_timestamp"],
            "newest_timestamp": messages_data["newest_timestamp"],
            "gathered_information": conv_row.gathered_information if include_metadata else {},
            "missing_elements": conv_row.missing_elements if include_metadata else {},
            "completeness_score": conv_row.completeness_score if include_metadata else 0,
            "ready_for_finalization": conv_row.ready_for_finalization if include_metadata else False
        }
    
    async def _get_latest_research_agent_conversation_with_full_data(self, message_limit: int = 50) -> Optional[Dict[str, Any]]:
        """Get the most recent conversation with configurable message limit"""
        
        # Get conversation and agent state
        conversation_stmt = select(
            Conversation.id,
            Conversation.agent_id,
            Conversation.status,
            Conversation.title,
            Conversation.message_count,
            AgentState.gathered_information,
            AgentState.missing_elements,
            AgentState.completeness_score,
            AgentState.ready_for_finalization
        ).select_from(
            Conversation
        ).outerjoin(
            AgentState, Conversation.id == AgentState.conversation_id
        ).where(
            Conversation.protocol_id == self.protocol_id,
            Conversation.user_id == self.user_id,
            Conversation.agent_id == None,  # Assuming research agent has no specific section agent_id
        ).order_by(desc(Conversation.updated_at)).limit(1)
        
        result = await self.db_session.execute(conversation_stmt)
        conv = result.fetchone()
        
        if not conv:
            return None
        
        # Get recent messages with timestamp-based pagination
        messages_data = await self._get_messages_paginated(conv.id, message_limit)
        
        return {
            "conversation_id": conv.id,
            "agent_id": conv.agent_id,
            "status": conv.status.value,
            "title": conv.title,
            "messages": messages_data["messages"],
            "has_more_messages": messages_data["has_more_messages"],
            "total_message_count": conv.message_count,
            "oldest_timestamp": messages_data["oldest_timestamp"],
            "newest_timestamp": messages_data["newest_timestamp"],
            "gathered_information": conv.gathered_information or {},
            "missing_elements": conv.missing_elements or {},
            "completeness_score": conv.completeness_score or 0,
            "ready_for_finalization": conv.ready_for_finalization or False
        }
    
    async def get_or_create_knowledge_base_latest_conversation(self, message_limit: int = 50, force_new: bool = False, title: Optional[str] = None) -> Dict[str, Any]:
        """
        Get or create the latest conversation for a knowledge base agent in a protocol
        """
        # Validate protocol exists (using stored protocol_id)
        protocol = await self._get_protocol()
        if not protocol:
            raise HTTPException(status_code=404, detail=f"Protocol {self.protocol_id} not found")
        
        # Get the master agent details for the knowledge base
        master_agent_stmt = select(AgentMaster).where(
            AgentMaster.agent_type == AgentType.KNOWLEDGE_BASE
        )

        result = await self.db_session.execute(master_agent_stmt)
        master_agent = result.scalar_one_or_none()

        if not master_agent:
            raise HTTPException(status_code=404, detail=f"No knowledge base master agent configured for protocol {self.protocol_id}")
        

        # If not forcing new, try to get existing conversation
        if not force_new:
            latest_conversation_data = await self._get_latest_research_agent_conversation_with_full_data(
                message_limit=message_limit
            )

            if latest_conversation_data:
                return {
                    "conversation_id": latest_conversation_data["conversation_id"],
                    "conversation": latest_conversation_data,
                    "is_new": False,
                }

        # Create a new conversation
        section_type = "knowledge_base"
        
        # Get configured agent to get model_id
        # try:
        #     agent, deps, summary_metadata = await self._get_configured_agent(
        #         section_type=section_type
        #     )
        #     model_id = deps.config.model_id
        # except AgentConfigurationError as e:
        #     raise HTTPException(status_code=500, detail=f"Agent configuration error: {str(e)}")
        
        # Create new conversation with custom or default title
        conversation_title = title or "Knowledge Base Research"
        conversation = Conversation(
            user_id=self.user_id,
            protocol_id=self.protocol_id,
            title=conversation_title
        )
        
        self.db_session.add(conversation)
        await self.db_session.commit()

        # Initialize agent state
        await self._initialize_agent_state(conversation.id, section_id=None)

        # Send initial message from agent
        await self._send_initial_agent_message(conversation.id, section_type=section_type, model_id=master_agent.default_model_id, section_id=None)

        # Get the full conversation data with the single optimized query
        conversation_history = await self._get_latest_research_agent_conversation_with_full_data(
            message_limit=message_limit
        )
        return {
            "conversation_id": conversation.id,
            "conversation": conversation_history,
            "is_new": True
        }

    def parse_research_agent_response(self, result) -> Dict[str, Any]:
        """
        Parse agent response from PydanticAI result and extract all relevant data
        Args:
            result: PydanticAI result object
        Returns:
            Dict containing parsed response data with all fields
        """
        try:
            # Extract the ConversationResponse from result.output
            if hasattr(result, 'output') and isinstance(result.output, KnowledgeSearchResult):
                conversation_response = result.output

                # Extract all fields from ConversationResponse
                response_data = {
                    "message": conversation_response.message,
                    "source_type": conversation_response.source_type,
                    "perplexity_results": [res.model_dump() for res in conversation_response.perplexity_results] if conversation_response.perplexity_results else [],
                }
                
            else:
                # Fallback for non-ConversationResponse results
                response_content = str(result.output) if hasattr(result, 'output') else str(result)

                response_data = {
                    "message": response_content,
                    "source_type": "unknown",
                    "perplexity_results": []
                }
                
            return response_data
                
        except Exception as e:
            logger.error(f"Error parsing agent response: {e}")
            error_response = {
                "message": f"Error processing agent response: {str(e)}"
            }
            
            return error_response
            
              
    async def send_research_agent_message(self, request: SendMessageForm) -> KnowledgeSearchResult:
        """
        Send a message and get agent response - UPDATED TO USE agent.run() with logging
        """
        # Get conversation context to derive section info
        conversation_context = await self._get_research_conversation_context(request.conversation_id)
        if not conversation_context:
            raise HTTPException(status_code=404, detail=f"Conversation {request.conversation_id} not found")
        
        print("Conversation context:", conversation_context)
        # Validate user has access
        if conversation_context["user_id"] != request.user_id:
            raise HTTPException(status_code=403, detail="Access denied to this conversation")
        
        try:
            # Get configured agent using derived context
            agent, deps, summary_metadata = await self._get_configured_agent(
                section_type="knowledge_base",
                section_id=None,
                conversation_id=request.conversation_id # Pass conversation_id for chat history context for agent.run()
            )

            # Log user message to agent logger
            agent_logger = get_agent_logger()
            agent_logger.log_agent_message("knowledge_base", request.message, is_user=True)

            # Save user message with model ID from config
            await self._save_message(
                conversation_id=request.conversation_id,
                role="user",
                content=request.message,
                model_id=deps.config.model_id,
                additional_metadata=request.additional_metadata
            )
            
            # Run agent with message using correct PydanticAI method
            response = await agent.run(request.message, deps=deps)

            # Parse agent response
            parsed_response = self.parse_research_agent_response(response)

            # Log agent response
            agent_logger.log_agent_message("knowledge_base", parsed_response.get('message', 'No message'), is_user=False)

            # Save agent response
            await self._save_message(
                conversation_id=request.conversation_id,
                role="agent",
                content=parsed_response.get('message', 'No message'),
                model_id=deps.config.model_id
            )

            # Save search results to database if we have a valid KnowledgeSearchResult
            if parsed_response.get('perplexity_results'):
                try:

                    knowledge_base_service = KnowledgeBaseHelper(
                        self.db_session, KnowledgeBaseDeps(user_id=self.user_id, protocol_id=self.protocol_id)
                    )
                    
                    # Save the search results to database
                    await knowledge_base_service._save_research_results(request.message, parsed_response, request.conversation_id)

                except Exception as save_error:
                    logger.error(f"Error saving search results for conversation {request.conversation_id}: {save_error}")
                    # Don't fail the whole request if saving results fails
                    pass

            parsed_response["conversation_id"] = request.conversation_id

            # Create background task directly
            asyncio.create_task(
                self._background_check_and_create_summary(
                    conversation_id=request.conversation_id
                )
            )

            return parsed_response
            
        except AgentConfigurationError as e:
            logger.error(f"Agent configuration error: {e}")
            raise HTTPException(status_code=500, detail=f"Agent configuration error: {str(e)}")
        except Exception as e:
            logger.error(f"Error sending message: {e}")
            raise HTTPException(status_code=500, detail=f"Failed to send message: {str(e)}")

