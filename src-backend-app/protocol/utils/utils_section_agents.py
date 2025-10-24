
from typing                 import Dict, List, Any, Optional, AsyncGenerator
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy             import select, update, delete, desc, func, and_, or_


from common.sqlalchemy_models.protocol.sections import SectionList, SectionAgentRelation
from common.sqlalchemy_models.protocol.chat import Conversation
from fastapi                                    import HTTPException, BackgroundTasks



async def get_primary_agent_for_section(
    db_session: AsyncSession, 
    protocol_id: int, 
    section_id: int
) -> Optional[SectionAgentRelation]:
    """Get the primary agent for a section"""
    stmt = select(SectionAgentRelation).where(
        SectionAgentRelation.protocol_id == protocol_id,
        SectionAgentRelation.section_id == section_id,
        SectionAgentRelation.is_primary == True
    )
    result = await db_session.execute(stmt)
    return result.scalar_one_or_none()


async def get_section_type_from_section_id(
    db_session: AsyncSession, 
    section_id: int
) -> str:
    """Get section_type from section_id"""
    stmt = select(SectionList.section_type).where(SectionList.id == section_id)
    result = await db_session.execute(stmt)
    section_type_enum = result.scalar_one_or_none()
    
    if not section_type_enum:
        raise HTTPException(status_code=404, detail=f"Section with ID {section_id} not found")
    
    # Convert enum to string value
    return section_type_enum.value


async def get_conversations_for_section(
    db_session: AsyncSession,
    protocol_id: int,
    user_id: int,
    section_id: int
) -> List[Dict[str, Any]]:
    """Get all conversations for a specific protocol section"""
    # Get all agents for this section
    agents_stmt = select(SectionAgentRelation).where(
        SectionAgentRelation.protocol_id == protocol_id,
        SectionAgentRelation.section_id == section_id
    )
    agents_result = await db_session.execute(agents_stmt)
    agents = agents_result.scalars().all()
    
    if not agents:
        return []
    
    # Get conversations for all agents of this section
    agent_ids = [agent.id for agent in agents]
    conversations = await get_all_conversations_for_agents(db_session, protocol_id, user_id, agent_ids)
    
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


async def get_latest_conversation_for_agent(
    db_session: AsyncSession,
    protocol_id: int,
    user_id: int,
    agent_id: int
) -> Optional[Conversation]:
    """Get the most recent conversation for a specific agent"""
    stmt = select(Conversation).where(
        Conversation.protocol_id == protocol_id,
        Conversation.agent_id == agent_id,
        Conversation.user_id == user_id
    ).order_by(desc(Conversation.updated_at)).limit(1)
    
    result = await db_session.execute(stmt)
    return result.scalar_one_or_none()


async def get_all_conversations_for_agents(
    db_session: AsyncSession,
    protocol_id: int,
    user_id: int,
    agent_ids: List[int]
) -> List[Conversation]:
    """Get all conversations for multiple agents"""
    stmt = select(Conversation).where(
        Conversation.protocol_id == protocol_id,
        Conversation.user_id == user_id,
        Conversation.agent_id.in_(agent_ids)
    ).order_by(desc(Conversation.updated_at))
    
    result = await db_session.execute(stmt)
    return result.scalars().all()