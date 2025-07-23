"""
Conversation Manager and API Layer for Protocol Development System
"""
import asyncio
import time
import json
from typing import Dict, List, Any, Optional, Union, AsyncGenerator
from uuid import UUID, uuid4
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update, delete, desc, asc, func
from sqlalchemy.orm import selectinload
from fastapi import FastAPI, Depends, HTTPException, BackgroundTasks
from fastapi.responses import FileResponse
from pydantic import BaseModel

from common.db.dependencies import DBSession
from common.models.protocol.chat_models import StartConversationRequest, GetConversationsRequest, SendMessageRequest, ConversationResponse
# from common.models.protocol.section_models import CompletenessAssessment, GatheredInformation
from common.sqlalchemy_models.protocol.enum import ConversationStatus, SectionType
from common.sqlalchemy_models.protocol.chat import Conversation, ConversationMessage, ConversationSummary
# from common.sqlalchemy_models.protocol.sections import ProtocolSection
from common.sqlalchemy_models.protocol.agent import AgentRun, AgentState
# from common.sqlalchemy_models.protocol.approval import SectionApproval
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol

from protocol.utils.utils_section import SectionAgentFactory, SectionAgentDeps
from protocol.utils.utils_knowledge_base import KnowledgeBaseService
from protocol.utils.utils_generate import DocumentGenerationService
from protocol.utils.utils_protocol import estimate_appr_token_count

from pydantic_ai import RunContext


class UpdateConversationRequest(BaseModel):
    model_config = {"arbitrary_types_allowed": True}
    
    title: Optional[str] = None
    status: Optional[str] = None
    max_context_length: Optional[int] = None
    temperature: Optional[float] = None

class ApproveSectionRequest(BaseModel):
    model_config = {"arbitrary_types_allowed": True}
    
    reviewer_notes: Optional[str] = None

class ConversationSummaryResponse(BaseModel):
    id: str
    conversation_id: str
    summary_type: str
    content: str
    key_topics: List[str]
    important_facts: List[str]
    message_count: int
    token_count: int
    created_at: datetime
    version: int



