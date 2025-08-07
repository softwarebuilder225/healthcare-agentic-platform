import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
import os
from sqlalchemy import select , insert, or_


from protocol.utils.utils_knowledge_base import KnowledgeBaseService
from common.models.protocol.knowledge_base_models import KnowledgeBaseDeps
from fastapi import HTTPException
from tqdm import tqdm
from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.knowledge_base import (
    KnowledgeBaseAgentResults,
    KnowledgeBaseEmbeddings,
)
from protocol.utils.util_embed import StellaTextEmbedder
from sentence_transformers import SentenceTransformer

import time 
from sqlalchemy.dialects.postgresql import insert
from pydantic_ai import Agent


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

class CreateKnowledgeBaseForm(BaseModel):
    protocol_id: int = Field(..., description="ID of the protocol this knowledge base belongs to")
    user_id: int = Field(..., description="ID of the user creating the knowledge base")
    query: str = Field(..., description="Search query for the knowledge base")

class CreateContextForm(BaseModel):
    protocol_id: int = Field(..., description="ID of the protocol this context belongs to")
    user_id: int = Field(..., description="ID of the user creating the context")    
    source_ids: List[int] = Field(..., description="List of source IDs to create context from")

class FetchAgentResultsForm(BaseModel):
    protocol_id: int = Field(..., description="ID of the protocol to fetch agent results for")
    user_id: int = Field(..., description="ID of the user fetching agent results")

class FetchSimilarResultsForm(BaseModel):
    protocol_id: int = Field(..., description="ID of the protocol to fetch similar results for")
    user_id: int = Field(..., description="ID of the user fetching similar results")
    query: str = Field(..., description="Query to fetch similar results from the knowledge base")
    k: int = Field(5, description="Number of similar results to fetch")



async def handler_create_context(form: CreateContextForm, db: DBSession):
    """
    Creates context for a protocol by processing selected sources and updating knowledge base.
    """
    try:
        logger.info(f"Creating context for protocol {form.protocol_id} with sources {form.source_ids}")
        start_time = time.time()
        
        knowledge_base_service = KnowledgeBaseService(
            db, KnowledgeBaseDeps(user_id=form.user_id, protocol_id=form.protocol_id)
        )
        
        # Fetch records that are affected by the source_ids
        stmt = select(KnowledgeBaseAgentResults).where(
            KnowledgeBaseAgentResults.protocol_id == form.protocol_id,
            or_(KnowledgeBaseAgentResults.in_kb.is_(True), KnowledgeBaseAgentResults.id.in_(form.source_ids))
        )
        result = await db.execute(stmt)
        records = result.scalars().all()
        
        if not records:
            raise HTTPException(status_code=404, detail="No records found")
        
        records_to_process = [record for record in records if record.id in form.source_ids]
        records_to_remove = [record for record in records if record.id not in form.source_ids]
        records_in_kb = [record for record in records_to_process if record.in_kb]
        print(f"Records to process: {len(records_to_process)}, Records to remove: {len(records_to_remove)}")
        
        # Check if all selected sources are already in KB and no records need to be removed
        if len(records_to_remove) == 0 and len(records_in_kb) == len(records_to_process):
            logger.info("All selected sources are already in the knowledge base and no changes needed")
            return StandardResponse(status=ResponseStatus.SUCCESS, data=None, message="All selected sources are already in the knowledge base")
        
        if len(records_to_remove) == 0:
            logger.info("No records to remove from the knowledge base")
        # Generate summaries for new URLs
        urls = [record.url for record in records_to_process if record.summary is None]
        summaries = {}
        embeddings = {}
        
        if urls:
            logger.info(f"Generating summaries for {len(urls)} URLs")
            summaries = knowledge_base_service.batch_summary(urls)
            
            # Generate embeddings for summaries
            logger.info("Loading embeddings model")
            embeddings = knowledge_base_service.embedder.get_text_embeddings(list(summaries.values()))
        else:
            logger.info("No new URLs to summarize")
        
        # Process records
        for record in tqdm(records, desc="Processing records"):
            if record in records_to_process:
                # Update record with summary and embedding
                if record.url in summaries:
                    summary = summaries.get(record.url, "")
                    record.summary = summary
                    
                    if summary in embeddings:
                        stmt = insert(KnowledgeBaseEmbeddings).values(
                            protocol_id=form.protocol_id,
                            content_token_length=embeddings[summary]["token_length"],
                            embeddings=embeddings[summary]["embedding"]
                        ).returning(KnowledgeBaseEmbeddings.id)
                        
                        row = await db.execute(stmt)
                        record.embedding_id = row.scalar_one_or_none()
                
                record.in_kb = True
            else:
                record.in_kb = False
        
        await db.commit()
        
        elapsed_time = time.time() - start_time
        logger.info(f"Context created in {elapsed_time:.2f} seconds")
        
        message = f"Context created successfully for protocol {form.protocol_id} with {len(records_to_process)} sources"
        if records_to_remove:
            message += f", removed {len(records_to_remove)} sources from the knowledge base"
            
        return StandardResponse(status=ResponseStatus.SUCCESS, data=None, message=message)

    except Exception as e:
        logger.error(f"Error creating context: {e}")
        raise HTTPException(status_code=500, detail="Internal Server Error")
    




