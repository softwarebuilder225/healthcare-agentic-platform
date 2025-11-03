"""
Objectives and Endpoints Agent
"""
import logging
from typing import Dict, List, Any, Optional
from pydantic_ai import RunContext, UsageLimits
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from common.models.protocol.chat_models import ConversationResponse
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent

logger = logging.getLogger(__name__)


class ObjectivesEndpointsAgent(BaseSectionAgent):
    
    def __init__(self):
        super().__init__("objectives_endpoints", ConversationResponse)
    
    async def register_tools(self):
        """Register knowledge base search tool with retry support"""
        
        @self.agent_instance.tool(retries=1)  # Allow 1 retry on tool failure (2 attempts total per call)
        async def get_knowledge_context(
            ctx: RunContext[SectionAgentDeps],
            query: str = Field(description="Search query for regulatory guidance, trial precedents, or endpoint recommendations"),
            max_results: int = Field(default=3, ge=1, le=5, description="Number of results (1-5)")
        ) -> List[Dict[str, Any]]:
            """
            Search knowledge base for evidence-based recommendations.
            
            ⚠️ USAGE LIMIT: Maximum 2 calls per conversation turn.
            Plan your searches strategically - you can make up to 2 separate searches if needed.
            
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
    
    async def generate_contextual_greeting(
        self,
        db_session: AsyncSession,
        protocol_id: int,
        section_id: int
    ) -> str:
        """
        Generate a context-aware initial greeting by analyzing trial and section background.
        
        This method:
        1. Fetches trial and section background information
        2. Creates agent instance with dependencies
        3. Uses agent to analyze context and generate personalized greeting
        4. Returns greeting with initial observations and targeted question
        
        Args:
            db_session: Database session
            protocol_id: Protocol ID
            section_id: Section ID
            
        Returns:
            Context-aware greeting message
        """
        from protocol._agents._base import create_agent_with_config
        from protocol.utils.utils_knowledge_base import KnowledgeBaseService
        from protocol.utils.utils_conversation import get_trial_background, get_section_background
        
        logger.info(f"Generating contextual greeting for objectives_endpoints")
        
        # Fetch background information
        trial_info = await get_trial_background(db_session, protocol_id)
        section_info = await get_section_background(db_session, protocol_id, section_id)
        
        # Build context string
        context_parts = []
        
        if trial_info:
            context_parts.append("=== TRIAL BACKGROUND ===")
            if trial_info.get("title"):
                context_parts.append(f"Trial Title: {trial_info['title']}")
            if trial_info.get("conditions"):
                context_parts.append(f"Conditions: {', '.join(trial_info['conditions'])}")
            if trial_info.get("trial_info"):
                context_parts.append(f"Additional Info:\n{trial_info['trial_info']}")
        
        if section_info:
            context_parts.append("\n=== SECTION BACKGROUND ===")
            for info in section_info:
                context_parts.append(f"\n[{info['type'].upper()}]")
                context_parts.append(info['content'])
        
        background_context = "\n".join(context_parts) if context_parts else None
        
        # Create agent instance
        kb_service = KnowledgeBaseService(db_session, protocol_id=protocol_id)
        agent, deps, _ = await create_agent_with_config(
            agent_instance=self,
            db_session=db_session,
            protocol_id=protocol_id,
            section_id=section_id,
            conversation_id=None,  # No history for greeting
            knowledge_base_service=kb_service
        )
        
        # Build prompt
        prompt = self._build_greeting_prompt(background_context)
        
        # Generate greeting with tool limits
        try:
            result = await agent.run(
                prompt,
                deps=deps,
                usage_limits=UsageLimits(tool_calls_limit=2)  # Max 2 tool calls
            )
            
            # Extract message from response
            if hasattr(result, 'output') and hasattr(result.output, 'message'):
                greeting = result.output.message
            elif hasattr(result, 'output') and isinstance(result.output, str):
                greeting = result.output
            else:
                greeting = str(result.output) if hasattr(result, 'output') else str(result)
            
            logger.info(f"Successfully generated contextual greeting ({len(greeting)} chars)")
            return greeting
            
        except Exception as e:
            logger.error(f"Agent run failed during greeting generation: {e}", exc_info=True)
            raise
    
    def _build_greeting_prompt(self, background_context: Optional[str]) -> str:
        """Build the prompt for generating a contextual greeting"""
        
        base_instruction = """You are starting a new conversation to help develop the Objectives and Endpoints section of a clinical trial protocol.

🚨 CRITICAL REMINDER: You operate under ABSOLUTE TRUTHFULNESS mandate.
- NEVER fabricate cost figures, timeline claims, or statistical data
- NEVER cite specific FDA/EMA sections without verification
- NEVER invent company precedents or trial outcomes
- If you don't have specific data, acknowledge this honestly
- "I don't know" is always acceptable and preferred over guessing

Your task is to:
1. Review the trial background and section information provided below
2. Provide a warm, professional greeting
3. Briefly acknowledge key aspects of the trial (in 1-2 sentences)
4. Share 2-3 initial observations or considerations about objectives/endpoints for this trial
   - Base observations on GENERAL regulatory principles, not fabricated data
   - If you identify potential issues, frame them as questions to explore, not definitive claims
   - Do NOT make specific cost/timeline/statistical predictions without verified data
5. Ask an opening question to engage the user and understand their priorities

Keep your response concise (4-6 sentences total) and conversational. Show that you've understood the context while being helpful and approachable.

REMEMBER: Be strategic and insightful, but ALWAYS truthful. Never fabricate to sound impressive.
"""
        
        if background_context:
            return f"""{base_instruction}

{background_context}

Generate your initial greeting now:"""
        else:
            return f"""{base_instruction}

NOTE: No background information was provided. Give a general greeting and ask the user to share information about their trial.

Generate your initial greeting now:"""
