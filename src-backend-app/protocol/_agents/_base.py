"""
Base classes and dependencies for all protocol section agents
"""
from typing import Any
from pydantic import BaseModel
from pydantic_ai import RunContext
from sqlalchemy.ext.asyncio import AsyncSession

from protocol.utils.utils_knowledge_base import KnowledgeBaseService
from common.models.protocol.section_models import GatheredInformation

class SectionAgentDeps(BaseModel):
    """Dependencies for all section agents"""
    db_session           : AsyncSession
    knowledge_service    : KnowledgeBaseService
    conversation_id      : int
    protocol_id          : int
    section_id           : int

    class Config:
        arbitrary_types_allowed = True

class BaseSectionAgent:
    """Base class for all section agents"""
    def __init__(self, section_type: str, result_type: type):
        self.section_type = section_type
        self.result_type = result_type
    
    @property
    def section_agent(self):
        """Get the section agent - implemented by subclasses"""
        raise NotImplementedError("Subclasses must implement section_agent property")
    
    async def generate_final_section(
        self,
        ctx: RunContext[SectionAgentDeps],
        gathered_info: GatheredInformation
    ):
        """Generate final section - to be implemented by subclasses"""
        raise NotImplementedError("Subclasses must implement generate_final_section")