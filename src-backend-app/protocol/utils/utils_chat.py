"""
Conversation Manager and API Layer for Protocol Development System
"""
from typing import Dict, List, Any, Optional, Union, AsyncGenerator
from uuid import UUID, uuid4
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update, delete, desc, asc, func
from sqlalchemy.orm import selectinload
from fastapi import FastAPI, Depends, HTTPException, BackgroundTasks
from fastapi.responses import FileResponse
from pydantic import BaseModel
import time
import asyncio
import logging
import json
from enum import Enum


from common.db.dependencies                         import DBSession
from common.models.protocol.chat_models             import SendMessageForm, ConversationResponse, GetConversationsForSectionForm, StartConversationForm
from common.sqlalchemy_models.protocol.chat         import Conversation, ConversationMessage, ConversationSummary
from common.sqlalchemy_models.protocol.sections     import ProtocolSections
from common.sqlalchemy_models.protocol.agent        import AgentRun, AgentState
from common.sqlalchemy_models.protocol.my_protocol  import MyProtocol

from protocol._agents._main                         import SectionAgentFactory
from protocol._agents._base                         import SectionAgentDeps
from protocol.utils.utils_knowledge_base            import KnowledgeBaseService
from protocol.utils.utils_protocol                  import estimate_appr_token_count


logger = logging.getLogger(__name__)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

class UpdateConversationRequest(BaseModel):
    model_config = {"arbitrary_types_allowed": True}

    title               : Optional[str]     = None
    status              : Optional[str]     = None
    max_context_length  : Optional[int]     = None
    temperature         : Optional[float]   = None


# -------------------------------
# Main Conversation Manager 
# -------------------------------

