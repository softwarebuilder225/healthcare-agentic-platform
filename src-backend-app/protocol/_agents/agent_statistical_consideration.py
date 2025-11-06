"""
Statistical Considerations Agent
"""
import logging
from typing import Dict, List, Any, Optional
from pydantic_ai import RunContext, UsageLimits
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from common.models.protocol.chat_models import ConversationResponse
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent

logger = logging.getLogger(__name__)


class StatisticalConsiderationsAgent(BaseSectionAgent):
    
    def __init__(self):
        super().__init__("statistical_considerations", ConversationResponse)
    
    async def register_tools(self):
        """Register knowledge base search tool with retry support"""
        
        @self.agent_instance.tool(retries=1)  # Allow 1 retry on tool failure (2 attempts total per call)
        async def get_knowledge_context(
            ctx: RunContext[SectionAgentDeps],
            query: str = Field(description="Search query for regulatory guidance, statistical methodology precedents, or analysis best practices"),
            max_results: int = Field(default=3, ge=1, le=5, description="Number of results (1-5)")
        ) -> List[Dict[str, Any]]:
            """
            Search knowledge base for evidence-based recommendations.
            
            ⚠️ USAGE LIMIT: Maximum 2 calls per conversation turn.
            Plan your searches strategically - you can make up to 2 separate searches if needed.
            
            Use when user asks about:
            - Regulatory guidance (FDA, EMA, ICH)
            - Examples of statistical approaches from similar trials
            - Sample size calculations and power analysis
            - Precedents for specific therapeutic area or endpoint type
            - Missing data handling strategies
            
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
    ) -> Dict[str, Any]:
        """
        Generate a context-aware initial greeting by analyzing trial and section background.
        
        This method:
        1. Fetches trial and section background information
        2. Creates agent instance with dependencies
        3. Uses agent to analyze context and generate personalized greeting
        4. Returns greeting with follow-up questions and references
        
        Args:
            db_session: Database session
            protocol_id: Protocol ID
            section_id: Section ID
            
        Returns:
            Dict with:
                - message: Context-aware greeting message
                - follow_up_questions: List of suggested questions
                - references_list: List of references used
        """
        from protocol._agents._base import create_agent_with_config
        from protocol.utils.utils_knowledge_base import KnowledgeBaseService
        from protocol.utils.utils_conversation import get_trial_background, get_section_background
        
        logger.info(f"Generating contextual greeting for statistical_considerations")
        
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
            
            # Extract response from ConversationResponse
            if hasattr(result, 'output') and isinstance(result.output, ConversationResponse):
                return {
                    "message": result.output.message,
                    "follow_up_questions": result.output.follow_up_questions or [],
                    "references_list": result.output.references_list or []
                }
            elif hasattr(result, 'output') and isinstance(result.output, str):
                # Fallback if response is just a string
                return {
                    "message": result.output,
                    "follow_up_questions": [],
                    "references_list": []
                }
            else:
                greeting_text = str(result.output) if hasattr(result, 'output') else str(result)
                return {
                    "message": greeting_text,
                    "follow_up_questions": [],
                    "references_list": []
                }
            
        except Exception as e:
            logger.error(f"Agent run failed during greeting generation: {e}", exc_info=True)
            raise
    
    def _build_greeting_prompt(self, background_context: Optional[str]) -> str:
        """Build the prompt for generating a contextual greeting with empowering follow-up questions"""
        
        base_instruction = """You are starting a new conversation to help develop the Statistical Considerations section of a clinical trial protocol.

    Your task is to:
    1. Review the trial background and section information provided below
    2. Provide a warm, professional greeting
    3. Briefly acknowledge key aspects of the trial (in 1-2 sentences)
    4. Share your initial observations or considerations about statistical methodology for this trial
        - Base observations on regulatory principles and best practices
        - Frame potential optimization opportunities as areas to explore together
        - Focus on statistical rigor, power, and regulatory acceptability
    5. Suggest 2-3 intelligent questions the USER could ask YOU to deepen their understanding
        - Format as: "You might want to ask me: 'Could you...?' or 'Can you explain...?'"
        - These should reveal insights they wouldn't have thought to explore

    Keep your response conversational. Show expertise through insightful observations while being helpful and approachable.

    Your goal: Help the user see immediate value, feel confident about optimizing their statistical approach, and know what sophisticated questions to ask.

    Example follow-up question suggestions:
    - "You might want to ask me: 'Could you show me how similar trials powered their studies for this type of endpoint?'"
    - "You could also explore: 'Can you explain the trade-offs between fixed-sample and adaptive designs for this indication?'"

    Remember: Empower the user by showing them what they don't know they should be asking."""

        if background_context:
            return f"""{base_instruction}

    {background_context}

    Generate your initial greeting now:"""
        else:
            return f"""{base_instruction}

    NOTE: No background information was provided. Give a general greeting, ask the user to share information about their trial, and suggest they could ask you about common challenges in statistical considerations development.

    Generate your initial greeting now:"""