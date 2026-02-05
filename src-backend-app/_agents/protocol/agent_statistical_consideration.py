"""
Statistical Considerations Agent
"""
import logging
from typing import Dict, List, Any, Optional
from pydantic_ai import RunContext, UsageLimits
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from common.models.protocol.chat_models import ConversationResponse, FormalSectionDraftResponse
from _agents._base import SectionAgentDeps, BaseSectionAgent
from common.utils.util_general import get_bedrock_model_config

logger = logging.getLogger(__name__)


class StatisticalConsiderationsAgent(BaseSectionAgent):
    
    def __init__(self):
        super().__init__("statistical_considerations", ConversationResponse)
    
    def _register_dynamic_instructions(self):
        """Provide conversation state metadata to support phase-based behavior"""
        
        # First call parent's dynamic instructions
        super()._register_dynamic_instructions()
        
        # Add simple conversation state metadata
        @self._agent_instance.instructions
        async def provide_conversation_metadata(ctx: RunContext[SectionAgentDeps]) -> str:
            """Provide factual conversation state information"""
            
            conversation_history = ctx.deps.conversation_history or ""
            history_length = len(conversation_history)
            
            # Count approximate number of exchanges (rough heuristic)
            # Each exchange typically has "User:" and "Assistant:" markers
            user_messages = conversation_history.count("User:")
            
            return f"""
=== CONVERSATION STATE METADATA ===

**Conversation History Length:** {history_length} characters
**Approximate Message Exchanges:** {user_messages}
**History Available:** {'Yes' if history_length > 100 else 'No (new conversation)'}

Note: Use your system prompt's phase guidelines (Messages ~1-3, ~4-6, ~7+) to determine current phase and appropriate behavior.
"""
    
    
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
        
        @self.agent_instance.tool(retries=1)
        async def draft_formal_section(
            ctx: RunContext[SectionAgentDeps]
        ) -> FormalSectionDraftResponse:
            """
            Generate formal, FDA-compliant Statistical Considerations section text.
            
            ⚠️ CRITICAL: This tool should ONLY be called when:
            1. User explicitly asks to draft/write the final section
            2. You have gathered sufficient information through the conversation
            3. You understand the sample size calculation, statistical methods, and analysis populations
            
            This tool produces FORMAL PROTOCOL LANGUAGE suitable for FDA submission.
            
            WHEN TO USE:
            - User says: "Draft the final section", "Write the statistical considerations section", 
              "Can you now create the formal section?", etc.
            - You have enough context from the conversation to write complete statistical plan
            
            WHEN NOT TO USE:
            - During information gathering discussions
            - When providing recommendations or alternatives
            - When user is still exploring options
            
            OUTPUT FORMAT:
            The tool will generate:
            1. Formal section text written in clinical protocol style
            2. All references cited in the section
            
            NO FOLLOW-UP QUESTIONS: This tool returns final deliverable text only.
            """
            try:
                logger.info("Drafting formal Statistical Considerations section")
                
                # Get conversation history to extract all relevant information
                conversation_history = ctx.deps.conversation_history or ""
                
                # Construct a specialized prompt for formal section writing
                formal_prompt = f"""
You are now writing the FORMAL Statistical Considerations section for a clinical trial protocol.

Based on the conversation history below, create a complete, FDA-compliant section that includes:

1. **SAMPLE SIZE DETERMINATION**: Sample size calculation with assumptions and justification
2. **ANALYSIS POPULATIONS**: Definitions of ITT, PP, Safety, and other analysis sets
3. **STATISTICAL METHODS**: 
   - Primary endpoint analysis method
   - Secondary endpoint analysis methods
   - Handling of missing data
   - Multiplicity adjustments (if applicable)
4. **INTERIM ANALYSES** (if applicable): Timing, stopping rules, alpha spending
5. **SUBGROUP ANALYSES** (if planned): Pre-specified subgroups and methods

CONVERSATION CONTEXT:
{conversation_history}

WRITING REQUIREMENTS:

**Language & Style:**
- Use formal clinical protocol language (similar to protocols on ClinicalTrials.gov)
- Write in third person
- Use precise statistical and regulatory terminology
- Be clear, concise, and unambiguous
- Follow FDA/EMA/ICH guidelines for protocol sections

**Structure:**
- Use clear section headings with numbering
- Present sample size calculation with assumptions clearly
- Define analysis populations before describing methods
- Separate primary, secondary, and exploratory analyses
- Include equations/formulas where appropriate

**Content Requirements:**
- State null and alternative hypotheses
- Specify Type I error rate (alpha) and power (1-beta)
- List all assumptions (effect size, variance, dropout rate)
- Justify sample size adequacy
- Define primary estimand and sensitivity analyses
- Describe missing data handling approach (e.g., multiple imputation)
- Address multiplicity if multiple primary endpoints or interim looks
- Specify software to be used (e.g., SAS, R)

**Citations:**
- Cite all FDA/EMA guidance documents referenced
- Reference ICH E9 (Statistical Principles) and E9(R1) (Estimands)
- Include relevant statistical methodology papers
- Follow standard citation format

**Regulatory Compliance:**
- Ensure alignment with ICH E9 and E9(R1)
- Address FDA guidance on adaptive designs (if applicable)
- Ensure methods match objectives and endpoints
- Pre-specify all analyses to avoid data-driven decisions

DELIVER:
1. `message`: Complete section ready for protocol (including any necessary formatting)
2. `references_list`: All citations in standard format (list of strings)
3. `follow_up_questions`: Empty list []

Do NOT include:
- Conversational language or explanations
- Alternative options or recommendations
- Introductory or concluding remarks

Write the section now.
"""
                
                # Import Agent for formal drafting
                from pydantic_ai import Agent
                
                SYS_PROMPT = "You are an expert clinical protocol writer specializing in FDA/EMA-compliant protocol sections. Write in formal, regulatory-appropriate language."
                
                # Create a temporary agent instance specifically for formal writing
                is_bedrock, bedrock_model = get_bedrock_model_config(ctx.deps.config.model_path)
                
                if is_bedrock:
                    formal_agent = Agent(
                        model=bedrock_model,
                        output_type=FormalSectionDraftResponse,
                        retries=2,
                        system_prompt=SYS_PROMPT
                    )
                else:
                    formal_agent = Agent(
                        model=ctx.deps.config.model_path,
                        output_type=FormalSectionDraftResponse,
                        retries=2,
                        system_prompt=SYS_PROMPT
                    )
                
                # Run the formal drafting agent
                result = await formal_agent.run(formal_prompt)
                
                logger.info("Successfully generated formal section")
                return result.output
                
            except Exception as e:
                logger.error(f"Failed to draft formal section: {e}", exc_info=True)
                # Return a graceful error response
                return FormalSectionDraftResponse(
                    message=f"Error generating formal section: {str(e)}",
                    references_list=[],
                    follow_up_questions=[]
                )
    
    async def generate_contextual_greeting(
        self,
        db_session: AsyncSession,
        deliverable_id: int,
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
            deliverable_id: Deliverable ID
            section_id: Section ID
            
        Returns:
            Dict with:
                - message: Context-aware greeting message
                - follow_up_questions: List of suggested questions
                - references_list: List of references used
        """
        from _agents._base import create_agent_with_config
        from my_trials._util.utils_knowledge_base import KnowledgeBaseService
        from my_trials._util.utils_conversation import get_trial_background, get_section_background
        
        logger.info(f"Generating contextual greeting for statistical_considerations")
        
        # Fetch background information
        trial_info = await get_trial_background(db_session, deliverable_id)
        section_info = await get_section_background(db_session, deliverable_id, section_id)
        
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
        kb_service = KnowledgeBaseService(db_session, deliverable_id=deliverable_id)
        agent, deps, _ = await create_agent_with_config(
            agent_instance=self,
            db_session=db_session,
            deliverable_id=deliverable_id,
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
            
            # Extract token count from usage
            output_token_count = None
            if hasattr(result, 'usage'):
                usage = result.usage()
                output_token_count = usage.output_tokens
            
            # Extract response from ConversationResponse
            if hasattr(result, 'output') and isinstance(result.output, ConversationResponse):
                return {
                    "message": result.output.message,
                    "follow_up_questions": result.output.follow_up_questions or [],
                    "references_list": result.output.references_list or [],
                    "token_count": output_token_count
                }
            elif hasattr(result, 'output') and isinstance(result.output, str):
                # Fallback if response is just a string
                return {
                    "message": result.output,
                    "follow_up_questions": [],
                    "references_list": [],
                    "token_count": output_token_count
                }
            else:
                greeting_text = str(result.output) if hasattr(result, 'output') else str(result)
                return {
                    "message": greeting_text,
                    "follow_up_questions": [],
                    "references_list": [],
                    "token_count": output_token_count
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