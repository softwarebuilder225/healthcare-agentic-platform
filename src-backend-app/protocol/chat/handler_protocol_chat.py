"""
Conversation Manager and API Layer for Protocol Development System
"""
import asyncio
import time
from typing import Dict, List, Any, Optional, Union
from uuid import UUID, uuid4
from datetime import datetime
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update, delete
from sqlalchemy.orm import selectinload
from fastapi import FastAPI, Depends, HTTPException, BackgroundTasks
from fastapi.responses import FileResponse
from pydantic import BaseModel
import json

from common.db.dependencies import DBSession
from common.models.protocol.chat_models import ConversationResponse
# from common.models.protocol.section_models import CompletenessAssessment, GatheredInformation
from common.sqlalchemy_models.protocol.enum import ConversationStatus, SectionType
from common.sqlalchemy_models.protocol.chat import Conversation, ConversationMessage
# from common.sqlalchemy_models.protocol.sections import ProtocolSection
from common.sqlalchemy_models.protocol.agent import AgentRun, AgentState
# from common.sqlalchemy_models.protocol.approval import SectionApproval
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol

from protocol.utils.utils_section import SectionAgentFactory, SectionAgentDeps
from protocol.utils.utils_knowledge_base import KnowledgeBaseService
from protocol.utils.utils_generate import DocumentGenerationService
from protocol.utils.utils_protocol import estimate_appr_token_count

from pydantic_ai import RunContext

class StartConversationRequest(BaseModel):
    model_config = {"arbitrary_types_allowed": True}
    
    protocol_id: str
    section_type: str
    title: Optional[str] = None

class SendMessageRequest(BaseModel):
    model_config = {"arbitrary_types_allowed": True}
    
    message: str
    metadata: Dict[str, Any] = {}

class ApproveSectionRequest(BaseModel):
    model_config = {"arbitrary_types_allowed": True}
    
    reviewer_notes: Optional[str] = None

