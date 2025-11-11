
import traceback
import logging
import re
import uuid
import urllib.parse
from sqlalchemy import select, text, func, literal, desc, union_all
from sqlalchemy.dialects.postgresql import insert
from typing import List, Dict, Any
from datetime import datetime, timezone
import traceback
from fastapi import HTTPException
from pydantic_ai import Agent
from tqdm import tqdm
from pydantic_ai.models.openai import OpenAIResponsesModel, OpenAIResponsesModelSettings
from openai.types.responses import WebSearchToolParam
from concurrent.futures import ThreadPoolExecutor, as_completed
from common.db.dependencies import DBSession
from protocol.utils.util_openai_embed import OpenAIEmbedder, OpenAIConfig

from common.models.protocol.knowledge_base_models  import KnowledgeSearchResult
from common.sqlalchemy_models.protocol.knowledge_base import (
    KnowledgeBase,
    KnowledgeBaseResearchAgent,
    KnowledgeBaseResearchAgentEmbedding,
    KnowledgeBasePrivateDataSources,
    KnowledgeBasePrivateDataSourcesEmbedding,
    KnowledgeBaseResearchAgentResults
)
from common.sqlalchemy_models.ctgov import CtgovContent, CtgovContentEmbedding

logger = logging.getLogger(__name__)


# Configuration Constants for Knowledge Base operations
class KnowledgeBaseConfig:
    """Configuration constants for Knowledge Base operations"""
    
    # Batch Processing
    MAX_WORKERS = 5
    
    # Search Settings
    DEFAULT_TOP_K = 3
    DEFAULT_MIN_SIMILARITY_PERCENT = 10
    
    # Source ID
    SOURCE_ID_LENGTH = 8


# Shared utility functions
def sanitize_text(text: str) -> str:
    """
    Clean text data to prevent database encoding errors.
    
    Removes problematic characters that PostgreSQL UTF-8 encoding can't handle.
    
    Args:
        text: Text to sanitize
        
    Returns:
        Sanitized text safe for PostgreSQL UTF-8 storage
    """
    if not text:
        return text
    
    # Remove null bytes and control characters
    sanitized = re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', text)
    
    # Replace multiple whitespace with single space
    sanitized = re.sub(r'\s+', ' ', sanitized).strip()
    
    return sanitized


def generate_source_id_from_url(url: str) -> str:
    """
    Generate a consistent, deterministic UUID from a URL.
    
    Args:
        url: The URL to generate source_id from
        
    Returns:
        8-character source ID
    """
    if not url:
        raise ValueError("URL cannot be empty for web search source_id")

    # Normalize the URL: lowercase, strip whitespace, and sanitize
    clean_url = sanitize_text(url.strip().lower())
    parsed = urllib.parse.urlparse(clean_url)
    normalized_url = f"{parsed.netloc}{parsed.path}".rstrip('/')

    # Generate a UUID5 using the URL namespace and normalized URL
    source_id = str(uuid.uuid5(uuid.NAMESPACE_URL, normalized_url))

    return source_id[0:KnowledgeBaseConfig.SOURCE_ID_LENGTH]


