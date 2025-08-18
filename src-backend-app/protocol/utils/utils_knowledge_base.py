import traceback
import logging
from sqlalchemy import select,text
from typing import List, Dict, Any
import traceback
from fastapi import HTTPException
from common.db.dependencies import DBSession
from protocol.utils.util_embed import OpenAIEmbedder
from common.sqlalchemy_models.protocol.knowledge_base import KnowledgeBaseAgentResults,KnowledgeBaseEmbeddings

logger = logging.getLogger(__name__)

class KnowledgeBaseService:
    def __init__(self, db_session: DBSession, protocol_id: int):
        """ Initialize the KnowledgeBaseService with database session and dependencies."""
        self.db_session = db_session
        self.protocol_id = protocol_id
        self.embedder = OpenAIEmbedder()

    async def get_knowledge_context(self, query: str, max_results: int = 5) -> Dict[str, Any]:
        """
        Get knowledge context for a query by fetching similar results from the knowledge base.
        This method is called by agents to retrieve relevant context.
        """
        try:
            similar_results = await self.fetch_similar_results(query, k=max_results)
            
            # Format results for agent consumption
            context = {
                "query": query,
                "relevant_sources": [],
                "total_results": len(similar_results),
                "context_summary": ""
            }
            
            if similar_results:
                for result in similar_results:
                    context["relevant_sources"].append({
                        "summary": result.get("summary", ""),
                        "similarity_score": result.get("similarity", 0.0)
                    })
                
                # Create a combined context summary
                summaries = [r.get("summary", "") for r in similar_results if r.get("summary")]
                context["context_summary"] = " | ".join(summaries[:3])  # Top 3 most relevant
            
            return context
            
        except Exception as e:
            logger.error(f"Error getting knowledge context: {e}")
            return {
                "query": query,
                "relevant_sources": [],
                "total_results": 0,
                "context_summary": "",
                "error": f"Failed to retrieve knowledge context: {str(e)}"
            }

    async def fetch_similar_results(self, query: str,k:int = 3) -> List[KnowledgeBaseAgentResults]:
        """
        Fetch similar results from the knowledge base using a query.
        """
        try:

            embedding = self.embedder.get_text_embeddings([query])[query]["embedding"]


            stmt = (
                select(
                    KnowledgeBaseAgentResults.summary,
                    text(f"embeddings <#> '{embedding}' AS similarity")
                ).select_from(
                    KnowledgeBaseAgentResults
                )
                .join(
                    KnowledgeBaseEmbeddings,
                    KnowledgeBaseEmbeddings.id == KnowledgeBaseAgentResults.embedding_id
                )
                .where(
                    KnowledgeBaseAgentResults.in_kb.is_(True),
                    KnowledgeBaseAgentResults.protocol_id == self.protocol_id
                )
                .order_by(text("similarity"))
                .limit(k)
            )
            result = await self.db_session.execute(stmt)
            rows = result.fetchall()

            print(f"Found {len(rows)} similar results for query: {query}")
            similar_results = [{"summary": row[0], "similarity": row[1]} for row in rows]
            return similar_results
        except Exception as e:
            print(f"Error fetching similar results: {e} in function {self.fetch_similar_results.__name__}")
            traceback.print_exc()
            raise HTTPException(status_code=500, detail="Internal Server Error while fetching similar results")



