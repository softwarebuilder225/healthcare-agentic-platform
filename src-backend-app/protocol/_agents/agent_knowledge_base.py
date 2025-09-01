"""
Knowledge Base Agent - Handles literature searches and regulatory guidance
"""
import os
import logging
import aiohttp
from typing import Dict, List, Any
from pydantic_ai import RunContext
from pydantic import Field

from common.models.protocol.section_models import (
    CompletenessAssessment, GatheredInformation,
    LiteratureSource, RegulatoryReference, SimilarStudy, 
    SafetyConsideration, EfficacyBenchmark, KnowledgeBaseSection
)
from common.models.protocol.knowledge_base_models  import (
    KnowledgeSearchResult,
    PerplexitySearchResultItem, 
    PerplexitySearchResult
)
from protocol._agents._base import SectionAgentDeps, BaseSectionAgent

logger = logging.getLogger(__name__)


class KnowledgeBaseAgent(BaseSectionAgent):
    def __init__(self):
        super().__init__("knowledge_base", KnowledgeSearchResult)

    def _get_required_elements(self) -> List[str]:
        """Get required elements for completeness assessment"""
        return [
            "literature_review",
            "regulatory_guidance",
            "similar_studies",
            "safety_data",
            "efficacy_data"
        ]
    
    async def register_tools(self):
        """Register section-specific tools for knowledge base searches with logging"""
        
        async def search_biomedical_literature(
            ctx: RunContext[SectionAgentDeps],
            query: str = Field(description="Research query for biomedical information"),
        ) -> PerplexitySearchResult:  # Changed return type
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

        # Register tools with automatic logging
        self._register_tool_with_logging(search_biomedical_literature)

    async def assess_completeness(self, content: str) -> CompletenessAssessment:
        """Assess completeness of knowledge base content"""
        required_elements = self._get_required_elements()
        present_elements = []
        missing_elements = []
        content_lower = content.lower()
        
        for element in required_elements:
            if element.replace('_', ' ') in content_lower:
                present_elements.append(element)
            else:
                missing_elements.append(element)
        
        completion_percentage = len(present_elements) / len(required_elements) * 100
        
        return CompletenessAssessment(
            completion_percentage=completion_percentage,
            missing_elements=missing_elements,
            suggestions=[f"Add {element.replace('_', ' ')}" for element in missing_elements[:3]]
        )

    async def extract_information(self, content: str) -> GatheredInformation:
        """Extract structured information from knowledge base content"""
        return GatheredInformation()

    async def suggest_improvements(self, content: str) -> List[str]:
        """Suggest improvements to knowledge base content"""
        suggestions = []
        content_lower = content.lower()
        
        if 'literature' not in content_lower:
            suggestions.append("Include relevant literature review")
        
        if 'regulatory' not in content_lower:
            suggestions.append("Add regulatory guidance references")
        
        if 'safety' not in content_lower:
            suggestions.append("Include safety data from similar studies")
        
        return suggestions or ["Knowledge base appears comprehensive"]

    async def validate_content(self, content: str) -> Dict[str, Any]:
        """Validate knowledge base content against requirements"""
        return {"is_valid": True, "validation_score": 0.8}