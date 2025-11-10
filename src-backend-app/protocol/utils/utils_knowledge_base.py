
import traceback
import logging
import re
from sqlalchemy import select,text, func, literal, desc
from sqlalchemy.dialects.postgresql import insert
from typing import List, Dict, Any
from datetime import datetime, timezone
import traceback
from fastapi import HTTPException
from common.db.dependencies import DBSession
from protocol.utils.util_embed import OpenAIEmbedder
from common.sqlalchemy_models.protocol.knowledge_base import (
    KnowledgeBaseEmbeddings,
    KnowledgeBaseContent,
    KnowledgeBase,
    KnowledgeBaseAgentResults
)

logger = logging.getLogger(__name__)


class KnowledgeBaseService:
    def __init__(self, db_session: DBSession, protocol_id: int):
        """ Initialize the KnowledgeBaseService with database session and dependencies."""
        self.db_session = db_session
        self.protocol_id = protocol_id
        self.embedder = OpenAIEmbedder()
        

    async def get_knowledge_context(self, query: str, k: int = 3, min_similarity: int = 10) -> List[Dict[str, Any]]:
        """
        Fetch relevant results from the knowledge base using a query.
        min_similarity: Minimum similarity threshold as a percentage (0-100).
        """
        try:
            # Get the embedding for the query text
            embedding = self.embedder.get_text_embeddings([query])[query]["embedding"]

            # Convert min_similarity percentage to minimum similarity threshold (0-1 scale)
            min_similarity_threshold = min_similarity / 100

            # Build the SQL statement using cosine_distance method and similarity calculation
            # Calculate similarity as 1 - cosine_distance, with null handling
            similarity_expr = func.coalesce(
                literal(1) - KnowledgeBaseEmbeddings.embeddings.cosine_distance(embedding),
                0
            ).label("similarity")

            stmt = (
                select(
                    KnowledgeBase,
                    KnowledgeBaseContent.summary,
                    similarity_expr
                ).select_from(
                    KnowledgeBase
                )
                .join(
                    KnowledgeBaseContent,
                    KnowledgeBase.id == KnowledgeBaseContent.knowledge_base_id
                )
                .join(
                    KnowledgeBaseEmbeddings,
                    KnowledgeBase.id == KnowledgeBaseEmbeddings.knowledge_base_id
                )
                .where(
                    KnowledgeBase.is_active.is_(True),
                    KnowledgeBase.protocol_id == self.protocol_id,
                    func.coalesce(
                        literal(1) - KnowledgeBaseEmbeddings.embeddings.cosine_distance(embedding),
                        0
                    ) >= min_similarity_threshold
                )
                .order_by(desc("similarity"))
                .limit(k)
            )
            
            result = await self.db_session.execute(stmt)
            rows = result.fetchall()

            # Convert results to the expected format
            filtered_results = []
            for (kb, summary, similarity_score) in rows:
                similarity_percent = int(similarity_score * 100)

                filtered_results.append({
                    "id": kb.id,
                    "scope": kb.scope.value if kb.scope else None,  # Convert enum to string
                    "type": kb.type.value if kb.type else None,   # Convert enum to string
                    "source_id": kb.source_id,
                    "source_type": kb.source_type,
                    "title": kb.title,
                    "s3_url": kb.s3_url,
                    "source_url": kb.source_url,
                    "research_context": kb.research_context if kb.research_context else None,  # JSONB field
                    "tags": kb.tags if kb.tags else None,
                    "notes": kb.notes,
                    "summary": summary,
                    "similarity_score": similarity_score,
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
        knowledge_base_agent_results table for later reference and potential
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
                clean_title = self._sanitize_text(item.title)
                clean_url = self._sanitize_text(item.url)
                clean_summary = self._sanitize_text(item.summary) if item.summary else None
                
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
            stmt = insert(KnowledgeBaseAgentResults).values(values)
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
    
    def _sanitize_text(self, text: str) -> str:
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