"""
Knowledge Base Agent - Handles literature searches and regulatory guidance
"""
import os
import logging
import aiohttp
from typing import Dict, List, Any, Optional
from pydantic_ai import RunContext, UsageLimits
from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from common.models.my_trials.knowledge_base_models  import (
    KnowledgeSearchResult,
    PerplexitySearchResultItem, 
    PerplexitySearchResult
)
from _agents._base import SectionAgentDeps, BaseSectionAgent

logger = logging.getLogger(__name__)


class KnowledgeBaseAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("knowledge_base", KnowledgeSearchResult)

    async def generate_contextual_greeting(
        self,
        db_session: AsyncSession,
        deliverable_id: int,
        section_id: int
    ) -> Dict[str, Any]:
        """
        Generate a context-aware greeting by analyzing trial and section background.
        
        This method:
        1. Fetches trial and section background information
        2. Creates agent instance with dependencies
        3. Uses agent to analyze context and suggest relevant research queries
        4. Returns greeting with context-aware follow-up questions
        
        Args:
            db_session: Database session
            deliverable_id: Deliverable ID
            section_id: Section ID
            
        Returns:
            Dict with:
                - message: Context-aware greeting message
                - follow_up_questions: List of suggested research queries tailored to the trial
                - references_list: List of references used
        """
        from _agents._base import create_agent_with_config
        from my_trials._util.utils_knowledge_base import KnowledgeBaseService
        from my_trials._util.utils_conversation import (
            get_trial_context_for_deliverable,
            get_deliverable_context,
            get_section_context
        )
        
        logger.info(f"Generating contextual greeting for knowledge_base")
        
        # Fetch background information at all hierarchy levels
        trial_info = await get_trial_context_for_deliverable(db_session, deliverable_id)
        deliverable_info = await get_deliverable_context(db_session, deliverable_id)
        section_info = await get_section_context(db_session, section_id)
        
        # Build context string
        context_parts = []
        
        if trial_info:
            context_parts.append("=== TRIAL BACKGROUND ===")
            if trial_info.get("title"):
                context_parts.append(f"Trial Title: {trial_info['title']}")
            if trial_info.get("conditions"):
                context_parts.append(f"Conditions: {', '.join(trial_info['conditions'])}")
        
        if deliverable_info:
            context_parts.append("\n=== DELIVERABLE CONTEXT ===")
            for ctx in deliverable_info:
                context_parts.append(f"\n[{ctx['type'].upper()}]")
                context_parts.append(ctx['content'])
        
        if section_info:
            context_parts.append("\n=== SECTION CONTEXT ===")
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
                usage_limits=UsageLimits(tool_calls_limit=0)  # No tool calls for greeting
            )
            
            # Extract token count from usage
            output_token_count = None
            if hasattr(result, 'usage'):
                usage = result.usage()
                output_token_count = usage.output_tokens
            
            # Extract response from KnowledgeSearchResult
            if hasattr(result, 'output') and isinstance(result.output, KnowledgeSearchResult):
                return {
                    "message": result.output.message,
                    "follow_up_questions": result.output.follow_up_questions or [],
                    "references_list": [],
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
            logger.error(f"Error generating contextual greeting: {e}", exc_info=True)
            # Fallback to simple greeting (no token count for fallback)
            return {
                "message": "Hello! I'm your Knowledge Base Specialist. I can help you find research evidence, regulatory guidance, and clinical trial precedents for your protocol. What would you like to research?",
                "follow_up_questions": [],
                "references_list": [],
                "token_count": None
            }
    
    def _build_greeting_prompt(self, background_context: Optional[str]) -> str:
        """Build the greeting generation prompt."""
        base_prompt = """You are a Knowledge Base Specialist helping with clinical trial protocol development.

Your role is to introduce yourself and suggest relevant research queries based on the trial context.

CRITICAL: Your response must be a KnowledgeSearchResult object with:
- query: "Initial greeting"
- source_type: "greeting"
- message: Your greeting message in markdown format
- follow_up_questions: List of 3-4 specific research questions the user could ask you

Your greeting message should:
1. Briefly introduce your capabilities (searching biomedical literature, regulatory guidance, trial precedents)
2. Acknowledge the trial context if available
3. Explain what kinds of research you can help with

Your follow_up_questions should be 3-4 SPECIFIC research queries tailored to THIS trial's needs that the user could ask you.

"""
        
        if background_context:
            base_prompt += f"""
Here is the trial and section background:

{background_context}

Based on this context, generate follow_up_questions with SPECIFIC research queries that would be valuable for this particular trial. For example:
- If it's a diabetes trial, suggest: "Could you search for FDA guidance on cardiovascular endpoints in Type 2 diabetes trials?"
- If it's Phase 2, suggest: "Can you find dose escalation strategies used in similar Phase 2 programs?"
- If specific interventions are mentioned, suggest searches about those interventions

Make your follow-up questions actionable, specific, and directly relevant to the trial context.
Each question should be answerable with a single focused Perplexity search.
"""
        else:
            base_prompt += """
No background context is available yet. Provide follow_up_questions with general but useful research queries that could help get started with protocol development.
Examples:
- "Could you search for ICH E6 GCP guidance on clinical trial design?"
- "Can you find FDA guidance on selecting clinical trial endpoints?"
- "What does the literature say about common protocol deviations and how to prevent them?"
"""
        
        base_prompt += """

Keep your greeting message brief and welcoming (2-3 sentences).
Focus the detail in your follow_up_questions list - these should be clear, specific, and actionable."""
        
        return base_prompt

    
    async def register_tools(self):
        """Register section-specific tools for knowledge base searches with retry support"""
        
        @self.agent_instance.tool(retries=1)  # Allow 1 retry on tool failure (2 attempts total per call)
        async def search_biomedical_literature(
            ctx: RunContext[SectionAgentDeps],
            query: str = Field(description="Precise search query targeting specific clinical trial aspects: disease/indication, intervention/drug, endpoints, study phase, regulatory guidance, or safety data. Examples: 'Type 2 diabetes GLP-1 agonist primary endpoints FDA guidance', 'Oncology immunotherapy dose escalation phase 1 trials'"),
        ) -> PerplexitySearchResult:
            """
            Search biomedical literature and regulatory databases using Perplexity AI academic search.
            
            This tool searches across:
            - PubMed (peer-reviewed biomedical literature)
            - ClinicalTrials.gov (past and ongoing clinical trials)
            - FDA/EMA regulatory databases (guidance documents)
            - Scientific journals (Nature, NEJM, JAMA, etc.)
            - Semantic Scholar (AI-powered academic search)
            
            Args:
                ctx: Runtime context with dependencies
                query: Focused search query with key clinical concepts (disease, intervention, 
                       endpoints, population, phase, regulatory context)
            
            Returns:
                PerplexitySearchResult containing:
                - summary: Markdown-formatted synthesis of findings
                - results: List of sources with titles, URLs, dates, and relevance notes
            
            Example queries:
            - "Primary endpoints diabetes mellitus clinical trials FDA guidance HbA1c"
            - "Oncology immunotherapy dose escalation maximum tolerated dose phase 1"
            - "Rare disease pediatric trial design FDA guidance patient-reported outcomes"
            """
            
            url = "https://api.perplexity.ai/chat/completions"
            headers = {
                "accept": "application/json",
                "authorization": f"Bearer {os.environ['PERPLEXITY_API_KEY']}",
            }
            prompt = f"""You are an academic research assistant specializing in clinical trial protocol development.

**Search Query**: {query}

**Your Task**: Find and synthesize high-quality, peer-reviewed research and regulatory guidance relevant to this clinical trial query.

**Search Sources** (prioritize in this order):
1. Regulatory databases: FDA, EMA guidance documents
2. Clinical trial registries: ClinicalTrials.gov (NCT identifiers)
3. Peer-reviewed journals: PubMed, Nature, NEJM, JAMA, Lancet
4. Academic databases: Semantic Scholar, scientific publications

**Focus Areas**:
- Past/ongoing clinical trials with similar disease, intervention, or design
- Efficacy and safety data for target interventions
- Regulatory guidelines and requirements (FDA, EMA, ICH)
- Endpoint selection and validation precedents
- Study design methodologies and best practices
- Evidence gaps or unanswered questions

**Output Format**:
Provide a concise, evidence-focused synthesis in markdown format:

1. **Summary** (2-3 paragraphs):
   - Key findings relevant to the query
   - Regulatory precedents and guidance
   - Trial examples with outcomes

2. **Critical Insights** (bullet points):
   - Most relevant precedents for protocol design
   - Regulatory requirements or recommendations
   - Safety/efficacy considerations

3. **Evidence Quality Note**:
   - Brief assessment of source reliability
   - Any limitations or gaps in available evidence

**Requirements**:
- Use only recent, high-quality sources (prefer last 5 years)
- Include specific citations (NCT numbers, FDA guidance names, journal references)
- Do NOT fabricate citations or studies
- Acknowledge when evidence is limited or unavailable
- Focus on actionable insights for protocol development

Be concise, evidence-based, and cite all sources inline with their URLs when available.
"""
            payload = {
                "model": "sonar-pro",
                "messages": [
                    {"role": "user", "content": prompt}
                ],
                "stream": False,
                "search_mode": "academic",
                "web_search_options": {"search_context_size": "low"},
            }
            # Make the API call
            async with aiohttp.ClientSession() as session:
                async with session.post(url, headers=headers, json=payload) as response:
                    if response.status != 200:
                        raise Exception(f"Perplexity API error: {response.status} - {await response.text()}")
                    data = await response.json()
            
            # Parse the response to create KnowledgeSearchResult
            results = []
            for item in data.get('search_results', []):
                result_item = PerplexitySearchResultItem(
                    title=item.get("title", ""),
                    url=item.get("url", ""),
                    date=item.get("date", None),
                    summary=item.get("snippet", None)
                )
                results.append(result_item)
            
            # Create PerplexitySearchResult object (not JSON)
            perplexity_result = PerplexitySearchResult(
                results=results,
                summary=data.get('choices', [{}])[0].get('message', {}).get('content', ''),
            )

            return perplexity_result
