
from typing                 import Dict, List, Any, Optional, AsyncGenerator
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy             import select, update, delete, desc, func, and_, or_


from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialSection
from common.sqlalchemy_models.my_trials._agent.agent import DeliverableAgentAssignment
from common.sqlalchemy_models.my_trials._agent.chat     import Conversation
from common.sqlalchemy_models.my_trials._main.enum     import SectionType




async def get_agent_id_for_deliverable(
    db_session: AsyncSession,
    deliverable_id: int
) -> Optional[str]:
    """
    Get the agent_id assigned to a deliverable.
    Each deliverable has exactly one orchestrator agent (DeliverableAgentAssignment).
    """
    stmt = select(DeliverableAgentAssignment.agent_id).where(
        DeliverableAgentAssignment.deliverable_id == deliverable_id
    )
    result = await db_session.execute(stmt)
    return result.scalar_one_or_none()


async def get_section_uq_id_from_section_id(
    db_session: AsyncSession,
    section_id: int
) -> Optional[str]:
    """Get section_uq_id from section_id — used for backend context, not routing."""
    stmt = select(MyTrialSection.section_uq_id).where(MyTrialSection.id == section_id)
    result = await db_session.execute(stmt)
    return result.scalar_one_or_none()


async def get_conversations_for_section(
    db_session: AsyncSession,
    deliverable_id: int,
    user_id: int,
    section_id: int
) -> List[Dict[str, Any]]:
    """
    Get all conversations for a specific deliverable section.
    Direct query using section_id - no JOIN needed!
    """
    stmt = select(Conversation).where(
        Conversation.deliverable_id == deliverable_id,
        Conversation.user_id == user_id,
        Conversation.section_id == section_id
    ).order_by(desc(Conversation.updated_at))
    
    result = await db_session.execute(stmt)
    conversations = result.scalars().all()
    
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


async def get_latest_conversation_for_section(
    db_session: AsyncSession,
    deliverable_id: int,
    user_id: int,
    section_id: int
) -> Optional[Conversation]:
    """Get the most recent conversation for a specific section"""
    stmt = select(Conversation).where(
        Conversation.deliverable_id == deliverable_id,
        Conversation.section_id == section_id,
        Conversation.user_id == user_id
    ).order_by(desc(Conversation.updated_at)).limit(1)
    
    result = await db_session.execute(stmt)
    return result.scalar_one_or_none()