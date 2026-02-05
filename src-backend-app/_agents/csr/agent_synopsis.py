"""
Synopsis Agent - Creates synopsis for Clinical Study Report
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


class SynopsisAgent(BaseSectionAgent):
    
    def __init__(self):
        super().__init__("csr_synopsis", ConversationResponse)
    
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
        
        @self.agent_instance.tool(retries=1)
        async def get_knowledge_context(
            ctx: RunContext[SectionAgentDeps],
            query: str = Field(description="Search query for CSR synopsis guidance, regulatory requirements, or precedent examples"),
            max_results: int = Field(default=3, ge=1, le=5, description="Number of results (1-5)")
        ) -> List[Dict[str, Any]]:
            """
            Search knowledge base for evidence-based recommendations.
            
            ⚠️ USAGE LIMIT: Maximum 2 calls per conversation turn.
            Plan your searches strategically - you can make up to 2 separate searches if needed.
            
            Use when user asks about:
            - Regulatory guidance (FDA, EMA, ICH E3)
            - Examples of CSR synopses from similar trials
            - Synopsis structure and content requirements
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
        
        @self.agent_instance.tool(retries=1)
        async def draft_formal_section(
            ctx: RunContext[SectionAgentDeps]
        ) -> FormalSectionDraftResponse:
            """
            Generate formal, ICH E3-compliant CSR Synopsis section text.
            
            ⚠️ CRITICAL: This tool should ONLY be called when:
            1. User explicitly asks to draft/write the final section
            2. You have gathered sufficient information through the conversation
            3. You understand the study design, results, and key findings
            
            This tool produces FORMAL CSR LANGUAGE suitable for regulatory submission.
            
            WHEN TO USE:
            - User says: "Draft the final section", "Write the synopsis", 
              "Can you now create the formal section?", etc.
            
            OUTPUT FORMAT:
            The tool will generate:
            1. Formal section text written in CSR style
            2. All references cited in the section
            
            NO FOLLOW-UP QUESTIONS: This tool returns final deliverable text only.
            """
            try:
                logger.info("Drafting formal CSR Synopsis section")
                
                conversation_history = ctx.deps.conversation_history or ""
                
                formal_prompt = f"""
You are now writing the FORMAL Synopsis section for a Clinical Study Report (CSR).

Based on the conversation history below, create a complete, ICH E3-compliant synopsis that includes:

1. **STUDY IDENTIFICATION**: Protocol number, title, phase, therapeutic area
2. **OBJECTIVES**: Primary and secondary objectives
3. **METHODOLOGY**: Study design, patient population, interventions, endpoints
4. **RESULTS**: Key efficacy and safety findings
5. **CONCLUSIONS**: Main conclusions and implications

CONVERSATION CONTEXT:
{conversation_history}

WRITING REQUIREMENTS:

**Language & Style:**
- Use formal CSR language per ICH E3 guidelines
- Write in past tense (study has been completed)
- Use precise medical and statistical terminology
- Be clear, concise, and factual
- Follow regulatory standards for CSR sections

**Structure:**
- Present information in logical sequence
- Use clear headings and sub-sections
- Maintain consistency throughout
- Keep synopsis concise (typically 2-5 pages)

**Content Requirements:**
- State objectives clearly
- Describe methodology comprehensively but concisely
- Present key results with statistics
- Provide balanced conclusions
- Cite relevant regulatory guidance

DELIVER:
1. `message`: Complete synopsis ready for CSR
2. `references_list`: All citations in standard format
3. `follow_up_questions`: Empty list []

Do NOT include conversational language or explanations.

Write the section now.
"""
                
                from pydantic_ai import Agent
                
                SYS_PROMPT = "You are an expert CSR writer specializing in ICH E3-compliant Clinical Study Reports. Write in formal, regulatory-appropriate language."
                
                # Create a temporary agent instance specifically for formal writing
                # Use the common utility function to check for bedrock model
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
                
                result = await formal_agent.run(formal_prompt)
                
                logger.info("Successfully generated formal section")
                return result.output
                
            except Exception as e:
                logger.error(f"Failed to draft formal section: {e}", exc_info=True)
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
        """Generate a context-aware initial greeting"""
        from _agents._base import create_agent_with_config
        from my_trials._util.utils_knowledge_base import KnowledgeBaseService
        from my_trials._util.utils_conversation import get_trial_background, get_section_background
        
        logger.info(f"Generating contextual greeting for csr_synopsis")
        
        trial_info = await get_trial_background(db_session, deliverable_id)
        section_info = await get_section_background(db_session, deliverable_id, section_id)
        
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
        
        kb_service = KnowledgeBaseService(db_session, deliverable_id=deliverable_id)
        agent, deps, _ = await create_agent_with_config(
            agent_instance=self,
            db_session=db_session,
            deliverable_id=deliverable_id,
            section_id=section_id,
            conversation_id=None,
            knowledge_base_service=kb_service
        )
        
        prompt = self._build_greeting_prompt(background_context)
        
        try:
            result = await agent.run(
                prompt,
                deps=deps,
                usage_limits=UsageLimits(tool_calls_limit=2)
            )
            
            output_token_count = None
            if hasattr(result, 'usage'):
                usage = result.usage()
                output_token_count = usage.output_tokens
            
            if hasattr(result, 'output') and isinstance(result.output, ConversationResponse):
                return {
                    "message": result.output.message,
                    "follow_up_questions": result.output.follow_up_questions or [],
                    "references_list": result.output.references_list or [],
                    "token_count": output_token_count
                }
            elif hasattr(result, 'output') and isinstance(result.output, str):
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
        """Build the prompt for generating a contextual greeting"""
        
        base_instruction = """You are starting a new conversation to help develop the Synopsis section of a Clinical Study Report (CSR).

Your task is to:
1. Review the trial background and section information provided below
2. Provide a warm, professional greeting
3. Briefly acknowledge key aspects of the completed study (in 1-2 sentences)
4. Share your initial observations about creating an effective CSR synopsis
    - Base observations on ICH E3 guidelines and regulatory best practices
    - Focus on completeness, accuracy, and regulatory compliance
5. Suggest 2-3 intelligent questions the USER could ask YOU to deepen their understanding
    - Format as: "You might want to ask me: 'Could you...?' or 'Can you explain...?'"

Keep your response conversational. Show expertise through insightful observations while being helpful and approachable.

Example follow-up question suggestions:
- "You might want to ask me: 'Could you show me how similar trials structured their synopsis sections?'"
- "You could also explore: 'Can you explain the key elements required in a CSR synopsis per ICH E3?'"

Remember: Empower the user by showing them what they don't know they should be asking."""

        if background_context:
            return f"""{base_instruction}

{background_context}

Generate your initial greeting now:"""
        else:
            return f"""{base_instruction}

NOTE: No background information was provided. Give a general greeting, ask the user to share information about their study, and suggest they could ask you about CSR synopsis requirements.

Generate your initial greeting now:"""
