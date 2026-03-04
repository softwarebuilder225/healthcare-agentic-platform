"""
Knowledge Base Agent - Handles literature searches and regulatory guidance
"""
import os
import logging
import inspect
import aiohttp
from pathlib import Path
from typing import List
from pydantic_ai import RunContext
from pydantic import Field

from common.models.my_trials.kb_research_agent_models import (
    PerplexitySearchResultItem,
    PerplexitySearchResult,
)
from _agents._base import SectionAgentDeps, BaseSectionAgent

logger = logging.getLogger(__name__)


class KBResearchAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("kb_research_agent", str)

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

            # Load search prompt template from file
            prompts_dir = Path(inspect.getfile(self.__class__)).parent / "_prompts"
            prompt_file = prompts_dir / "kb_research_agent_search.txt"
            with open(prompt_file, 'r', encoding='utf-8') as f:
                prompt = f.read().strip().replace("{query}", query)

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
            
            # Create PerplexitySearchResult object
            perplexity_result = PerplexitySearchResult(
                results=results,
                summary=data.get('choices', [{}])[0].get('message', {}).get('content', ''),
            )

            # Persist results to kb_research_agent_results so they appear in the KB UI
            if ctx.deps.conversation_id:
                await ctx.deps.knowledge_base_service.save_agent_results(
                    [perplexity_result],
                    ctx.deps.conversation_id,
                )

            return perplexity_result
