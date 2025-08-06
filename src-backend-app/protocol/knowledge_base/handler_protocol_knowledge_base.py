import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
import os
from sqlalchemy import select , insert, or_
import hashlib

import json
from protocol.utils.utils_knowledge_base import KnowledgeBaseService, KnowledgeSearchResult
from common.models.protocol.knowledge_base_models import KnowledgeBaseDeps
from fastapi import HTTPException
from tqdm import tqdm
from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.knowledge_base import (
    KnowledgeBaseAgentResults,
    KnowledgeBaseEmbeddings,
)
from embed import StellaTextEmbedder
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
            with open("summaries.json", "w") as f:
                json.dump(summaries, f)
            
            # Generate embeddings for summaries
            logger.info("Loading embeddings model")
            embedder = StellaTextEmbedder()
            embeddings = embedder.get_text_embeddings(list(summaries.values()))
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
    



if __name__ == "__main__":

    from common.utils.utils_test import test_handler

    os.environ['TYPE'] = 'portal'
    os.environ['STAGE'] = 'dev'
    # request = CreateKnowledgeBaseForm(
    #     protocol_id=5,
    #     user_id=1,
    #     query="I need to understand the landscape of SGLT2 inhibitors in cardiovascular diseases, especially any existing data on empagliflozin in heart failure or atherosclerosis. Also find similar 505(b)(2) successful applications.",
    # )
    # result = test_handler(handler,request, stage='dev')

    request = CreateContextForm(
        protocol_id=5,
        user_id=1,
        source_ids=[8,9]
    )
    result = test_handler(handler_create_context, request, stage='dev')
    print(result)