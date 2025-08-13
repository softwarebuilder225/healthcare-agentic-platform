import os
from typing import  Optional
import aiohttp
from pydantic_ai import Agent, RunContext
from pydantic_ai.models.openai import OpenAIModel
from common.utils.util_general                      import get_ssm_parameter_value
from common.models.protocol.knowledge_base_models   import (
    KnowledgeBaseDeps, KnowledgeSearchResult, PerplexitySearchResultItem, PerplexitySearchResult)
from protocol._agents._base import SectionAgentDeps
from protocol.knowledge_base.kb_helper_func import KnowledgeBaseHelper
import time 
import logging

logger = logging.getLogger(__name__)


# Global variable to hold the agent (lazy initialization)
_knowledge_agent: Optional[Agent] = None

def get_knowledge_agent() -> Agent:
    """Get or create the knowledge agent with lazy initialization"""
    global _knowledge_agent
    os.environ["PERPLEXITY_API_KEY"] = get_ssm_parameter_value(f'/kitsa/{os.environ["STAGE"]}/perplexity/api_key')
    os.environ["OPENAI_API_KEY"] = get_ssm_parameter_value(f'/kitsa/{os.environ["STAGE"]}/openai/api_key')
    if _knowledge_agent is None:
        _knowledge_agent = Agent(
            model=OpenAIModel(
                model_name="gpt-4o",
            ),
            output_type=KnowledgeSearchResult,
            system_prompt="""
            You are a specialized research agent for clinical trial protocols.
            Your role is to gather comprehensive, relevant information about molecules and diseases
            to support protocol development.
            
            For each research request:
            1. Search multiple authoritative sources
            2. Prioritize recent, high-quality evidence
            3. Focus on clinical trial data, safety information, and regulatory guidance
            4. Summarize key findings with relevance scores
            5. Identify gaps in available information
            6. List all the results fetched from each requests and with a relevance score having key 'relevance_score' in the result.
            7. Provide a beif summary of the findings in the 'summary' field in Markdown format.

            Always prioritize regulatory sources (FDA, EMA) and peer-reviewed literature.
            """
        )
        register_knowledge_agent_tools(_knowledge_agent)
    
    return _knowledge_agent


# Tool registration function
def register_knowledge_agent_tools(knowledge_agent: Agent):
    """Register tools with the knowledge agent"""
    
    
    @knowledge_agent.tool(retries=2)
    async def perplexity_search(
        ctx: RunContext[SectionAgentDeps],
        query: str,
    ) -> KnowledgeSearchResult:  # Changed return type
        """Search Perplexity AI for relevant information"""
        
        url = "https://api.perplexity.ai/chat/completions"
        headers = {
            "accept": "application/json",
            "authorization": f"Bearer {os.environ['PERPLEXITY_API_KEY']}",
        }
        prompt = f"""You are a domain-specialized biomedical research assistant helping design clinical trial protocols.

                Your current task is to find and summarize **high-quality, peer-reviewed, and regulatory sources** related to the following clinical trial request:

                **Target Context**: {query}

                Please perform the following:

                1. Search trusted online sources including:
                - PubMed, ClinicalTrials.gov, Semantic Scholar
                - Regulatory sites like FDA, EMA
                - Trusted scientific news or summaries (e.g., Nature, NEJM, Perplexity results)

                2. Focus on retrieving:
                - Past or ongoing **clinical trials** involving similar disease, molecule, or intervention
                - **Efficacy and safety** data of the target or related interventions
                - **Guidelines or regulatory advisories** (e.g., FDA, EMA)
                - Gaps or unanswered questions in previous studies

                3. Summarize the findings into:
                - 🔹 **Key Insights**: Bullet-point summary of what was found
                - 🔹 **Supporting Resources**: Source name and link
                - 🔹 **Date**: Publication year or trial status
                - 🔹 **Relevance**: How this helps protocol design (eligibility, endpoints, dose, etc.)

                4. Conclude with:
                - ✅ A short paragraph on how these findings can guide the trial protocol
                - ⚠️ Any gaps or unclear areas where more data is needed

                Be concise, evidence-focused, and use only recent or high-quality sources. Do **not fabricate** citations.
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
        logger.info(f"POST {url} {response.status}")

        # Parse the response to create KnowledgeSearchResult
        results = []
        for item in data.get('search_results', []):
            result_item = PerplexitySearchResultItem(
                title=item.get("title", ""),
                url=item.get("url", ""),
                date=item.get("date", ""),
            )
            results.append(result_item)
        
        # Create PerplexitySearchResult object (not JSON)
        perplexity_result = PerplexitySearchResult(
            results=results,
            summary=data.get('choices', [{}])[0].get('message', {}).get('content', ''),
        )
        
        # Return KnowledgeSearchResult object (not JSON)
        return KnowledgeSearchResult(
            query=query,
            source_type="perplexity",
            total_results_found=len(results),
            perplexity_results=[perplexity_result],
            summary=perplexity_result.summary
        )


class KnowledgeBaseAgent():
    def __init__(self):
 
        self._original_agent = get_knowledge_agent()
        self._enhanced_agent = None
        
    def _create_enhanced_agent(self):
        """
        Create an enhanced version of the agent with database storage.

        """
        if self._enhanced_agent is None:
            # Get a fresh copy of the original agent
            agent = get_knowledge_agent()
            
            # Store the original run method
            original_run = agent.run
            
            # Create our enhanced run method
            async def enhanced_run(query: str, *, deps: SectionAgentDeps = None, **kwargs):
                """
                Enhanced run method that adds database storage.
                
                """
                # Performance tracking (timing the operation)
                start = time.time()
                
                # Call the original run method
                response = await original_run(query, deps=deps, **kwargs)
                
                # Add our custom behavior (database storage)
                execution_time = time.time() - start
                kbh = KnowledgeBaseHelper(deps.db_session, deps)
                await kbh.populate_knowledge_base(query, response.output, execution_time)
                
                return response
            
            # Replace the agent's run method with our enhanced version
            agent.run = enhanced_run
            self._enhanced_agent = agent
            
        return self._enhanced_agent

    async def run(self, query: str, deps: SectionAgentDeps) -> KnowledgeSearchResult:
        """
        Your custom run method - delegates to the enhanced agent.

        """
        enhanced_agent = self._create_enhanced_agent()
        return await enhanced_agent.run(query, deps=deps)

    @property
    def section_agent(self) -> Agent:
        """
        Returns an agent that automatically stores results in the database.
        
        """
        return self._create_enhanced_agent()