##############################################################################
###################### Main Conversation Manager #############################
##############################################################################
class ConversationManager:
    def __init__(self, db_session: AsyncSession):
        self.db_session = db_session
        self.knowledge_service = KnowledgeBaseService(db_session)
        self.agent_factory = SectionAgentFactory()

    async def start_conversation(
        self,
        request: StartConversationRequest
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
        
        # Create new conversation
        conversation = Conversation(
            protocol_id=request.protocol_id,
            section_type= section_type.value,
            title=request.title or f"{section_type.value.replace('_', ' ').title()} Development",
            created_by=request.user_id
        )
        
        self.db_session.add(conversation)
        await self.db_session.commit()

        # Initialize agent state
        await self._initialize_agent_state(conversation.id, section_type)

        # Send initial message from agent
        await self._send_initial_agent_message(conversation.id, section_type, request.model_id)
        
        return str(conversation.id)


    async def get_conversations(
        self,
        request: GetConversationsRequest) -> List[Dict[str, Any]]:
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
    
    async def delete_conversation(self, conversation_id: str):
        delete_stmt = delete(Conversation).where(Conversation.id == conversation_id)
        result = await self.db_session.execute(delete_stmt)

        # Commit the transaction
        await self.db_session.commit()
        
        return result.rowcount > 0
        
    
    async def send_message(
        self,
        request: SendMessageRequest
    ) -> ConversationResponse:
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
        print("updated last access for conversation")
        # Save user message
        await self._save_message(request.conversation_id, "user", request.message, request.model_id)
        print("saved user message")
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
            await self._save_message(request.conversation_id, "agent", response.data.message, request.model_id)
            
            print("llm response saved")
            # Save agent run details
            await self._save_agent_run(
                request.conversation_id,
                conversation.section_type.value,
                request.message,
                response.data,
                execution_time
            )

            print("updated agent run")
            
            # Check if summarization is needed
            await self._check_and_create_summary(request.conversation_id, request.model_id)
            
            # Update agent state
            await self._update_agent_state(request.conversation_id, response.data)
            
            print("updated agent state")

            # Check if finalization was triggered
            # if hasattr(response.data, 'finalization_triggered') and response.data.finalization_triggered:
            #     draft_id = await self._create_section_draft(request.conversation_id, context['gathered_info'])
            #     response.data.finalization_triggered = True
            #     response.data.draft_id = draft_id
            
            return response.data
            
        except Exception as e:
            # Save error and return user-friendly message
            await self._save_message(request.conversation_id, "agent", f"I encountered an error: {str(e)}", request.model_id)
            return ConversationResponse(
                message="I'm sorry, I encountered an error processing your request. Please try again.",
                finalization_triggered=False
            )
    
    async def get_conversation_summaries(self, conversation_id: str) -> List[Dict[str, Any]]:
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


## to be tested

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
    
    ############################################
    ############# Helper methods ###############
    ############################################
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
    
    async def _get_conversation(self, conversation_id: str) -> Optional[Conversation]:
        stmt = select(Conversation).where(Conversation.id == conversation_id)
        result = await self.db_session.execute(stmt)
        return result.scalar_one_or_none()
    
    async def _get_all_conversations(self, protocol_id: str, user_id: int, section_type: SectionType) -> List[Conversation]:
        stmt = select(Conversation).where(
            Conversation.protocol_id == protocol_id,
            Conversation.created_by == user_id,
            Conversation.section_type == section_type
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
    
    async def _update_last_accessed(self, conversation_id: str):
        """Update last accessed timestamp"""
        update_query = update(Conversation).where(
            Conversation.id == conversation_id
        ).values(updated_at=datetime.now(timezone.utc))
        
        await self.db_session.execute(update_query)
        await self.db_session.commit()
    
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
        model_id: int,
        metadata: Dict[str, Any] = None
    ):
        message_token_count = estimate_appr_token_count(content)

        # Add message entry
        message = ConversationMessage(
            conversation_id=conversation_id,
            role=role,
            content=content,
            model_id=model_id,
            token_count=message_token_count,
            metadata=metadata or {}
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

    async def _check_and_create_summary(self, conversation_id: str, model_id: int):
        """Check if summarization is needed and create summary if so"""

        print("calling check for summary")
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
            print('creating summary')
            await self._create_summary(conversation_id, model_id)

        print("summary part done")

    async def _create_summary(self, conversation_id: str, model_id: int):
        """Create summary of older messages"""
        # Get latest summary to determine version and last summarized message
        latest_summary = await self._get_latest_summary(conversation_id)
        
        if latest_summary:
            # Get the timestamp of the last summarized message
            last_message_query = select(ConversationMessage.created_at).where(
                ConversationMessage.id == latest_summary.end_message_id
            )
            last_message_result = await self.db_session.execute(last_message_query)
            last_message_timestamp = last_message_result.scalar()

            # Get messages after last summary
            messages_query = select(ConversationMessage).where(
                ConversationMessage.conversation_id == conversation_id,
                ConversationMessage.id > last_message_timestamp
            ).order_by(asc(ConversationMessage.created_at))
            
            version = latest_summary.version + 1
        else:
            # Get all messages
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
                protocol_id=str(conversation.protocol_id)
            )
            
            # Generate summary using AI
            ctx = RunContext(deps=deps)
            ai_summary = await summary_agent.generate_conversation_summary(
                ctx=ctx,
                conversation_messages=formatted_messages,
                section_type=section_type
            )

            summary_content_token_count = estimate_appr_token_count(ai_summary.content)
    
            # Store summary
            summary = ConversationSummary(
                conversation_id=conversation_id,
                summary_type=ai_summary.summary_type,
                content=ai_summary.content,
                key_topics=ai_summary.key_topics,
                important_facts=ai_summary.important_facts,
                user_preferences=ai_summary.user_preferences,
                start_message_id=messages_to_summarize[0].id,
                end_message_id=messages_to_summarize[-1].id,
                message_count=len(messages_to_summarize),
                token_count=summary_content_token_count,
                version=version
            )
            
            self.db_session.add(summary)
            await self.db_session.commit()
            
            # Update conversation
            update_query = update(Conversation).where(
                Conversation.id == conversation_id
            ).values(
                total_tokens=summary_content_token_count,
                last_summary_message_id=messages_to_summarize[-1].id,
                summary_version=version
            )
            
            await self.db_session.execute(update_query)
            await self.db_session.commit()
            
            print(f"Created summary for conversation {conversation_id}, version {version}")
            
        except Exception as e:
            raise (f"Error creating summary: {e}")

    async def _get_latest_summary(self, conversation_id: str) -> Optional[ConversationSummary]:
        """Get the latest summary for a conversation"""
        query = select(ConversationSummary).where(
            ConversationSummary.conversation_id == conversation_id
        ).order_by(desc(ConversationSummary.version)).limit(1)
        
        result = await self.db_session.execute(query)
        return result.scalar_one_or_none()
    
    async def _build_conversation_context_with_summary(self, conversation_id: str) -> Dict[str, Any]:
        """Build comprehensive context for agent with summary support"""
        
        # Get conversation with messages
        conversation = await self._get_conversation_with_messages(conversation_id)
        
        # Get agent state
        agent_state = await self._get_agent_state(conversation_id)
        
        # Get knowledge base context
        knowledge_context = await self.knowledge_service.get_knowledge_context(
            str(conversation.protocol_id),
            conversation.section_type.value
        )
        
        # Get latest summary
        latest_summary = await self._get_latest_summary(conversation_id)
        
        # Determine which messages to include
        messages_to_include = conversation.messages
        context_parts = []
        
        if latest_summary:
            context_parts.append(f"Previous conversation summary: {latest_summary.content}")
            
            # Only include messages after the summarized ones
            end_message_index = next(
                (i for i, msg in enumerate(conversation.messages) if msg.id == latest_summary.end_message_id), 
                -1
            )
            if end_message_index >= 0:
                messages_to_include = conversation.messages[end_message_index + 1:]
        
        for message in messages_to_include:  # Last 20 messages
            context_parts.append(f"{message.role}: {message.content}")
        
        return {
            "messages": "\n".join(context_parts),
            "gathered_info": agent_state.gathered_information if agent_state else {},
            "knowledge_context": knowledge_context,
            "section_type": conversation.section_type.value
        }
    
    async def _send_initial_agent_message(self, conversation_id: str, section_type: SectionType, model_id: int):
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

        await self._save_message(conversation_id, "agent", message, model_id)
    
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

    async def send_message_streaming(
        self,
        request: SendMessageRequest
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """Send a message with streaming response for real-time chat"""
        
        # Initial validation and setup (same as regular send_message)
        protocol = await self._get_protocol(request.protocol_id)
        if not protocol:
            yield {"type": "error", "content": "Protocol not found"}
            return
        
        conversation = await self._get_conversation(request.conversation_id)
        if not conversation:
            yield {"type": "error", "content": "Conversation not found"}
            return

        # Update last accessed time
        await self._update_last_accessed(request.conversation_id)
        
        # Save user message first
        await self._save_message(request.conversation_id, "user", request.message, request.model_id)
        
        # Yield user message confirmation
        yield {
            "type": "user_message_saved",
            "content": request.message,
            "timestamp": datetime.now().isoformat()
        }
        
        # Get agent and prepare dependencies
        agent = self.agent_factory.create_agent(conversation.section_type.value)
        deps = SectionAgentDeps(
            db_session=self.db_session,
            knowledge_service=self.knowledge_service,
            conversation_id=request.conversation_id,
            protocol_id=request.protocol_id
        )
        
        # Get conversation context
        context = await self._build_conversation_context_with_summary(request.conversation_id)
        
        # Yield status update
        yield {
            "type": "agent_thinking",
            "content": "Agent is processing your message...",
        }
        
        start_time = time.time()
        full_response = ""
        
        try:
            # Construct input for agent
            agent_input = f"""
            User message: {request.message}
            
            Conversation context: {context['messages']}
            
            Current gathered information: {context['gathered_info']}
            
            Knowledge base context: {context['knowledge_context']}
            
            Please respond appropriately and determine if we're ready to finalize this section.
            """
            
            # Check if the agent supports streaming
            if hasattr(agent.section_agent, 'run_stream'):
                # Use streaming if available
                async for chunk in agent.section_agent.run_stream(agent_input, deps=deps):
                    if hasattr(chunk, 'data'):
                        chunk_text = chunk.data
                    elif isinstance(chunk, str):
                        chunk_text = chunk
                    else:
                        chunk_text = str(chunk)
                    
                    full_response += chunk_text
                    
                    yield {
                        "type": "agent_chunk",
                        "content": chunk_text,
                        "timestamp": datetime.now().isoformat()
                    }
            else:
                # Fallback to regular run method with simulated streaming
                response = await agent.section_agent.run(agent_input, deps=deps)
                
                # Simulate streaming by sending the response in chunks
                if hasattr(response, 'data') and hasattr(response.data, 'message'):
                    full_response = response.data.message
                else:
                    full_response = str(response)
                
                # Split into words and stream them
                words = full_response.split()
                current_chunk = ""
                
                for i, word in enumerate(words):
                    current_chunk += word + " "
                    
                    # Send chunk every 3-5 words or at the end
                    if (i + 1) % 4 == 0 or i == len(words) - 1:
                        yield {
                            "type": "agent_chunk", 
                            "content": current_chunk,
                            "timestamp": datetime.now().isoformat()
                        }
                        current_chunk = ""
                        
                        # Small delay to simulate typing
                        await asyncio.sleep(0.1)
            
            execution_time = int((time.time() - start_time) * 1000)
            
            # Save the complete agent response
            await self._save_message(request.conversation_id, "agent", full_response, request.model_id)
            
            # Create a ConversationResponse object for consistency with existing code
            conversation_response = ConversationResponse(
                message=full_response,
                finalization_triggered=False  # You can enhance this based on your logic
            )
            
            # Save agent run details
            await self._save_agent_run(
                request.conversation_id,
                conversation.section_type.value,
                request.message,
                conversation_response,
                execution_time
            )
            
            # Check if summarization is needed
            await self._check_and_create_summary(request.conversation_id, request.model_id)
            
            # Update agent state
            await self._update_agent_state(request.conversation_id, conversation_response)
            
            # Yield completion status
            yield {
                "type": "agent_complete",
                "content": full_response,
                "timestamp": datetime.now().isoformat(),
                "execution_time_ms": execution_time,
                "finalization_triggered": conversation_response.finalization_triggered
            }
            
        except Exception as e:
            error_message = f"I encountered an error: {str(e)}"
            await self._save_message(request.conversation_id, "agent", error_message, request.model_id)
            
            yield {
                "type": "error",
                "content": error_message,
                "timestamp": datetime.now().isoformat()
            }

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
            
            start_conv_request = StartConversationRequest(
                protocol_id=9,
                section_type='eligibility_criteria',
                user_id = 8,
                model_id=1
            )
            manager = ConversationManager(db_session=session)

            # testing - starting a conversation
            # conversation_id = await manager.start_conversation(start_conv_request)
            # print("Execution completed")
            # print(f"conversation_id: {conversation_id}")

            # testing - fetch all conversations
            # get_conv_request = GetConversationsRequest(
            #     protocol_id=9,
            #     section_type='eligibility_criteria',
            #     user_id = 8
            # )
            # convs = await manager.get_conversations(get_conv_request)
            # print(convs)
            
            # testing - fetch all conversation history (messages)
            # convs = await manager.get_conversation_history(3)
            # print(convs)

            # testing - deleting the conversation
            # convs = await manager.delete_conversation(3)
            # print(convs)

            # testing - sending message request for LLM response
            send_msg_request = SendMessageRequest(
                protocol_id=9,
                user_id=8,
                conversation_id=3,
                model_id=1,
                message='what does eligibility criteria section specifically cover?'
            )
            response = await manager.send_message(send_msg_request)
            print("Execution completed")
            print(f"LLM response: {response}")


    # Run the test
    asyncio.run(main())