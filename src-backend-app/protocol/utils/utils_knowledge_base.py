from ast import stmt
import asyncio
from datetime import  datetime, timezone
import os
import traceback
import concurrent
from sqlalchemy import select,text
from sqlalchemy.dialects.postgresql import insert
from typing import Dict, List
import cloudscraper
import html2text
from fastapi import HTTPException
from pydantic_ai import Agent
from markdownify import markdownify as md
import requests
from tqdm import tqdm
from concurrent.futures import ThreadPoolExecutor, as_completed
from common.db.dependencies import DBSession
from common.utils.util_general import get_ssm_parameter_value
from protocol._agents.agent_knowledge_base import KnowledgeBaseAgent,KnowledgeBaseDeps,KnowledgeSearchResult
from common.sqlalchemy_models.protocol.knowledge_base import KnowledgeBaseAgentResults,KnowledgeBaseAgentSummaries




class KnowledgeBaseService:
    def __init__(self, db_session: DBSession, knowledge_base_deps: KnowledgeBaseDeps=None):
        self.db_session = db_session
        self.agent = KnowledgeBaseAgent().agent
        # Update the existing knowledge_base_deps with values from SSM if not already set
        if knowledge_base_deps is None:
            knowledge_base_deps = KnowledgeBaseDeps()
        try:
            stage = os.environ.get("STAGE")
            if not stage:
                raise EnvironmentError("Missing required environment variable: STAGE")
            if not getattr(knowledge_base_deps, "perplexity_api_key", None):
                knowledge_base_deps.perplexity_api_key = get_ssm_parameter_value(f'/kitsa/{stage}/perplexity/api_key')
            if not getattr(knowledge_base_deps, "openai_api_key", None):
                knowledge_base_deps.openai_api_key = get_ssm_parameter_value(f'/kitsa/{stage}/openai/api_key')
                os.environ['OPENAI_API_KEY'] = knowledge_base_deps.openai_api_key
        except Exception as e:
            raise RuntimeError(f"Failed to initialize KnowledgeBaseDeps: {e}")

        self.knowledge_base_deps = knowledge_base_deps

    async def fetch_knowledge_base(self,query: str, deps: KnowledgeBaseDeps) -> KnowledgeSearchResult:
        """Get knowledge from a query using the knowledge agent"""
        response = await self.agent.run(query, deps=deps)
        if not response:
            raise ValueError("No results found for the query")
        # Save the search results to the database
        await self._save_search_results(response.output)

        return response
    
    def url_to_markdown(self,url: str) -> str:
        """Fetch HTML content from a URL and convert it to Markdown."""
        response = requests.get("https://api.scrapingdog.com/scrape", params={
        'api_key': 'your_api_key_here from https://api.scrapingdog.com/',
        'url': url,
        'dynamic': 'true'
        })
        if response.ok:
            html = response.content
            return {url:md(html, heading_style="ATX")}
        else:
            raise RuntimeError(f"Failed: {response.status_code}")
        
    def batch_urls_to_markdown(self, urls: List[str]) -> Dict[str, str]:
        """Convert a list of URLs to Markdown format."""
        markdown_dict = {}
        with ThreadPoolExecutor(max_workers=5) as executor:
            future_to_url = {executor.submit(self.url_to_markdown, url): url for url in urls}
            for future in tqdm(as_completed(future_to_url), total=len(urls)):
                try:
                    markdown_dict.update(future.result())
                except Exception as e:
                    markdown_dict[future_to_url[future]] = f"Error fetching {future_to_url[future]}: {str(e)}"
        return markdown_dict




    async def _save_search_results(self, search_results: KnowledgeSearchResult):

        """Save search results to the database"""
        try:
            # Flatten all result items and deduplicate by URL
            results = [item for result in search_results.perplexity_results for item in result.results]
            # unique_urls = {item.url for item in results}
            # markdown_dict = self.batch_urls_to_markdown(list(unique_urls))

            # Insert summary and get its ID
            summary_stmt = insert(KnowledgeBaseAgentSummaries).values(
                                    protocol_id=self.knowledge_base_deps.protocol_id,
                                    summary=search_results.summary,
                                    agent_output=search_results.model_dump_json()
                                    ).on_conflict_do_nothing(
                                    index_elements=['protocol_id', 'summary']
                                    ).returning(KnowledgeBaseAgentSummaries.id)
            row = await self.db_session.execute(summary_stmt)
            row_obj = row.scalar_one_or_none()
            summary_id = row_obj if row_obj else None
            if summary_id is None:
                print('Summary already exists, skipping insert')
                return

            # Prepare values for bulk insert/update
            values = []
            processed_urls = set()
            for item in results:
                if item.url in processed_urls:
                    continue
                processed_urls.add(item.url)
                try:
                    date_obj = datetime.strptime(item.date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
                except Exception:
                    date_obj = None
                values.append({
                    "protocol_id": self.knowledge_base_deps.protocol_id,
                    "title": item.title,
                    "url": item.url,
                    "date": date_obj,
                    # "content": markdown_dict.get(item.url, ""),
                    "summary_id": summary_id
                })

            if values:
                stmt = insert(KnowledgeBaseAgentResults).values(values)
                stmt = stmt.on_conflict_do_update(
                    index_elements=['protocol_id', 'url', 'summary_id'],
                    set_={
                        "title": stmt.excluded.title,
                        "date": stmt.excluded.date,
                        "summary_id": stmt.excluded.summary_id
                    }
                )
            await self.db_session.execute(stmt)
            await self.db_session.commit()
        except Exception as e:
            await self.db_session.rollback()
            print(f"Error saving search results: {e}")
            raise HTTPException(status_code=500, detail="Internal Server Error while saving search results")

    async def _generate_knowledge_summary(self,
        research_results: List[str]
    ):
        """Generate AI summary of all research"""
        
        summary_agent = Agent(
            model="gemini-2.5-pro",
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
        return summary



# Only run test when file is executed directly
if __name__ == "__main__":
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
        
        deps = KnowledgeBaseDeps(perplexity_api_key=get_ssm_parameter_value(f'/kitsa/{os.environ["STAGE"]}/perplexity/api_key'),
                                                     openai_api_key=get_ssm_parameter_value(f'/kitsa/{os.environ["STAGE"]}/openai/api_key'))
        
        # Test the agent
        agent_service = KnowledgeBaseAgent()
        try:
            # Test getting the agent
            agent = agent_service.agent
            print("Agent created successfully!")
            agent_run= await agent.run("I need to understand the landscape of GLP-1 receptor agonists in neurodegenerative diseases, especially any existing data on liraglutide in cognitive impairment or Alzheimer's. Also find similar 505(b)(2) successful applications.",deps=deps)
            print("Agent run completed successfully!")
            print(f"usage: {agent_run.usage().__dict__}")
            print("Test completed successfully!")
        except Exception as e:
            traceback.print_exc()

            print(f"Test failed: {e}")
    os.environ['TYPE'] = 'portal'
    os.environ['STAGE'] = 'dev'
    asyncio.run(test_knowledge_agent())