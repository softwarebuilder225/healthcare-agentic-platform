import traceback
import logging
from sqlalchemy import select,text
from typing import List, Dict, Any
import traceback
from fastapi import HTTPException
from common.db.dependencies import DBSession
from protocol.utils.util_embed import OpenAIEmbedder
from common.sqlalchemy_models.protocol.knowledge_base import KnowledgeBaseAgentResults,KnowledgeBaseEmbeddings,KnowledgeBaseContent,KnowledgeBase

logger = logging.getLogger(__name__)

class KnowledgeBaseService:
    def __init__(self, db_session: DBSession, protocol_id: int):
        """ Initialize the KnowledgeBaseService with database session and dependencies."""
        self.db_session = db_session
        self.protocol_id = protocol_id
        self.embedder = OpenAIEmbedder()




    async def fetch_similar_results(self, query: str, k: int = 3, min_similarity: int = 10) -> List:
        """
        Fetch similar results from the knowledge base using a query.
        min_similarity: Minimum similarity threshold as a percentage (0-100).
        """
        try:
            # Get the embedding for the query text
            embedding = self.embedder.get_text_embeddings([query])[query]["embedding"]

            # Convert min_similarity percentage to a maximum distance threshold
            # For cosine similarity, similarity = 1 - distance
            # So, max_distance = 1 - (min_similarity / 100)
            max_distance = 1 - (min_similarity / 100)

            # Build the SQL statement with a similarity filter
            stmt = (
                select(
                    KnowledgeBaseContent.summary,

                    text(f"embeddings <#> '{embedding}' AS similarity")
                ).select_from(
                    KnowledgeBaseContent
                )
                # Join KnowledgeBaseEmbeddings on embedding_id, then KnowledgeBase on knowledge_base_id
                .join(
                    KnowledgeBaseEmbeddings,
                    KnowledgeBaseEmbeddings.id == KnowledgeBaseContent.embedding_id
                )
                .join(
                    KnowledgeBase,
                    KnowledgeBase.id == KnowledgeBaseContent.knowledge_base_id
                )
                .where(
                    KnowledgeBase.is_active.is_(True),
                    KnowledgeBase.protocol_id == self.protocol_id,
                    text(f"embeddings <#> '{embedding}' <= {max_distance}")  # Filter by max_distance for minimum similarity
                )
                .order_by(text("similarity"))
                .limit(k)
            )
            result = await self.db_session.execute(stmt)
            rows = result.fetchall()

            print(f"Found {len(rows)} similar results for query: {query} with min_similarity: {min_similarity}%")
            similar_results = [{"summary": row[0], "similarity": row[1]} for row in rows]
            return similar_results
        except Exception as e:
            print(f"Error fetching similar results: {e} in function {self.fetch_similar_results.__name__}")
            traceback.print_exc()
            raise HTTPException(status_code=500, detail="Internal Server Error while fetching similar results")



