
from datetime import  datetime, timezone
import os
from sqlalchemy.dialects.postgresql import insert
from typing import Dict, List
from fastapi import HTTPException
from pydantic_ai import Agent
from tqdm import tqdm
from pydantic_ai.models.openai import OpenAIResponsesModel, OpenAIResponsesModelSettings
import re
from openai.types.responses import WebSearchToolParam
from concurrent.futures import ThreadPoolExecutor, as_completed
from common.db.dependencies import DBSession
from common.utils.util_general import get_ssm_parameter_value
from protocol._agents.agent_knowledge_base import KnowledgeBaseAgent,KnowledgeBaseDeps,KnowledgeSearchResult
from protocol.utils.util_embed import StellaTextEmbedder
from common.sqlalchemy_models.protocol.knowledge_base import KnowledgeBaseAgentResults,KnowledgeBaseAgentSummaries,KnowledgeBaseEmbeddings,ResearchQuery
from common.sqlalchemy_models.protocol.enum import KnowledgeSourceType


class KnowledgeBaseHelper:
    def __init__(self, db_session: DBSession, knowledge_base_deps: KnowledgeBaseDeps = None):
        """ Initialize the KnowledgeBaseService with database session and dependencies."""
        self.db_session = db_session
        self.agent = KnowledgeBaseAgent().section_agent
        # Update the existing knowledge_base_deps with values from SSM if not already set
        self.knowledge_base_deps = knowledge_base_deps or KnowledgeBaseDeps()


        self.knowledge_base_deps = knowledge_base_deps
        # Initialize OpenAI web search model
        self.openai_model_settings = OpenAIResponsesModelSettings(
            max_tokens=8000,
            openai_builtin_tools=[WebSearchToolParam(type='web_search_preview')]
        )
        self.openai_model = OpenAIResponsesModel('gpt-4o')
        self.embedder = StellaTextEmbedder()



    async def fetch_knowledge_base(self, query: str) -> KnowledgeSearchResult:
        """
        Get knowledge from a query using the knowledge agent.

        This function demonstrates how to use async/await with database operations and error handling.
        """
        start_time = datetime.now(timezone.utc)
        # Run the agent to get the response for the query
        response = await self.agent.run(query, deps=self.knowledge_base_deps)
        if not response:
            raise ValueError("No results found for the query")
        # Calculate execution time for performance tracking
        execution_time = (datetime.now(timezone.utc) - start_time).total_seconds()
        # Save the search results to the database and get the count of results saved
        result_count = await self._save_search_results(response.output)
        # Create a ResearchQuery object to log the research metadata
        research_query = ResearchQuery(
            query_text=query,
            source_type=KnowledgeSourceType.WEB_SEARCH.value,
            results_count=result_count,
            execution_time_ms=int(execution_time * 1000),
            research_metadata=response.output.model_dump_json() if hasattr(response.output, "model_dump_json") else str(response.output),
        )
        # Add and commit the research query to the database
        self.db_session.add(research_query)
        await self.db_session.commit()

        return response
    

        
        
    def batch_summary(self, urls: List[str]) -> Dict[str, str]:
        """Convert a list of URLs to summaries."""
        summary_dict = {}
        with ThreadPoolExecutor(max_workers=5) as executor:
            future_to_url = {executor.submit(self._generate_summary_from_url, url): url for url in urls}
            for future in tqdm(as_completed(future_to_url), total=len(urls)):
                try:
                    summary_dict[future_to_url[future]] = future.result()
                except Exception as e:
                    summary_dict[future_to_url[future]] = f"Error fetching {future_to_url[future]}: {str(e)}"
        return summary_dict



    def _sanitize_text(self, text: str) -> str:
        """
        Clean text data to prevent database encoding errors.
        
        This removes problematic characters that PostgreSQL UTF-8 encoding can't handle.
        """
        if not text:
            return text
            
        # Remove null bytes and other control characters
        # \x00-\x1F covers control characters (including null bytes)
        # \x7F is the DEL character
        sanitized = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', text)
        
        # Optional: Replace multiple whitespace with single space
        sanitized = re.sub(r'\s+', ' ', sanitized).strip()
        
        return sanitized

    async def _save_search_results(self, search_results: KnowledgeSearchResult):
        """Save search results to the database with proper data sanitization"""
        try:
            # Flatten all result items and deduplicate by URL
            results = [item for result in search_results.perplexity_results for item in result.results]

            # Sanitize the summary before saving
            clean_summary = self._sanitize_text(search_results.summary)

            # Insert summary and get its ID
            summary_stmt = insert(KnowledgeBaseAgentSummaries).values(
                                    protocol_id=self.knowledge_base_deps.protocol_id,
                                    summary=clean_summary,  # Use sanitized summary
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

            # Prepare values for bulk insert/update with sanitization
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
                
                # Sanitize title and URL before adding to values
                clean_title = self._sanitize_text(item.title)
                clean_url = self._sanitize_text(item.url)
                
                values.append({
                    "protocol_id": self.knowledge_base_deps.protocol_id,
                    "title": clean_title,  # Use sanitized title
                    "url": clean_url,      # Use sanitized URL
                    "date": date_obj,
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
            
            return len(values) # Number of results saved
            
        except Exception as e:
            await self.db_session.rollback()
            print(f"Error saving search results: {e}")
            raise HTTPException(status_code=500, detail="Internal Server Error while saving search results")

    def _generate_summary_from_url(self, url: str) -> str:
        """
        Generate AI summary of research from web URLs using OpenAI web search.
        """

        summary_agent = Agent(
            model=self.openai_model,
            model_settings=self.openai_model_settings,
            output_type=str,
            system_prompt="""
            Analyze the research findings available at the provided URL and create a comprehensive summary
            that will be useful for protocol development. Focus on:
            - Key clinical findings
            - Safety considerations
            - Regulatory requirements
            - Gaps in current knowledge
            - Recommendations for protocol design
            """
        )

        result = summary_agent.run_sync(
            f"Summarize the research findings from this URL:\n{url}"
        )

        return result.output