class KnowledgeBaseService:
    def __init__(self, db_session: DBSession, protocol_id: int):
        """ Initialize the KnowledgeBaseService with database session and dependencies."""
        self.db_session = db_session
        self.protocol_id = protocol_id
        self.embedder = OpenAIEmbedder()
        

    async def get_knowledge_context(self, query: str, k: int = None, min_similarity: int = None) -> List[Dict[str, Any]]:
        """
        Fetch relevant results from the knowledge base using a query.
        Searches across all three content types (Research Agent, CTGov, Private Documents).
        
        Args:
            query: Search query text
            k: Number of results to return (default from config)
            min_similarity: Minimum similarity threshold as a percentage (0-100, default from config)
            
        Returns:
            List of relevant knowledge base entries with similarity scores
        """
        # Use config defaults if not specified
        k = k or KnowledgeBaseConfig.DEFAULT_TOP_K
        min_similarity = min_similarity or KnowledgeBaseConfig.DEFAULT_MIN_SIMILARITY_PERCENT
        
        try:
            # Get the embedding for the query text
            embedding = self.embedder.get_text_embeddings([query])[query]["embedding"]

            # Convert min_similarity percentage to minimum similarity threshold (0-1 scale)
            min_similarity_threshold = min_similarity / 100

            # Build queries for each content type and UNION them
            # Each subquery gets embeddings from its respective table
            
            # Subquery 1: Research Agent content
            research_similarity = func.coalesce(
                literal(1) - KnowledgeBaseResearchAgentEmbedding.embedding.cosine_distance(embedding),
                0
            ).label("similarity")
            
            research_query = (
                select(
                    KnowledgeBase.id.label("kb_id"),
                    KnowledgeBase.scope,
                    KnowledgeBase.type,
                    KnowledgeBase.tags,
                    KnowledgeBase.notes,
                    KnowledgeBaseResearchAgent.title,
                    KnowledgeBaseResearchAgent.source_url.label("url"),
                    KnowledgeBaseResearchAgent.summary,
                    literal(None).label("nct_id"),
                    literal(None).label("file_name"),
                    research_similarity
                )
                .select_from(KnowledgeBase)
                .join(KnowledgeBaseResearchAgent, KnowledgeBase.kb_research_agent_id == KnowledgeBaseResearchAgent.id)
                .join(KnowledgeBaseResearchAgentEmbedding, KnowledgeBaseResearchAgent.id == KnowledgeBaseResearchAgentEmbedding.kb_research_agent_id)
                .where(
                    KnowledgeBase.protocol_id == self.protocol_id,
                    KnowledgeBase.is_active == True,
                    KnowledgeBase.kb_research_agent_id != None,
                    research_similarity >= min_similarity_threshold
                )
            )
            
            # Subquery 2: CTGov content
            ctgov_similarity = func.coalesce(
                literal(1) - CtgovContentEmbedding.embedding.cosine_distance(embedding),
                0
            ).label("similarity")
            
            ctgov_query = (
                select(
                    KnowledgeBase.id.label("kb_id"),
                    KnowledgeBase.scope,
                    KnowledgeBase.type,
                    KnowledgeBase.tags,
                    KnowledgeBase.notes,
                    CtgovContent.trial_title.label("title"),
                    literal(None).label("url"),
                    CtgovContent.summary,
                    CtgovContent.nct_id,
                    literal(None).label("file_name"),
                    ctgov_similarity
                )
                .select_from(KnowledgeBase)
                .join(CtgovContent, KnowledgeBase.ctgov_content_id == CtgovContent.id)
                .join(CtgovContentEmbedding, CtgovContent.id == CtgovContentEmbedding.ctgov_content_id)
                .where(
                    KnowledgeBase.protocol_id == self.protocol_id,
                    KnowledgeBase.is_active == True,
                    KnowledgeBase.ctgov_content_id != None,
                    ctgov_similarity >= min_similarity_threshold
                )
            )
            
            # Subquery 3: Private Documents content
            private_similarity = func.coalesce(
                literal(1) - KnowledgeBasePrivateDataSourcesEmbedding.embedding.cosine_distance(embedding),
                0
            ).label("similarity")
            
            private_query = (
                select(
                    KnowledgeBase.id.label("kb_id"),
                    KnowledgeBase.scope,
                    KnowledgeBase.type,
                    KnowledgeBase.tags,
                    KnowledgeBase.notes,
                    KnowledgeBasePrivateDataSources.title,
                    KnowledgeBasePrivateDataSources.s3_url.label("url"),
                    KnowledgeBasePrivateDataSources.summary,
                    literal(None).label("nct_id"),
                    KnowledgeBasePrivateDataSources.file_name,
                    private_similarity
                )
                .select_from(KnowledgeBase)
                .join(KnowledgeBasePrivateDataSources, KnowledgeBase.kb_private_data_sources_id == KnowledgeBasePrivateDataSources.id)
                .join(KnowledgeBasePrivateDataSourcesEmbedding, KnowledgeBasePrivateDataSources.id == KnowledgeBasePrivateDataSourcesEmbedding.kb_private_data_sources_id)
                .where(
                    KnowledgeBase.protocol_id == self.protocol_id,
                    KnowledgeBase.is_active == True,
                    KnowledgeBase.kb_private_data_sources_id != None,
                    private_similarity >= min_similarity_threshold
                )
            )
            
            # UNION all three queries and sort by similarity
            combined_query = union_all(research_query, ctgov_query, private_query)
            final_query = (
                select(combined_query.subquery())
                .order_by(desc("similarity"))
                .limit(k)
            )
            
            result = await self.db_session.execute(final_query)
            rows = result.fetchall()

            # Convert results to the expected format
            filtered_results = []
            for row in rows:
                similarity_percent = int(row.similarity * 100)

                filtered_results.append({
                    "id": row.kb_id,
                    "scope": row.scope.value if row.scope else None,
                    "type": row.type.value if row.type else None,
                    "title": row.title,
                    "url": row.url,
                    "nct_id": row.nct_id,
                    "file_name": row.file_name,
                    "tags": row.tags if row.tags else None,
                    "notes": row.notes,
                    "summary": row.summary,
                    "similarity_score": float(row.similarity),
                    "similarity_percent": similarity_percent
                })
                
            logger.info(f"Found {len(filtered_results)} relevant results for query: {query} with min_similarity: {min_similarity}%")
            
            return filtered_results
            
        except Exception as e:
            logger.error(f"Error fetching relevant results: {e}")
            traceback.print_exc()
            raise HTTPException(status_code=500, detail="Internal Server Error while fetching relevant results")
        
    async def save_agent_results(
        self,
        perplexity_results: List,
        conversation_id: int
    ) -> None:
        """
        Save Knowledge Base Agent Perplexity results to database.
        
        This method saves the URLs and metadata from Perplexity searches to the
        kb_research_agent_results table for later reference and potential
        addition to the protocol's knowledge base.
        
        Args:
            perplexity_results: List of PerplexitySearchResult objects from agent output
            conversation_id: Conversation ID for tracking
        """
        try:
            # Flatten all result items from all searches
            all_items = []
            for perplexity_result in perplexity_results:
                all_items.extend(perplexity_result.results)
            
            if not all_items:
                logger.info(f"No Perplexity results to save for conversation {conversation_id}")
                return
            
            logger.info(f"Saving {len(all_items)} Perplexity results for conversation {conversation_id}")
            
            # Prepare values for bulk insert
            values = []
            processed_urls = set()
            
            for item in all_items:
                # Skip duplicates within same response
                if item.url in processed_urls:
                    continue
                processed_urls.add(item.url)
                
                # Parse date
                try:
                    date_obj = datetime.strptime(item.date, "%Y-%m-%d").replace(tzinfo=timezone.utc) if item.date else datetime.now(timezone.utc)
                except Exception:
                    date_obj = datetime.now(timezone.utc)
                
                # Sanitize text to prevent encoding errors
                clean_title = sanitize_text(item.title)
                clean_url = sanitize_text(item.url)
                clean_summary = sanitize_text(item.summary) if item.summary else None
                
                values.append({
                    "protocol_id": self.protocol_id,
                    "conversation_id": conversation_id,
                    "title": clean_title,
                    "url": clean_url,
                    "date": date_obj,
                    "summary": clean_summary,
                    "in_kb": False  # Not yet added to knowledge base
                })
            
            if not values:
                logger.info("No new unique results to insert")
                return
            
            # Bulk insert with upsert on conflict
            # If URL already exists for this protocol+conversation, update the record with new data
            # This refreshes the updated_at timestamp and updates title/summary if they changed
            stmt = insert(KnowledgeBaseResearchAgentResults).values(values)
            stmt = stmt.on_conflict_do_update(
                index_elements=['protocol_id', 'url', 'conversation_id'],
                set_={
                    'title': stmt.excluded.title,
                    'summary': stmt.excluded.summary,
                    'date': stmt.excluded.date,
                    'updated_at': func.now()  # Refresh timestamp to show it was found again
                }
            )
            
            await self.db_session.execute(stmt)
            await self.db_session.flush()  # Flush but don't commit (will commit with message)
            
            logger.info(f"Successfully upserted {len(values)} KB agent results (new or updated)")
            
        except Exception as e:
            logger.error(f"Error saving KB agent results: {e}", exc_info=True)
            # Don't raise - we don't want to block message saving if KB results fail
            # The transaction will still commit the message successfully


