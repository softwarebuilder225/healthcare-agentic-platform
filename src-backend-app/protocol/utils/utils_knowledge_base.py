
import traceback
import logging
from sqlalchemy import select,text, func, literal, desc
from typing import List, Dict, Any
import traceback
from fastapi import HTTPException
from common.db.dependencies import DBSession
from protocol.utils.util_embed import OpenAIEmbedder
from common.sqlalchemy_models.protocol.knowledge_base import (
    KnowledgeBaseEmbeddings,
    KnowledgeBaseContent,
    KnowledgeBase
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