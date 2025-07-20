"""
Knowledge Base Agent for Research and Information Gathering
"""
import asyncio
from typing import List, Dict, Any, Optional
from pydantic_ai import Agent, RunContext
from pydantic import BaseModel
from sqlalchemy import select
import aiohttp
import json
from datetime import datetime
import re

from common.db.dependencies import DBSession

# Dependencies for knowledge base agent
class KnowledgeBaseDeps(BaseModel):
    model_config = {"arbitrary_types_allowed": True}
    
    db_session: DBSession
    pubmed_api_key: Optional[str] = None
    clinical_trials_api_key: Optional[str] = None

# Tool response models
class PubMedResult(BaseModel):
    pmid: str
    title: str
    abstract: str
    authors: List[str]
    journal: str
    publication_date: str
    doi: Optional[str] = None
    relevance_score: int

class ClinicalTrialsResult(BaseModel):
    nct_id: str
    title: str
    status: str
    phase: str
    condition: str
    intervention: str
    sponsor: str
    completion_date: Optional[str] = None
    enrollment: Optional[int] = None

class FDAGuidanceResult(BaseModel):
    title: str
    url: str
    document_type: str
    therapeutic_area: str
    summary: str
    publication_date: str

class KnowledgeSearchResult(BaseModel):
    query: str
    source_type: str
    results_found: int
    results: List[Dict[str, Any]]
    search_time_ms: int

# Global variable to hold the agent (lazy initialization)
_knowledge_agent: Optional[Agent] = None