class KnowledgeBaseHelper:
    def __init__(self, db_session: DBSession, knowledge_base_deps = None, 
                 model: str = None, max_tokens: int = None, max_workers: int = None):
        """
        Initialize the KnowledgeBaseHelper with database session and dependencies.
        
        Args:
            db_session: Database session
            knowledge_base_deps: Dependencies including protocol_id (SectionAgentDeps)
            model: OpenAI model name (default from OpenAIConfig)
            max_tokens: Maximum tokens for model (default from OpenAIConfig)
            max_workers: Maximum parallel workers for batch operations (default from config)
        """
        self.db_session = db_session
        if knowledge_base_deps is None:
            # Lazy import to avoid circular dependency
            from protocol._agents._base import SectionAgentDeps
            knowledge_base_deps = SectionAgentDeps()
        self.knowledge_base_deps = knowledge_base_deps
        self.max_workers = max_workers or KnowledgeBaseConfig.MAX_WORKERS

        # Initialize OpenAI web search model
        self.openai_model_settings = OpenAIResponsesModelSettings(
            max_tokens=max_tokens or OpenAIConfig.DEFAULT_MAX_TOKENS,
            openai_builtin_tools=[WebSearchToolParam(type='web_search_preview')]
        )
        self.openai_model = OpenAIResponsesModel(model or OpenAIConfig.DEFAULT_CHAT_MODEL)
        self.embedder = OpenAIEmbedder()

    def batch_summary(self, urls: List[str]) -> Dict[str, str]:
        """Convert a list of URLs to summaries using parallel processing."""
        summary_dict = {}
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            future_to_url = {executor.submit(self._generate_summary_from_url, url): url for url in urls}
            for future in tqdm(as_completed(future_to_url), total=len(urls)):
                try:
                    summary_dict[future_to_url[future]] = future.result()
                except Exception as e:
                    summary_dict[future_to_url[future]] = f"Error fetching {future_to_url[future]}: {str(e)}"
        return summary_dict

    def _generate_summary_from_url(self, url: str) -> str:
        """
        Generate AI summary of research from web URLs using OpenAI web search.
        
        Args:
            url: URL to summarize
            
        Returns:
            AI-generated summary text
        """
        summary_agent = Agent(
            model=self.openai_model,
            model_settings=self.openai_model_settings,
            output_type=str,
            system_prompt=OpenAIConfig.SUMMARY_SYSTEM_PROMPT
        )

        result = summary_agent.run_sync(
            f"Summarize the research findings from this URL:\n{url}"
        )

        return result.output
    

    async def _save_research_results(self, query: str, search_results: List[Dict[str, Any]], conversation_id: int) -> int:
        """Save search results to the database with proper data sanitization"""
        try:
            # Flatten all result items and deduplicate by URL
            results = [item for result in search_results.get('perplexity_results', []) for item in result.get('results', [])]
            
            print("perplexity_results obtained:", len(results))
            # Prepare values for bulk insert/update with sanitization
            values = []
            processed_urls = set()
            for item in results:
                if item.get('url') in processed_urls:
                    continue
                processed_urls.add(item.get('url'))
                
                try:
                    date_obj = datetime.strptime(item.get('date'), "%Y-%m-%d").replace(tzinfo=timezone.utc)
                except Exception:
                    date_obj = datetime.now(timezone.utc)
                
                # Sanitize title and URL before adding to values
                clean_title = sanitize_text(item.get('title'))
                clean_url = sanitize_text(item.get('url'))
                values.append({
                    "protocol_id": self.knowledge_base_deps.protocol_id,
                    "conversation_id": conversation_id,
                    "title": clean_title,  # Use sanitized title
                    "url": clean_url,      # Use sanitized URL
                    "date": date_obj,
                })

            if not values:
                print("No new results to insert into kb_research_agent_results")
                return 0

            # Prepare the insert statement for KnowledgeBaseResearchAgentResults
            stmt = insert(KnowledgeBaseResearchAgentResults).values(values)
            # Use ON CONFLICT DO NOTHING to handle duplicates based on the unique constraint
            stmt = stmt.on_conflict_do_nothing(
                index_elements=['protocol_id', 'url', 'conversation_id']
            ).returning(
                KnowledgeBaseResearchAgentResults.title,
                KnowledgeBaseResearchAgentResults.url
            )

            # Execute the statement and fetch all returned records
            result = await self.db_session.execute(stmt)
            await self.db_session.flush()

            # NOTE: ResearchQuery model removed - research metadata logging disabled
            # If you need to track research queries, create a new model for this purpose
            
            await self.db_session.commit()

            print(f"Saved {len(values)} search results for conversation {conversation_id}")

            return True
            
        except Exception as e:
            await self.db_session.rollback()
            raise Exception(f"Error saving research results: {str(e)}")


if __name__ == "__main__":
    import asyncio
    from common.db.dependencies import DBSession
    from common.db.direct_async_db_connect import get_db_session
        

    async def main():
        async with get_db_session() as db:
            k = KnowledgeBaseService(db, protocol_id=6)
            results  = await k.get_knowledge_context("techniques for managing type 2 diabetes", min_similarity=20)
            print(results)  
    asyncio.run(main())