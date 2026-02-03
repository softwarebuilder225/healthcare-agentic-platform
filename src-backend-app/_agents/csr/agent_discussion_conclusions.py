"""
Discussion and Conclusions Agent - Creates discussion and conclusions section for Clinical Study Report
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


class DiscussionConclusionsAgent(BaseSectionAgent):
    
    def __init__(self):
        super().__init__("csr_discussion_conclusions", ConversationResponse)
    
    def _register_dynamic_instructions(self):
        """Provide conversation state metadata to support phase-based behavior"""
        
        super()._register_dynamic_instructions()
        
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
            query: str = Field(description="Search query for discussion/conclusion guidance, benefit-risk assessment, or ICH E3 requirements"),
            max_results: int = Field(default=3, ge=1, le=5, description="Number of results (1-5)")
        ) -> List[Dict[str, Any]]:
            """
            Search knowledge base for evidence-based recommendations.
            
            ⚠️ USAGE LIMIT: Maximum 2 calls per conversation turn.
            
            Use when user asks about:
            - Discussion and conclusion structure
            - Benefit-risk assessment frameworks
            - ICH E3 guidance on discussion sections
            - Interpretation of study findings
            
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
            Generate formal, ICH E3-compliant CSR Discussion and Conclusions section text.
            
            ⚠️ CRITICAL: This tool should ONLY be called when:
            1. User explicitly asks to draft/write the final section
            2. You have gathered sufficient information about study findings and interpretations
            
            This tool produces FORMAL CSR LANGUAGE suitable for regulatory submission.
            """
            try:
                logger.info("Drafting formal CSR Discussion and Conclusions section")
                
                conversation_history = ctx.deps.conversation_history or ""
                
                formal_prompt = f"""
You are now writing the FORMAL Discussion and Conclusions section for a Clinical Study Report (CSR).

Based on the conversation history below, create a complete, ICH E3-compliant section that includes:

1. **EFFICACY DISCUSSION**: Interpretation of efficacy findings, comparison with literature
2. **SAFETY DISCUSSION**: Interpretation of safety findings, benefit-risk assessment
3. **STUDY LIMITATIONS**: Acknowledgment of limitations and potential biases
4. **CLINICAL RELEVANCE**: Discussion of clinical significance and implications
5. **CONCLUSIONS**: Overall conclusions regarding objectives and hypotheses
6. **FUTURE DIRECTIONS** (if applicable): Implications for future development

CONVERSATION CONTEXT:
{conversation_history}

WRITING REQUIREMENTS:

**Language & Style:**
- Use formal CSR language per ICH E3 guidelines
- Write in past tense (discussing completed study)
- Be objective and balanced
- Acknowledge both positive and negative findings
- Follow regulatory standards for discussion sections

**Content Requirements:**
- Interpret findings in context of study objectives
- Compare results with existing literature and prior studies
- Discuss clinical relevance and statistical significance
- Provide balanced benefit-risk assessment
- Address study limitations honestly
- Draw clear, evidence-based conclusions
- Avoid overstating findings or claims

DELIVER:
1. `message`: Complete discussion and conclusions section ready for CSR
2. `references_list`: All citations in standard format
3. `follow_up_questions`: Empty list []

Write the section now.
"""
                
                from pydantic_ai import Agent
                
                SYS_PROMPT = "You are an expert CSR writer specializing in ICH E3-compliant Clinical Study Reports. Write in formal, regulatory-appropriate language."
                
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
        
        logger.info(f"Generating contextual greeting for csr_discussion_conclusions")
        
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
        
        base_instruction = """You are starting a new conversation to help develop the Discussion and Conclusions section of a Clinical Study Report (CSR).

Your task is to:
1. Review the trial background and section information provided below
2. Provide a warm, professional greeting
3. Briefly acknowledge the study findings context (in 1-2 sentences)
4. Share your initial observations about crafting discussion and conclusions
5. Suggest 2-3 intelligent questions the USER could ask YOU

Example follow-up question suggestions:
- "You might want to ask me: 'Could you help structure a balanced benefit-risk assessment?'"
- "You could also explore: 'Can you explain how to address study limitations appropriately?'"

Remember: Empower the user by showing them what they don't know they should be asking."""

        if background_context:
            return f"""{base_instruction}

{background_context}

Generate your initial greeting now:"""
        else:
            return f"""{base_instruction}

NOTE: No background information was provided. Give a general greeting about CSR discussion and conclusions development.

Generate your initial greeting now:"""
