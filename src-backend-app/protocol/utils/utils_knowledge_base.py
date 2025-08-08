import traceback
from sqlalchemy import select,text
from typing import List
import traceback
from fastapi import HTTPException
from common.db.dependencies import DBSession
from protocol.utils.util_embed import StellaTextEmbedder
from common.sqlalchemy_models.protocol.knowledge_base import KnowledgeBaseAgentResults,KnowledgeBaseEmbeddings




class KnowledgeBaseService:
    def __init__(self, db_session: DBSession, protocol_id: int, user_id: int):
        """ Initialize the KnowledgeBaseService with database session and dependencies."""
        self.db_session = db_session
        self.protocol_id = protocol_id
        self.user_id = user_id
        self.embedder = StellaTextEmbedder()



  
    async def fetch_similar_results(self, query: str,k:int = 3) -> List[KnowledgeBaseAgentResults]:
        """
        Fetch similar results from the knowledge base using a query.
        """
        try:

            embedding = self.embedder.get_text_embeddings([query])[query]["embedding"].tolist()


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
            print(rows)
            similar_results = [{"summary": row[0], "similarity": row[1]} for row in rows]
            return similar_results
        except Exception as e:
            print(f"Error fetching similar results: {e} in function {self.fetch_similar_results.__name__}")
            traceback.print_exc()
            raise HTTPException(status_code=500, detail="Internal Server Error while fetching similar results")



