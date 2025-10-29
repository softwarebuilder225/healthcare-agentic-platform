"""
Objectives and Endpoints Agent
"""
import logging
from typing import Dict, List, Any
from pydantic_ai import RunContext
from pydantic import Field

from common.models.protocol.chat_models import ConversationResponse
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent

logger = logging.getLogger(__name__)


class ObjectivesEndpointsAgent(BaseSectionAgent):
    
    def __init__(self):
        super().__init__("objectives_endpoints", ConversationResponse)
    
    async def register_tools(self):
        """Register knowledge base search tool"""
        
        @self.agent_instance.tool(retries=1)  # Allow 1 retry on tool failure (2 attempts total)
        async def get_knowledge_context(
            ctx: RunContext[SectionAgentDeps],
            query: str = Field(description="Search query for regulatory guidance, trial precedents, or endpoint recommendations"),
            max_results: int = Field(default=3, ge=1, le=5, description="Number of results (1-5)")
        ) -> List[Dict[str, Any]]:
            """
            Search knowledge base for evidence-based recommendations.
            
            Use when user asks about:
            - Regulatory guidance (FDA, EMA, ICH)
            - Examples of endpoints from similar trials
            - Endpoint validation or feasibility
            - Precedents for specific therapeutic area
            
            Returns documents with title, summary, similarity score, source type.
            """
            try:
                logger.info(f"KB search: '{query[:50]}...', max={max_results}")
                results = await ctx.deps.knowledge_base_service.get_knowledge_context(
                    query=query, k=max_results, min_similarity=20
                )
                logger.info(f"Found {len(results)} docs" if results else "No results")
                return results
            except Exception as e:
                logger.error(f"KB search failed: {e}", exc_info=True)
                return []