class ConversationManager:
    def __init__(self, db_session: AsyncSession, user_id: int, protocol_id: Optional[int]):

        self.db_session         = db_session
        self.knowledge_service  = KnowledgeBaseService(db_session, user_id=user_id, protocol_id=protocol_id)
        self.agent_factory      = SectionAgentFactory()

    async def get_section_type_from_section_id(self, section_id: int) -> str:
        """Get section_type from section_id by querying the protocol_sections table"""
        stmt = select(ProtocolSections.section_type).where(ProtocolSections.id == section_id)
        result = await self.db_session.execute(stmt)
        section = result.scalar_one_or_none()
        
        if not section:
            raise HTTPException(status_code=404, detail=f"Section with ID {section_id} not found")
        
        return section

    async def get_or_create_latest_conversation(self, protocol_id: int, section_id: int, user_id: int) -> Dict[str, Any]:
        """
        This is the main entry point when a user opens a section.
        """

        latest_conversation = await self._get_latest_conversation_for_section(
            protocol_id, section_id, user_id
        )

        if latest_conversation:
            # Return the existing conversation with its history
            conversation_history = await self.get_conversation_history(latest_conversation.id)
            return {
                "conversation_id"   : latest_conversation.id,
                "conversation"      : conversation_history,
                "is_new"            : False
            }
        else:
            # Get section_type from section_id
            section_type = await self.get_section_type_from_section_id(section_id)

            request = StartConversationForm(
                user_id       = user_id,
                protocol_id   = protocol_id,
                section_id    = section_id,
                section_type  = section_type,
                model_id      = 1,
                title         = f"{section_type.value.replace('_', ' ').title()} Development"
            )
            
            conversation_id         = await self.start_conversation(request)
            conversation_history    = await self.get_conversation_history(conversation_id)
            return {
                "conversation_id"   : conversation_id,
                "conversation"      : conversation_history,
                "is_new"            : True,
            }

    async def get_conversations_for_section(self, protocol_id: int, section_id: int, user_id: int) -> List[Dict[str, Any]]:
        """Get all conversations for a specific protocol section"""
        
        conversations = await self._get_all_conversations(protocol_id, user_id, section_id)
        
        conversation_list = []
        for conv in conversations:
            conversation_list.append({
                "id"            : conv.id,
                "protocol_id"   : conv.protocol_id,
                "section_id"    : conv.section_id,
                "title"         : conv.title,
                "status"        : conv.status.value,
                "created_at"    : conv.created_at,
                "updated_at"    : conv.updated_at,
                "message_count" : conv.message_count,
                "total_tokens"  : conv.total_tokens
            })
        
        return conversation_list

    async def _get_latest_conversation_for_section(
        self,
        protocol_id: int,
        section_id: int,
        user_id: int
    ) -> Optional[Conversation]:
        """Get the most recent conversation for a protocol section"""
        stmt = select(Conversation).where(
            Conversation.protocol_id == protocol_id,
            Conversation.section_id == section_id,
            Conversation.user_id == user_id
        ).order_by(desc(Conversation.updated_at)).limit(1)
        
        result = await self.db_session.execute(stmt)
        return result.scalar_one_or_none()

    async def start_conversation(
        self,
        request: StartConversationForm
    ) -> str:
        """Start a new conversation for a protocol section"""

        # Validate protocol exists
        protocol = await self._get_protocol(request.protocol_id)
        if not protocol:
            raise HTTPException(status_code=404, detail="Protocol not found")
       
        # Create new conversation
        conversation = Conversation(
            user_id       = request.user_id,
            protocol_id   = request.protocol_id,
            section_id    = request.section_id,
            title         = f"{request.section_type.replace('_', ' ').title()} Development"
        )
        
        self.db_session.add(conversation)
        await self.db_session.commit()

        # Initialize agent state
        await self._initialize_agent_state(conversation.id, 
                                           conversation.section_id)

        # Send initial message from agent
        await self._send_initial_agent_message(conversation.id, 
                                               conversation.section_id,
                                               request.section_type,
                                               request.model_id)

        conversation_history    = await self.get_conversation_history(conversation.id)
        return {
            "conversation_id"   : conversation.id,
            "conversation"      : conversation_history,
            "is_new"            : True,
        }


    async def get_conversations(
        self,
        request: GetConversationsForSectionForm) -> List[Dict[str, Any]]:
        """Get all conversations for a protocol_id and section_type"""

        # Validate protocol exists
        protocol = await self._get_protocol(request.protocol_id)
        if not protocol:
            raise HTTPException(status_code=404, detail="Protocol not found")
        
        conversations = await self._get_all_conversations(request.protocol_id, request.user_id, request.section_id)
        
        conversation_list = []
        for conv in conversations:
            conversation_list.append({
                "id": conv.id,
                "protocol_id": conv.protocol_id,
                "section_id": conv.section_id,
                "title": conv.title,
                "status": conv.status.value,
                "created_at": conv.created_at.isoformat(),
                "updated_at": conv.updated_at.isoformat(),
                "message_count": conv.message_count,
                "total_tokens": conv.total_tokens
            })
        
        return conversation_list
    
    async def get_conversation_history(
        self,
        conversation_id: int
    ) -> Dict[str, Any]:
        """Get conversation history with messages and context"""
        conversation = await self._get_conversation_with_messages(conversation_id)

        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
        
        # Get agent state
        agent_state = await self._get_agent_state(conversation_id)
        
        return {
            "conversation_id"   : conversation_id,
            "section_id"        : conversation.section_id,
            "status"            : conversation.status,
            "title"             : conversation.title,
            "messages"          : [
                {
                    "id"        : msg.id,
                    "role"      : msg.role,
                    "content"   : msg.content,
                    "timestamp" : msg.created_at.isoformat()
                }
                for msg in conversation.messages
            ],
            "gathered_information"      : agent_state.gathered_information      if agent_state else {},
            "missing_elements"          : agent_state.missing_elements          if agent_state else {},
            "completeness_score"        : agent_state.completeness_score        if agent_state else 0,
            "ready_for_finalization"    : agent_state.ready_for_finalization    if agent_state else False
        }
    
    async def delete_conversation(self, conversation_id: int) -> bool:
        delete_stmt = delete(Conversation).where(Conversation.id == conversation_id)
        result = await self.db_session.execute(delete_stmt)

        # Commit the transaction
        await self.db_session.commit()
        
        return result.rowcount > 0
        
    
    async def get_conversation_summaries(self, conversation_id: int) -> List[Dict[str, Any]]:
        """Get all summaries for a conversation"""
        conversation = await self._get_conversation(conversation_id)
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
        
        summaries_query = select(ConversationSummary).where(
            ConversationSummary.conversation_id == conversation_id
        ).order_by(desc(ConversationSummary.version))
        
        result = await self.db_session.execute(summaries_query)
        summaries = result.scalars().all()

        return summaries

    
    # -------------------------------
    # Helper Methods
    # -------------------------------

    async def _get_protocol(self, protocol_id: int) -> Optional[MyProtocol]:
        stmt = select(MyProtocol).where(MyProtocol.id == protocol_id)
        result = await self.db_session.execute(stmt)
        return result.scalar_one_or_none()

    async def _get_protocol_with_sections(self, protocol_id: int) -> Optional[MyProtocol]:
        stmt = select(MyProtocol).where(MyProtocol.id == protocol_id)
        # Only add relationships if they exist in the model
        try:
            stmt = stmt.options(
                selectinload(MyProtocol.sections),
                selectinload(MyProtocol.knowledge_base)
            )
        except:
            # If relationships don't exist, just get the basic protocol
            pass
        
        result = await self.db_session.execute(stmt)
        return result.scalar_one_or_none()
    
    async def _get_conversation(self, conversation_id: int) -> Optional[Conversation]:
        stmt = select(Conversation).where(Conversation.id == conversation_id)
        result = await self.db_session.execute(stmt)
        return result.scalar_one_or_none()

    async def _get_all_conversations(self, protocol_id: int, user_id: int, section_id: int) -> List[Conversation]:
        stmt = select(Conversation).where(
            Conversation.protocol_id == protocol_id,
            Conversation.user_id == user_id,
            Conversation.section_id == section_id
        ).order_by(desc(Conversation.updated_at))
        
        result = await self.db_session.execute(stmt)
        return result.scalars().all()


    async def _get_conversation_with_messages(self, conversation_id: int) -> Optional[Conversation]:
        # fetch the conversation
        conversation_stmt = select(Conversation).where(Conversation.id == conversation_id)
        conversation_result = await self.db_session.execute(conversation_stmt)
        conversation = conversation_result.scalar_one_or_none()
        
        if conversation is None:
            return None
        
        # fetch all messages in the conversation
        messages_stmt = select(ConversationMessage).where(
            ConversationMessage.conversation_id == conversation_id
        ).order_by(ConversationMessage.created_at)
        
        messages_result = await self.db_session.execute(messages_stmt)
        messages = messages_result.scalars().all()
        conversation.messages = messages
        
        return conversation
    
    async def _update_last_accessed(self, conversation_id: int):
        """Update last accessed timestamp"""
        update_query = update(Conversation).where(
            Conversation.id == conversation_id
        ).values(updated_at=datetime.now(timezone.utc))
        
        await self.db_session.execute(update_query)
        await self.db_session.commit()
    

    
    async def _save_message(self, conversation_id: int, role: str, content: str, model_id: int, additional_metadata: Dict[str, Any] = None):

        message_token_count = estimate_appr_token_count(content)

        # Add message entry
        message = ConversationMessage(
            conversation_id     = conversation_id,
            role                = role,
            content             = content,
            model_id            = model_id,
            token_count         = message_token_count,
            additional_metadata = additional_metadata or {}
        )
        self.db_session.add(message)

        # Update conversation stats
        update_query = update(Conversation).where(
            Conversation.id == conversation_id
        ).values(
            total_tokens=Conversation.total_tokens + message_token_count,
            message_count=Conversation.message_count + 1
        )
        await self.db_session.execute(update_query)
        await self.db_session.commit()
    
    def _serialize_agent_response(self, response: Any) -> Dict[str, Any]:
        """Serialize agent response for database storage"""
        def json_serializer(obj):
            """Custom JSON serializer for non-serializable objects"""
            if isinstance(obj, Enum):
                return obj.value
            elif hasattr(obj, 'model_dump'):
                return obj.model_dump(mode='json')
            elif hasattr(obj, '__dict__'):
                return obj.__dict__
            else:
                return str(obj)
        
        try:
            if hasattr(response, 'model_dump'):
                # For direct Pydantic models
                return json.loads(json.dumps(response.model_dump(), default=json_serializer))
            elif hasattr(response, 'output'):
                # Handle AgentRunResult
                output = response.output
                if hasattr(output, 'model_dump'):
                    serialized_output = json.loads(json.dumps(output.model_dump(), default=json_serializer))
                    return {
                        'output': serialized_output,
                        'type': type(output).__name__
                    }
                else:
                    return {
                        'output': str(output),
                        'type': type(output).__name__
                    }
            else:
                return {'content': str(response)}
        except Exception as e:
            logger.warning(f"Failed to serialize response, using string: {e}")
            return {'content': str(response)}

    async def _save_agent_run(
        self,
        conversation_id: int,
        agent_type: str,
        user_input: str,
        agent_response: Any,
        execution_time: int
    ):
        try:
            serialized_response = self._serialize_agent_response(agent_response)
            
            agent_run = AgentRun(
                conversation_id=conversation_id,
                agent_type=agent_type,
                user_input=user_input,
                agent_response=serialized_response,
                execution_time_ms=execution_time,
                knowledge_items_used=getattr(agent_response, 'knowledge_items_referenced', [])
            )
            self.db_session.add(agent_run)
            await self.db_session.commit()
        
        except Exception as e:
            logger.error(f"Failed to save agent run: {str(e)}")
            # Rollback the session if there was an error
            await self.db_session.rollback()

    async def _initialize_agent_state(self, conversation_id: int, section_id: int):

        state = AgentState(
            conversation_id         = conversation_id,
            section_id              = section_id,
            gathered_information    = {},
            completeness_score      = 0,
            missing_elements        = {},
            ready_for_finalization  = False
        )

        self.db_session.add(state)
        await self.db_session.commit()
    
    async def _get_agent_state(self, conversation_id: int) -> Optional[AgentState]:

        stmt = select(AgentState).where(AgentState.conversation_id == conversation_id)
        result = await self.db_session.execute(stmt)
        return result.scalar_one_or_none()
    
    async def _update_agent_state(
        self,
        conversation_id: int,
        response: ConversationResponse
    ):
        """Update agent state based on conversation response"""
        stmt = select(AgentState).where(AgentState.conversation_id == conversation_id)
        result = await self.db_session.execute(stmt)
        state = result.scalar_one_or_none()
        
        if state:
            # Update state based on response data
            if hasattr(response, 'completeness_info'):
                state.gathered_information = response.completeness_info.get('gathered_information', {})
                state.completeness_score = response.completeness_info.get('completeness_score', 0)
                state.ready_for_finalization = response.should_finalize
            await self.db_session.commit()

    async def _check_and_create_summary(self, conversation_id: int, model_id: int):
        """Check if summarization is needed and create summary if so"""
        # Get conversation stats
        query = select(Conversation.message_count, Conversation.total_tokens, Conversation.max_context_length).where(
            Conversation.id == conversation_id
        )
        result = await self.db_session.execute(query)
        stats = result.first()
        
        if not stats:
            return
        
        # Check if summarization is needed
        should_summarize = (
            stats.total_tokens > stats.max_context_length * 0.8
        )
        
        if should_summarize:
            await self._create_summary(conversation_id, model_id)

        print("summary part done")

    async def _create_summary(self, conversation_id: int, model_id: int):
        """Create summary of older messages"""
        # Get latest summary to determine version and last summarized message
        latest_summary = await self._get_latest_summary(conversation_id)
        
        if latest_summary:
            # Get messages after the last summary
            messages_query = select(ConversationMessage).where(
                ConversationMessage.conversation_id == conversation_id,
                ConversationMessage.id > latest_summary.last_message_id
            ).order_by(asc(ConversationMessage.created_at))
            
            version = latest_summary.version + 1
        else:
            # Get all messages for first summary
            messages_query = select(ConversationMessage).where(
                ConversationMessage.conversation_id == conversation_id
            ).order_by(asc(ConversationMessage.created_at))
            
            version = 1
        
        messages_result = await self.db_session.execute(messages_query)
        messages = messages_result.scalars().all()
        
        # Take messages except the last 4 for summarization
        messages_to_summarize = messages[:-4]
        
        # Format messages for the agent
        formatted_messages = [
            {
                "role": msg.role,
                "content": msg.content
            }
            for msg in messages_to_summarize
        ]

        try:
            # Get conversation to determine section type
            conversation = await self._get_conversation(conversation_id)
            section_type = conversation.section_type.value
            
            # Create summarization agent
            summary_agent = SectionAgentFactory.create_summary_agent()
            
            # Prepare dependencies
            deps = SectionAgentDeps(
                db_session=self.db_session,
                knowledge_service=self.knowledge_service,
                conversation_id=conversation_id,
                protocol_id=conversation.protocol_id
            )
            
            # Generate summary
            summary_response = await summary_agent.run(
                f"Please summarize this conversation about {section_type}: {formatted_messages}",
                deps=deps
            )
            
            # Save summary
            summary = ConversationSummary(
                conversation_id=conversation_id,
                summary_type="automatic",
                content=summary_response.data.content,
                key_topics=summary_response.data.get('key_topics', []),
                important_facts=summary_response.data.get('important_facts', []),
                message_count=len(messages_to_summarize),
                token_count=sum(msg.token_count for msg in messages_to_summarize),
                version=version,
                last_message_id=messages_to_summarize[-1].id if messages_to_summarize else None
            )
            
            self.db_session.add(summary)
            await self.db_session.commit()
            
        except Exception as e:
            print(f"Failed to create summary: {e}")

    async def _get_latest_summary(self, conversation_id: int) -> Optional[ConversationSummary]:
        """Get the latest summary for a conversation"""
        query = select(ConversationSummary).where(
            ConversationSummary.conversation_id == conversation_id
        ).order_by(desc(ConversationSummary.version)).limit(1)
        
        result = await self.db_session.execute(query)
        return result.scalar_one_or_none()

    async def _build_conversation_context_with_summary(self, conversation_id: int) -> Dict[str, Any]:
        """Build comprehensive context for agent with summary support"""
        
        # Get conversation with messages
        conversation = await self._get_conversation_with_messages(conversation_id)
        
        # Get agent state
        agent_state = await self._get_agent_state(conversation_id)
        
        # Get knowledge base context
        # knowledge_context = await self.knowledge_service.get_relevant_knowledge(
        #     conversation.protocol_id,
        #     conversation.section_type.value
        # )
        
        # Get latest summary if available
        latest_summary = await self._get_latest_summary(conversation_id)
        
        context = {
            "conversation": conversation,
            "agent_state": agent_state,
            # "knowledge_context": knowledge_context,
            "latest_summary": latest_summary
        }
        
        return context

    async def _send_initial_agent_message(self, 
                                          conversation_id: int, 
                                          section_id: int,
                                          section_type: str, 
                                          model_id: int):
        
        # TODO: Implement a more sophisticated initial message based on section type based on background knowledge

        """Send initial greeting message from agent"""
        
        initial_messages = {
            "objectives_endpoints"          : "Hello! I'm here to help you develop the study objectives and endpoints section. Let's start by discussing your primary study objective. What are you hoping to achieve with this clinical trial?",
            "study_design"                  : "Hi! I'll help you design the study methodology. To get started, can you tell me about your study phase and what type of design you're considering?",
            "eligibility_criteria"          : "Hello! I'll assist you in developing eligibility criteria that ensure patient safety while enabling successful recruitment. Let's begin with your target patient population - who should be included in this study?",
            "study_intervention"            : "Hi! I'm here to help define your study intervention details. Let's start with your investigational product - can you tell me about the molecule you're studying?",
            "schedule_activities"           : "Hello! I'll help you create a comprehensive schedule of study activities. To begin, what's the overall duration of your study and what are the main study periods?",
            "statistical_considerations"    : "Hi! I'll assist with the statistical aspects of your protocol. Let's start with your primary endpoint - how do you plan to analyze it?"
        }

        message = initial_messages.get(section_type, "Hello! I'm here to help you develop this protocol section. How can we get started?")

        await self._save_message(conversation_id, "agent", message, model_id)
    
    async def send_message(
        self,
        request: SendMessageForm
    ) -> ConversationResponse:
        """Send a message and get agent response"""

        try:
            # Get the appropriate agent
            agent_wrapper = self.agent_factory.get_agent_class(request.section_type)

            # Create dependencies
            deps = SectionAgentDeps(
                db_session=self.db_session,
                knowledge_service=self.knowledge_service,
                conversation_id=request.conversation_id,
                protocol_id=request.protocol_id,
                section_id=request.section_id
            )
            
            # Save user message
            await self._save_message(
                conversation_id=request.conversation_id,
                role="user",
                content=request.message,
                model_id=request.model_id,
                additional_metadata=request.additional_metadata
            )
            
            start_time = time.time()
            
            response = await agent_wrapper.section_agent.run(request.message, deps=deps)
            
            execution_time = int((time.time() - start_time) * 1000)
            
            # Extract content properly from the response
            if hasattr(response, 'output'):
                # AgentRunResult case
                content = str(response.output)
            elif hasattr(response, 'content'):
                content = response.content
            else:
                content = str(response)

            # Save agent response
            await self._save_message(
                conversation_id=request.conversation_id,
                role="assistant", 
                content=content,
                model_id=request.model_id
            )
            
            # Save agent run record (non-blocking)
            try:
                await self._save_agent_run(
                    conversation_id=request.conversation_id,
                    agent_type=request.section_type,
                    user_input=request.message,
                    agent_response=response,
                    execution_time=execution_time
                )
            except Exception as run_error:
                logger.warning(f"Agent run logging failed, continuing: {run_error}")
            
            # Update agent state if needed
            await self._update_agent_state(request.conversation_id, response)
            
            return response
            
        except Exception as e:
            logger.error(f"Error in send_message: {str(e)}")
            await self.db_session.rollback()
            raise HTTPException(status_code=500, detail=f"Agent processing failed: {str(e)}")


    async def send_message_streaming(
        self,
        request: SendMessageForm
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """Send a message with streaming response for real-time chat"""
        
        # Implementation for streaming responses
        # This would be similar to send_message but yield chunks
        conversation = await self._get_conversation(request.conversation_id)
        if not conversation:
            yield {"error": "Conversation not found"}
            return
        
        # Save user message
        await self._save_message(request.conversation_id, "user", request.message, request.model_id)
        
        # Stream agent response (this would depend on your agent implementation)
        agent = self.agent_factory.get_agent_class(conversation.section_type.value)
        
        # For now, just yield a simple response
        # In a real implementation, you'd stream from the agent
        response_text = "This is a streaming response..."
        
        for chunk in response_text.split():
            yield {
                "type": "text",
                "content": chunk + " ",
                "done": False
            }
            await asyncio.sleep(0.1)  # Simulate streaming delay
        
        yield {
            "type": "text", 
            "content": "",
            "done": True
        }

# Initialize services
async def get_conversation_manager(db: DBSession):
    return ConversationManager(db)
