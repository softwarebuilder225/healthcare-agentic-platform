import logging
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
import os
from sqlalchemy import select
import hashlib
from protocol.utils.utils_knowledge_base import KnowledgeBaseService, KnowledgeSearchResult
from common.models.protocol.knowledge_base_models import KnowledgeBaseDeps
from fastapi import HTTPException
from tqdm import tqdm
from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.knowledge_base import (
    KnowledgeBaseAgentResults,
    KnowledgeBaseContext
)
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




async def handler_create_context(form:CreateContextForm, db: DBSession):
    try:
        knowledge_base_service = KnowledgeBaseService(db, KnowledgeBaseDeps(user_id=form.user_id, protocol_id=form.protocol_id))
        stmt = select(KnowledgeBaseAgentResults).where(
            KnowledgeBaseAgentResults.protocol_id == form.protocol_id,
            KnowledgeBaseAgentResults.id.in_(form.source_ids)
        )
        result = await db.execute(stmt)
        records = result.scalars().all()
        if not records:
            raise HTTPException(status_code=404, detail="No records found")
        urls = [record.url for record in records]
        results = knowledge_base_service.batch_urls_to_markdown(urls)
        for records in tqdm(records, desc="Processing records"):
            if records.url not in results:
                logger.warning(f"No markdown content found for URL: {records.url}")
                continue
            
            # Update the record with the markdown content
            records.content = results[records.url]
        await db.commit()

        context = list(results.values())
        
        hash_key = hashlib.sha256(''.join(urls).encode()).hexdigest()

        stmt = select(KnowledgeBaseContext).where(
            KnowledgeBaseContext.content_hash == hash_key
        )
        result = await db.execute(stmt)
        existing_context = result.scalar_one_or_none()
        if existing_context:
            return StandardResponse(status=ResponseStatus.SUCCESS, data=None, message="Context already exists")
        # Create new context

        summary_context = await knowledge_base_service._generate_knowledge_summary(context)
        new_context = KnowledgeBaseContext(
            protocol_id=form.protocol_id,
            content=summary_context.output,
            content_hash=hash_key
        )
        db.add(new_context)
        await db.commit()
        return StandardResponse(status=ResponseStatus.SUCCESS, data=None, message="Context created successfully")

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
        source_ids=[1,2,3]
    )
    result = test_handler(handler_create_context, request, stage='dev')
    print(result)