def get_knowledge_agent() -> Agent:
    """Get or create the knowledge agent with lazy initialization"""
    global _knowledge_agent
    
    if _knowledge_agent is None:
        _knowledge_agent = Agent(
            model="gpt-4",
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
            
            Always prioritize regulatory sources (FDA, EMA) and peer-reviewed literature.
            """
        )
        register_knowledge_agent_tools(_knowledge_agent)
    
    return _knowledge_agent

# Helper functions for the agent tools
def _format_pubmed_query(query: str) -> str:
    """Format query for optimal PubMed search"""
    # Add filters for clinical trials, recent publications, English language
    formatted = f"({query}) AND (clinical trial[pt] OR randomized controlled trial[pt]) AND english[la] AND last 5 years[dp]"
    return formatted

def _parse_pubmed_xml(xml_data: str, original_query: str) -> List[PubMedResult]:
    """Parse PubMed XML response and extract relevant information"""
    # This is a simplified parser - in practice you'd use xml.etree.ElementTree
    # or a more robust XML parsing library
    
    results = []
    # Mock parsing - replace with actual XML parsing
    sample_result = PubMedResult(
        pmid="12345678",
        title="Sample clinical trial title",
        abstract="Sample abstract text...",
        authors=["Author A", "Author B"],
        journal="Sample Journal",
        publication_date="2024-01-01",
        doi="10.1000/sample",
        relevance_score=8
    )
    results.append(sample_result)
    
    return results

async def _save_knowledge_items(
    db_session: DBSession,
    results: List[Any],
    source_type: str,
    query: str
):
    """Save knowledge items to database"""
    # This would be implemented with proper database operations
    # For now, we'll skip the actual database save
    pass

# Tool registration function
def register_knowledge_agent_tools(knowledge_agent: Agent):
    """Register tools with the knowledge agent"""
    
    @knowledge_agent.tool
    async def search_pubmed(
        ctx: RunContext[KnowledgeBaseDeps], 
        query: str,
        max_results: int = 20
    ) -> List[PubMedResult]:
        """Search PubMed for relevant scientific literature"""
        
        # Format query for PubMed API
        formatted_query = _format_pubmed_query(query)
        
        async with aiohttp.ClientSession() as session:
            # First, search for PMIDs
            search_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
            search_params = {
                "db": "pubmed",
                "term": formatted_query,
                "retmax": max_results,
                "retmode": "json",
                "sort": "relevance",
                "field": "title/abstract"
            }
            
            async with session.get(search_url, params=search_params) as response:
                search_data = await response.json()
                pmids = search_data.get("esearchresult", {}).get("idlist", [])
            
            if not pmids:
                return []
            
            # Fetch detailed information for each PMID
            fetch_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
            fetch_params = {
                "db": "pubmed",
                "id": ",".join(pmids),
                "retmode": "xml"
            }
            
            async with session.get(fetch_url, params=fetch_params) as response:
                xml_data = await response.text()
                
            # Parse XML and extract relevant information
            results = _parse_pubmed_xml(xml_data, query)
            
            # Save to knowledge base
            await _save_knowledge_items(
                ctx.deps.db_session,
                results,
                "pubmed",
                query
            )
            
            return results
    
    @knowledge_agent.tool
    async def search_clinicaltrials_gov(
        ctx: RunContext[KnowledgeBaseDeps],
        condition: str,
        intervention: str = None,
        max_results: int = 15
    ) -> List[ClinicalTrialsResult]:
        """Search ClinicalTrials.gov for relevant studies"""
        
        async with aiohttp.ClientSession() as session:
            base_url = "https://clinicaltrials.gov/api/query/study_fields"
            
            # Build query
            query_parts = [f"AREA[Condition]{condition}"]
            if intervention:
                query_parts.append(f"AREA[Intervention]{intervention}")
            
            params = {
                "expr": " AND ".join(query_parts),
                "fields": [
                    "NCTId", "BriefTitle", "OverallStatus", "Phase", 
                    "Condition", "InterventionName", "LeadSponsorName",
                    "CompletionDate", "EnrollmentCount"
                ],
                "max_rnk": max_results,
                "fmt": "json"
            }
            
            async with session.get(base_url, params=params) as response:
                data = await response.json()
                
            results = []
            studies = data.get("StudyFieldsResponse", {}).get("StudyFields", [])
            
            for study in studies:
                result = ClinicalTrialsResult(
                    nct_id=study.get("NCTId", [""])[0],
                    title=study.get("BriefTitle", [""])[0],
                    status=study.get("OverallStatus", [""])[0],
                    phase=study.get("Phase", [""])[0],
                    condition=study.get("Condition", [""])[0],
                    intervention=study.get("InterventionName", [""])[0],
                    sponsor=study.get("LeadSponsorName", [""])[0],
                    completion_date=study.get("CompletionDate", [None])[0],
                    enrollment=int(study.get("EnrollmentCount", [0])[0]) if study.get("EnrollmentCount", [0])[0] else None
                )
                results.append(result)
            
            # Save to knowledge base
            await _save_knowledge_items(
                ctx.deps.db_session,
                results,
                "clinicaltrials_gov",
                f"{condition} {intervention or ''}"
            )
            
            return results
    
    @knowledge_agent.tool
    async def search_fda_guidance(
        ctx: RunContext[KnowledgeBaseDeps],
        therapeutic_area: str,
        document_type: str = "guidance"
    ) -> List[FDAGuidanceResult]:
        """Search FDA guidance documents"""
        
        # FDA doesn't have a public API, so we'll simulate web scraping
        # In practice, you'd integrate with FDA's guidance database or use web scraping
        
        search_terms = [therapeutic_area, document_type]
        
        # Mock FDA guidance results - replace with actual FDA API/scraping
        mock_results = [
            FDAGuidanceResult(
                title=f"Clinical Trial Endpoints for {therapeutic_area}",
                url=f"https://www.fda.gov/guidance/{therapeutic_area.lower()}",
                document_type="Draft Guidance",
                therapeutic_area=therapeutic_area,
                summary=f"FDA guidance on clinical trial design for {therapeutic_area}",
                publication_date="2024-01-15"
            )
        ]
        
        # Save to knowledge base
        await _save_knowledge_items(
            ctx.deps.db_session,
            mock_results,
            "fda_guidance",
            f"{therapeutic_area} {document_type}"
        )
        
        return mock_results
    
    @knowledge_agent.tool
    async def analyze_safety_profile(
        ctx: RunContext[KnowledgeBaseDeps],
        molecule_name: str
    ) -> Dict[str, Any]:
        """Analyze safety profile of a molecule from available literature"""
        
        # Get the search_pubmed tool function and call it
        safety_query = f"{molecule_name} AND (safety OR adverse events OR toxicity OR side effects)"
        
        # Use the agent's search_pubmed tool
        pubmed_results = []  # Would call search_pubmed here
        
        # Extract and summarize safety information
        safety_analysis = {
            "molecule": molecule_name,
            "common_adverse_events": [],
            "serious_adverse_events": [],
            "contraindications": [],
            "drug_interactions": [],
            "dosing_considerations": [],
            "monitoring_requirements": [],
            "evidence_quality": "moderate",  # Would be determined by analysis
            "last_updated": datetime.now().isoformat()
        }
        
        # In practice, you'd use NLP to extract this information from abstracts
        # For now, we'll provide a structured placeholder
        
        return safety_analysis
    
    @knowledge_agent.tool
    async def research_disease_background(
        ctx: RunContext[KnowledgeBaseDeps],
        indication: str
    ) -> Dict[str, Any]:
        """Research comprehensive background information about a disease"""
        
        # Would search multiple sources here
        background_info = {
            "indication": indication,
            "epidemiology": {
                "prevalence": "Data from literature search",
                "incidence": "Data from literature search",
                "demographics": []
            },
            "pathophysiology": {
                "disease_mechanism": "Summary from literature",
                "biomarkers": [],
                "diagnostic_criteria": []
            },
            "current_treatments": {
                "standard_of_care": [],
                "emerging_therapies": [],
                "unmet_medical_needs": []
            },
            "clinical_trial_landscape": {
                "active_trials": 0,
                "completed_trials": [],
                "trial_phases_distribution": {}
            },
            "regulatory_considerations": []
        }
        
        return background_info

class KnowledgeBaseAgent:
    def __init__(self):
        self._agent = None
    
    @property
    def agent(self) -> Agent:
        """Get the knowledge agent, creating it if necessary"""
        if self._agent is None:
            self._agent = get_knowledge_agent()
        return self._agent

# Main Knowledge Base Service
class KnowledgeBaseService:
    def __init__(self, db_session: DBSession):
        self.db_session = db_session
        self.agent = KnowledgeBaseAgent()
    
    async def create_knowledge_base(
        self,
        protocol_id: str,
        molecule_name: str,
        indication: str
    ) -> str:
        """Create and populate knowledge base for a protocol"""
        # This would create actual database records
        # For now, we'll return a mock ID
        return "mock-knowledge-base-id"
    
    async def _conduct_comprehensive_research(
        self,
        knowledge_base_id: str,
        molecule_name: str,
        indication: str
    ):
        """Conduct comprehensive research across all sources"""
        
        deps = KnowledgeBaseDeps(db_session=self.db_session)
        
        # Would execute research tasks here
        pass
    
    async def _generate_knowledge_summary(
        self,
        knowledge_base_id: str,
        research_results: List[Any]
    ):
        """Generate AI summary of all research"""
        
        summary_agent = Agent(
            model="gpt-4",
            output_type=str,
            system_prompt="""
            Analyze the research results and create a comprehensive summary
            that will be useful for protocol development. Focus on:
            - Key clinical findings
            - Safety considerations
            - Regulatory requirements
            - Gaps in current knowledge
            - Recommendations for protocol design
            """
        )
        
        summary = await summary_agent.run(
            f"Summarize these research findings: {research_results}"
        )
        
        # Would save summary to database here
        pass
    
    async def _update_research_status(self, knowledge_base_id: str, status: str):
        """Update research status"""
        # Would update database record here
        pass
    
    async def get_knowledge_context(
        self,
        protocol_id: str,
        section_type: str = None
    ) -> Dict[str, Any]:
        """Get relevant knowledge base context for protocol section development"""
        
        # Mock knowledge context - replace with actual database queries
        context = {
            "status": "available",
            "items": [
                {
                    "id": "item1",
                    "title": "Sample knowledge item",
                    "source_type": "pubmed",
                    "relevance_score": 8,
                    "key_findings": ["Finding 1", "Finding 2"],
                    "url": "https://example.com"
                }
            ],
            "summary": "Mock knowledge base summary",
            "molecule_name": "Sample Molecule",
            "indication": "Sample Indication",
            "key_findings": ["Key finding 1", "Key finding 2"],
            "safety_considerations": ["Safety consideration 1"],
            "regulatory_guidance": ["Regulatory guidance 1"],
            "clinical_precedents": ["Clinical precedent 1"]
        }
        
        return context

# Test function for local development
async def test_knowledge_agent():
    """Test the knowledge agent locally"""
    print("Testing Knowledge Base Agent...")
    
    # Create mock dependencies
    class MockSession:
        def add(self, item): pass
        async def commit(self): pass
        async def execute(self, stmt): 
            class MockResult:
                def scalar_one_or_none(self): return None
                def scalars(self): 
                    class MockScalars:
                        def all(self): return []
                    return MockScalars()
            return MockResult()
    
    deps = KnowledgeBaseDeps(db_session=MockSession())
    
    # Test the agent
    agent_service = KnowledgeBaseAgent()
    
    try:
        # Test getting the agent
        agent = agent_service.agent
        print("Agent created successfully!")
        print("Test completed successfully!")
    except Exception as e:
        print(f"Test failed: {e}")

# Only run test when file is executed directly
if __name__ == "__main__":
    asyncio.run(test_knowledge_agent())