async def handler_fetch_agent_results(form: FetchAgentResultsForm, db: DBSession
) -> List[KnowledgeBaseAgentResults]:
    """
    Fetches agent results for a given protocol ID.
    """
    try:
        
        logger.info(f"Fetching agent results for protocol {form.protocol_id}")
        

        stmt = select(KnowledgeBaseAgentResults).where(
            KnowledgeBaseAgentResults.protocol_id == form.protocol_id
        )
        result = await db.execute(stmt)
        records = result.scalars().all()
        # Convert SQLAlchemy objects to JSON-serializable format
        records_json = [
            {
            "id": record.id,
            "protocol_id": record.protocol_id,
            "title": record.title,
            "date": record.date.isoformat() if record.date else None,
            "url": record.url,
            "in_kb": record.in_kb,
            }
            for record in records
        ]
        records = records_json
        
        if not records:
            raise HTTPException(status_code=404, detail="No agent results found for this protocol")
        
        return records

    except Exception as e:
        logger.error(f"Error fetching agent results: {e}")
        raise HTTPException(status_code=500, detail="Internal Server Error")

async def handler_fetch_similar_results(form: FetchSimilarResultsForm, db: DBSession) -> List[Dict[str, Any]]:
    """
    Fetches similar results from the knowledge base using a query.
    """
    try:
        logger.info(f"Fetching similar results for query: {form.query}")
        knowledge_base_deps = KnowledgeBaseDeps(user_id=form.user_id, protocol_id=form.protocol_id)
        knowledge_base_service = KnowledgeBaseService(db, knowledge_base_deps=knowledge_base_deps)

        similar_results = await knowledge_base_service.fetch_similar_results(form.query, form.k)

        if not similar_results:
            raise HTTPException(status_code=404, detail="No similar results found")
        
        return similar_results

    except Exception as e:
        logger.error(f"Error fetching similar results: {e}")
        raise HTTPException(status_code=500, detail="Internal Server Error while fetching similar results")

async def handler_create_knowledge_base(form: CreateKnowledgeBaseForm, db: DBSession):
    """
    Creates a knowledge base for a protocol by running a knowledge agent with the provided query.
    """
    try:
        logger.info(f"Creating knowledge base for protocol {form.protocol_id} with query: {form.query}")
        knowledge_base_deps = KnowledgeBaseDeps(user_id=form.user_id, protocol_id=form.protocol_id)
        knowledge_base_service = KnowledgeBaseService(db, knowledge_base_deps=knowledge_base_deps)

        response = await knowledge_base_service.fetch_knowledge_base(form.query)

        if not response:
            raise HTTPException(status_code=404, detail="No results found for the query")

        return StandardResponse(status=ResponseStatus.SUCCESS, data=response.output, message="Knowledge base created successfully")

    except Exception as e:
        logger.error(f"Error creating knowledge base: {e}")
        raise HTTPException(status_code=500, detail="Internal Server Error while creating knowledge base")

    
if __name__ == "__main__":

    from common.utils.utils_test import test_handler

    os.environ['TYPE'] = 'portal'
    os.environ['STAGE'] = 'dev'

    # request = CreateKnowledgeBaseForm(
    #     protocol_id=5,
    #     user_id=1,
    #     query="I need to understand the landscape of SGLT2 inhibitors in cardiovascular diseases, especially any existing data on empagliflozin in heart failure or atherosclerosis. Also find similar 505(b)(2) successful applications.",
    # )
    # result = test_handler(handler_create_knowledge_base, request, stage='dev')

    # request = CreateContextForm(
    #     protocol_id=5,
    #     user_id=1,
    #     source_ids=[98,97]
    # )
    # result = test_handler(handler_create_context, request, stage='dev')
    # print(result)

    # request = FetchAgentResultsForm(
    #     protocol_id=5,
    #     user_id=1
    # )
    # result = test_handler(handler_fetch_agent_results, request, stage='dev')
    # print(result)

    request = FetchSimilarResultsForm(
        protocol_id=5,
        user_id=1,
        query="SGLT2 inhibitors in cardiovascular diseases",
        k=4
    )
    result = test_handler(handler_fetch_similar_results, request, stage='dev')
    print(result)