# Main Conversation Manager
class ConversationManager:
    def __init__(self, db_session: AsyncSession):
        self.db_session = db_session
        self.knowledge_service = KnowledgeBaseService(db_session)
        self.agent_factory = SectionAgentFactory()

    async def get_conversations(self):
        pass
    
    async def delete_conversation(self, conversation_id: str):
        delete_stmt = delete(Conversation).where(Conversation.id == conversation_id)
        result = await self.db_session.execute(delete_stmt)

        # Commit the transaction
        await self.db_session.commit()
        
        return result.rowcount > 0

    async def get_conversation_summaries(self):
        pass
    
    
    async def start_conversation(
        self,
        request: StartConversationRequest,
        user_id: int
    ) -> str:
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
        
        # Check if conversation already exists for this section
        existing_conv = await self._get_existing_conversation(
            request.protocol_id, section_type, user_id
        )

        if existing_conv and existing_conv.status == ConversationStatus.ACTIVE:
            return str(existing_conv.id)
        
        # Create new conversation
        conversation = Conversation(
            protocol_id=request.protocol_id,
            section_type= section_type.value,
            title=request.title or f"{section_type.value.replace('_', ' ').title()} Development",
            created_by=user_id
        )
        
        self.db_session.add(conversation)
        await self.db_session.commit()

        # Initialize agent state
        await self._initialize_agent_state(conversation.id, section_type)

        # Send initial message from agent
        await self._send_initial_agent_message(conversation.id, section_type)
        
        return str(conversation.id)
    
    async def send_message(
        self,
        conversation_id: str,
        request: SendMessageRequest,
        user_id: str
    ) -> ConversationResponse:
        """Send a message in a conversation"""
        
        # Get conversation
        conversation = await self._get_conversation(conversation_id)
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
        
        # Save user message
        await self._save_message(conversation_id, "user", request.message)
        
        # Get or create agent
        agent = self.agent_factory.create_agent(conversation.section_type.value)
        
        # Prepare agent dependencies
        deps = SectionAgentDeps(
            db_session=self.db_session,
            knowledge_service=self.knowledge_service,
            conversation_id=conversation_id,
            protocol_id=str(conversation.protocol_id)
        )
        
        # Get conversation context
        context = await self._build_conversation_context(conversation_id)
        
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
            await self._save_message(conversation_id, "agent", response.data.message)
            
            # Save agent run details
            await self._save_agent_run(
                conversation_id,
                conversation.section_type.value,
                request.message,
                response.data,
                execution_time
            )
            
            # Update agent state
            await self._update_agent_state(conversation_id, response.data)
            
            # Check if finalization was triggered
            if hasattr(response.data, 'finalization_triggered') and response.data.finalization_triggered:
                draft_id = await self._create_section_draft(conversation_id, context['gathered_info'])
                response.data.finalization_triggered = True
                response.data.draft_id = draft_id
            
            return response.data
            
        except Exception as e:
            # Save error and return user-friendly message
            await self._save_message(conversation_id, "agent", f"I encountered an error: {str(e)}")
            return ConversationResponse(
                message="I'm sorry, I encountered an error processing your request. Please try again.",
                finalization_triggered=False
            )
    
    async def approve_section(
        self,
        section_id: str,
        request: ApproveSectionRequest,
        approver_id: str
    ) -> Dict[str, Any]:
        """Approve a protocol section"""
        
        # Get section
        stmt = select(ProtocolSection).where(ProtocolSection.id == section_id)
        result = await self.db_session.execute(stmt)
        section = result.scalar_one_or_none()
        
        if not section:
            raise HTTPException(status_code=404, detail="Section not found")
        
        # Update section status
        section.status = ConversationStatus.APPROVED
        section.approved_by = approver_id
        section.approved_at = datetime.now()
        section.reviewer_notes = request.reviewer_notes
        
        # Create approval record
        approval = SectionApproval(
            section_id=section_id,
            approver_id=approver_id,
            status="approved",
            comments=request.reviewer_notes
        )
        
        self.db_session.add(approval)
        await self.db_session.commit()
        
        return {
            "section_id": section_id,
            "status": "approved",
            "approved_at": section.approved_at.isoformat(),
            "approved_by": approver_id
        }
    
    async def get_conversation_history(
        self,
        conversation_id: str
    ) -> Dict[str, Any]:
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
    
    async def get_protocol_overview(
        self,
        protocol_id: str
    ) -> Dict[str, Any]:
        """Get protocol overview with all sections status"""
        
        protocol = await self._get_protocol_with_sections(protocol_id)
        if not protocol:
            raise HTTPException(status_code=404, detail="Protocol not found")
        
        # Get knowledge base status
        kb_status = "not_started"
        if hasattr(protocol, 'knowledge_base') and protocol.knowledge_base:
            kb_status = protocol.knowledge_base.research_status
        
        # Get sections status
        sections_status = {}
        for section_type in SectionType:
            sections_status[section_type.value] = {
                "status": "not_started",
                "conversation_id": None,
                "draft_available": False,
                "approved": False
            }
        
        if hasattr(protocol, 'sections'):
            for section in protocol.sections:
                if hasattr(section, 'is_current') and section.is_current:
                    sections_status[section.section_type.value] = {
                        "status": section.status.value,
                        "conversation_id": str(section.conversation_id) if section.conversation_id else None,
                        "draft_available": section.status in [ConversationStatus.PENDING_APPROVAL, ConversationStatus.APPROVED],
                        "approved": section.status == ConversationStatus.APPROVED
                    }
        
        return {
            "protocol": {
                "id": str(protocol.id),
                "title": getattr(protocol, 'title', 'Unknown'),
                "molecule_name": getattr(protocol, 'molecule_name', 'Unknown'),
                "indication": getattr(protocol, 'indication', 'Unknown'),
                "study_phase": getattr(protocol, 'study_phase', 'Unknown'),
                "sponsor": getattr(protocol, 'sponsor', 'Unknown'),
                "created_at": protocol.created_at.isoformat() if hasattr(protocol, 'created_at') else datetime.now().isoformat()
            },
            "knowledge_base_status": kb_status,
            "sections_status": sections_status,
            "overall_progress": sum(1 for s in sections_status.values() if s["approved"]) / len(sections_status) if sections_status else 0
        }
    
    # Helper methods
    async def _get_protocol(self, protocol_id: str) -> Optional[MyProtocol]:
        stmt = select(MyProtocol).where(MyProtocol.protocol_uq_id == protocol_id)
        result = await self.db_session.execute(stmt)
        return result.scalar_one_or_none()

    async def _get_protocol_with_sections(self, protocol_id: str) -> Optional[MyProtocol]:
        stmt = select(MyProtocol).where(MyProtocol.protocol_uq_id == protocol_id)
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
    
    async def _get_conversation(self, conversation_id: str) -> Optional[Conversation]:
        stmt = select(Conversation).where(Conversation.id == conversation_id)
        result = await self.db_session.execute(stmt)
        return result.scalar_one_or_none()
    
    async def _get_conversation_with_messages(self, conversation_id: str) -> Optional[Conversation]:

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
    
    async def _get_existing_conversation(
        self,
        protocol_id: str,
        section_type: SectionType,
        user_id: int
    ) -> Optional[Conversation]:
        stmt = select(Conversation).where(
            Conversation.protocol_id == protocol_id,
            Conversation.section_type == section_type,
            Conversation.created_by == user_id
        ).order_by(Conversation.created_at.desc())
        result = await self.db_session.execute(stmt)
        return result.scalars().first()
    
    async def _save_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        metadata: Dict[str, Any] = None
    ):
        message_token_count = estimate_appr_token_count(content)

        message = ConversationMessage(
            conversation_id=conversation_id,
            role=role,
            content=content,
            token_count=message_token_count,
            metadata=metadata or {}
        )
        self.db_session.add(message)
        await self.db_session.commit()
    
    async def _save_agent_run(
        self,
        conversation_id: str,
        agent_type: str,
        user_input: str,
        agent_response: ConversationResponse,
        execution_time: int
    ):
        agent_run = AgentRun(
            conversation_id=conversation_id,
            agent_type=agent_type,
            user_input=user_input,
            agent_response=agent_response.model_dump(),
            execution_time_ms=execution_time,
            knowledge_items_used=getattr(agent_response, 'knowledge_items_referenced', [])
        )
        self.db_session.add(agent_run)
        await self.db_session.commit()
    
    async def _initialize_agent_state(self, conversation_id: str, section_type: SectionType):
        state = AgentState(
            conversation_id=conversation_id,
            section_type=section_type.value,
            gathered_information={},
            completeness_score=0,
            missing_elements=[],
            ready_for_finalization=False
        )
        self.db_session.add(state)
        await self.db_session.commit()
    
    async def _get_agent_state(self, conversation_id: str) -> Optional[AgentState]:
        stmt = select(AgentState).where(AgentState.conversation_id == conversation_id)
        result = await self.db_session.execute(stmt)
        return result.scalar_one_or_none()
    
    async def _update_agent_state(
        self,
        conversation_id: str,
        response: ConversationResponse
    ):
        """Update agent state based on conversation response"""
        stmt = select(AgentState).where(AgentState.conversation_id == conversation_id)
        result = await self.db_session.execute(stmt)
        state = result.scalar_one_or_none()
        
        if state:
            # Update completeness info if provided
            if hasattr(response, 'completeness_info') and response.completeness_info:
                state.completeness_score = int(response.completeness_info.get('score', 0) * 100)
                state.missing_elements = response.completeness_info.get('missing_elements', [])
                state.ready_for_finalization = getattr(response, 'should_finalize', False)
            
            state.last_updated = datetime.now()
            await self.db_session.commit()
    
    async def _build_conversation_context(self, conversation_id: str) -> Dict[str, Any]:
        """Build comprehensive context for agent"""
        
        # Get conversation with messages
        conversation = await self._get_conversation_with_messages(conversation_id)
        
        # Get agent state
        agent_state = await self._get_agent_state(conversation_id)
        
        # Get knowledge base context
        knowledge_context = await self.knowledge_service.get_knowledge_context(
            str(conversation.protocol_id),
            conversation.section_type.value
        )
        
        # Format recent messages
        recent_messages = []
        if hasattr(conversation, 'messages') and conversation.messages:
            for msg in conversation.messages[-10:]:  # Last 10 messages
                recent_messages.append(f"{msg.role}: {msg.content}")
        
        return {
            "messages": "\n".join(recent_messages),
            "gathered_info": agent_state.gathered_information if agent_state else {},
            "knowledge_context": knowledge_context,
            "section_type": conversation.section_type.value
        }
    
    async def _send_initial_agent_message(self, conversation_id: str, section_type: SectionType):
        """Send initial greeting message from agent"""
        
        initial_messages = {
            "objectives_endpoints": "Hello! I'm here to help you develop the study objectives and endpoints section. Let's start by discussing your primary study objective. What are you hoping to achieve with this clinical trial?",
            "study_design": "Hi! I'll help you design the study methodology. To get started, can you tell me about your study phase and what type of design you're considering?",
            "eligibility_criteria": "Hello! I'll assist you in developing eligibility criteria that ensure patient safety while enabling successful recruitment. Let's begin with your target patient population - who should be included in this study?",
            "study_intervention": "Hi! I'm here to help define your study intervention details. Let's start with your investigational product - can you tell me about the molecule you're studying?",
            "schedule_activities": "Hello! I'll help you create a comprehensive schedule of study activities. To begin, what's the overall duration of your study and what are the main study periods?",
            "statistical_considerations": "Hi! I'll assist with the statistical aspects of your protocol. Let's start with your primary endpoint - how do you plan to analyze it?"
        }
        
        message = initial_messages.get(section_type.value, "Hello! I'm here to help you develop this protocol section. How can we get started?")

        await self._save_message(conversation_id, "agent", message)
    
    async def _create_section_draft(
        self,
        conversation_id: str,
        gathered_info: Dict[str, Any]
    ) -> str:
        """Create a draft section from gathered information"""
        
        conversation = await self._get_conversation(conversation_id)
        agent = self.agent_factory.create_agent(conversation.section_type.value)
        
        # Convert gathered info to proper model
        try:
            gathered_model = GatheredInformation(**gathered_info)
        except Exception as e:
            # If conversion fails, create a minimal model
            gathered_model = GatheredInformation()
        
        # Generate structured section
        deps = SectionAgentDeps(
            db_session=self.db_session,
            knowledge_service=self.knowledge_service,
            conversation_id=conversation_id,
            protocol_id=str(conversation.protocol_id)
        )
        
        # This would call the specific agent's generate_final_section method
        try:
            final_section = await agent.generate_final_section(
                RunContext(deps=deps),
                gathered_model
            )
        except Exception as e:
            # If section generation fails, create a placeholder
            final_section = {"content": "Draft section content", "error": str(e)}
        
        # Save as protocol section
        section = ProtocolSection(
            protocol_id=conversation.protocol_id,
            conversation_id=conversation_id,
            section_type=conversation.section_type,
            content=final_section.model_dump() if hasattr(final_section, 'model_dump') else final_section,
            status=ConversationStatus.PENDING_APPROVAL,
            created_by=getattr(conversation, 'created_by', 'unknown')
        )
        
        self.db_session.add(section)
        await self.db_session.commit()
        
        # Update conversation status
        conversation.status = ConversationStatus.DRAFT_READY
        await self.db_session.commit()
        
        return str(section.id)

# Initialize services
async def get_conversation_manager(db: DBSession):
    return ConversationManager(db)

async def get_document_service(db: DBSession):
    return DocumentGenerationService(
        db_session=db,
        template_directory="/app/templates",
        output_directory="/app/outputs"
    )


if __name__=="__main__":

    from common.db.session import get_async_db
    print("Starting execution")

    async def main():
        async for session in get_async_db():
            user_id = 8
            request = StartConversationRequest(
                protocol_id='KP-1234B123',
                section_type='eligibility_criteria'
            )
            manager = ConversationManager(db_session=session)

            # testing - starting a conversation
            # conversation_id = await manager.start_conversation(request, user_id)
            # print("Execution completed")
            # print(f"conversation_id: {conversation_id}")
            

            # testing - fetch all conversation history
            # convs = await manager.get_conversation_history('baca1532-6590-4af5-82aa-9e72ed92e45e')
            # print(convs)

            # testing - deleting the conversation
            convs = await manager.delete_conversation('baca1532-6590-4af5-82aa-9e72ed92e45e')
            print(convs)

 # Run the test
asyncio.run(main())