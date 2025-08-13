import logging
import traceback
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
import os
import json
from sqlalchemy import select , insert, or_,cast, String, update
from protocol.utils.utils_knowledge_base import KnowledgeBaseService
from protocol._agents.agent_knowledge_base import KnowledgeBaseAgent,SectionAgentDeps
from protocol.knowledge_base.kb_helper_func import KnowledgeBaseHelper
from common.models.protocol.knowledge_base_models import KnowledgeBaseDeps,KnowledgeSearchResult
from fastapi import HTTPException
from tqdm import tqdm
from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.knowledge_base import (
    KnowledgeBaseAgentResults,
    KnowledgeBaseEmbeddings,
    KnowledgeBase,
    KnowledgeBaseContent
)
import time 
from sqlalchemy.dialects.postgresql import insert


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

# Pydantic models for validating and parsing API request data.
# Using inheritance keeps code DRY and consistent.

class BaseKnowledgeBaseForm(BaseModel):
    """Common fields for all knowledge base forms."""
    protocol_id: Optional[int] = Field(None, description="Protocol ID")
    user_id: Optional[int] = Field(None, description="User ID")

class CreateKnowledgeBaseForm(BaseKnowledgeBaseForm):
    """Form for creating a knowledge base entry."""
    query: str = Field(..., description="Search query")

class CreateContextForm(BaseKnowledgeBaseForm):
    """Form for creating context from selected sources."""
    source_ids: List[int] = Field(..., description="Source IDs")

class FetchingKnowledgeBaseForm(BaseKnowledgeBaseForm):
    """Form for fetching agent results for a protocol."""
    protocol_id: int = Field(..., description="Protocol ID (required)")

class FetchConversationAgentResultsForm(FetchingKnowledgeBaseForm):
    """Form for fetching agent results for a conversation."""
    conversation_id: int = Field(..., description="Conversation ID")

class FetchSimilarResultsForm(BaseKnowledgeBaseForm):
    """Form for fetching similar results."""
    query: str = Field(..., description="Search query")
    k: int = Field(5, description="Number of results")
    min_similarity: int = Field(50, description="Minimum similarity percentage (0-100)")



async def handler_create_context(form: CreateContextForm, db: DBSession):
    """
    Creates context for a protocol by processing selected sources and updating knowledge base.
    """
    try:
        logger.info(f"Creating context for protocol {form.protocol_id} with sources {form.source_ids}")
        start_time = time.time()
        
        knowledge_base_service = KnowledgeBaseHelper(
            db, KnowledgeBaseDeps(user_id=form.user_id, protocol_id=form.protocol_id)
        )
        
        # Fetch records that are affected by the source_ids
        # Use outerjoin to fetch all KnowledgeBase records and any matching KnowledgeBaseContent (if exists)
        stmt = (
            select(KnowledgeBase.id,
                   KnowledgeBase.source_url,
                   KnowledgeBase.is_active, 
                   KnowledgeBaseContent.summary,
                   KnowledgeBaseContent.embedding_id
                   )
            .outerjoin(KnowledgeBaseContent, KnowledgeBase.id == KnowledgeBaseContent.knowledge_base_id)
            .where(
            KnowledgeBase.protocol_id == form.protocol_id,
            or_(KnowledgeBase.is_active.is_(True), KnowledgeBase.id.in_(form.source_ids))
            )
        )
        result = await db.execute(stmt)
        records = result.fetchall()
        print(records)

        if not records:
            return StandardResponse(status=ResponseStatus.ERROR, data=None, message="No records found")

        records_to_process = [record for record in records if record.id in form.source_ids]
        records_to_remove = [record for record in records if record.id not in form.source_ids]
        records_in_kb = [record for record in records_to_process if record.is_active]
        print(f"Records to process: {len(records_to_process)}, Records to remove: {len(records_to_remove)}")
        
        # Check if all selected sources are already in KB and no records need to be removed
        if len(records_to_remove) == 0 and len(records_in_kb) == len(records_to_process):
            logger.info("All selected sources are already in the knowledge base and no changes needed")
            return StandardResponse(status=ResponseStatus.SUCCESS, data=None, message="All selected sources are already in the knowledge base")
        
        if len(records_to_remove) == 0:
            logger.info("No records to remove from the knowledge base")
        # Generate summaries for new URLs
        urls = [record.source_url for record in records_to_process if record.summary is None]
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
        
        # --- Step 1: Prepare containers for batch operations ---
        new_contents = []  # To store new KnowledgeBaseContent objects
        activate_ids = []  # IDs to activate
        deactivate_ids = []  # IDs to deactivate

        # --- Step 2: Process each record ---
        for record in tqdm(records, desc="Processing records"):
            # If the record is selected for processing
            if record in records_to_process:
                # If this source needs a new summary and embedding
                if record.source_url in summaries:
                    # Insert embedding and get its ID
                    embedding_data = embeddings[summaries[record.source_url]]
                    embedding_stmt = insert(KnowledgeBaseEmbeddings).values(
                    knowledge_base_id=record.id,
                    content_token_length=embedding_data["token_length"],
                    embeddings=embedding_data["embedding"]
                    ).returning(KnowledgeBaseEmbeddings.id)
                    embedding_result = await db.execute(embedding_stmt)
                    embedding_id = embedding_result.scalar_one_or_none()

                    # Prepare new KnowledgeBaseContent entry
                    new_contents.append(
                    KnowledgeBaseContent(
                        knowledge_base_id=record.id,
                        summary=summaries[record.source_url],
                        embedding_id=embedding_id
                    )
                    )
            activate_ids.append(record.id)

        # If the record should be deactivated
        if record in records_to_remove:
            deactivate_ids.append(record.id)

        # --- Step 3: Bulk insert new KnowledgeBaseContent entries ---
        if new_contents:
            # Convert ORM objects to dicts for bulk insert
            content_dicts = [
            {
                "knowledge_base_id": content.knowledge_base_id,
                "summary": content.summary,
                "embedding_id": content.embedding_id
            }
            for content in new_contents
            ]
            await db.execute(insert(KnowledgeBaseContent).values(content_dicts))

        # --- Step 4: Bulk update KnowledgeBase activation status ---
        if activate_ids:
            await db.execute(
            update(KnowledgeBase)
            .where(KnowledgeBase.id.in_(activate_ids))
            .values(is_active=True)
            )
        if deactivate_ids:
            await db.execute(
            update(KnowledgeBase)
            .where(KnowledgeBase.id.in_(deactivate_ids))
            .values(is_active=False)
            )

        await db.commit()
        
        elapsed_time = time.time() - start_time
        logger.info(f"Context created in {elapsed_time:.2f} seconds")
        
        message = f"Context created successfully for protocol {form.protocol_id} with {len(records_to_process)} sources"
        if records_to_remove:
            message += f", removed {len(records_to_remove)} sources from the knowledge base"
            
        return StandardResponse(status=ResponseStatus.SUCCESS, data=None, message=message)

    except Exception as e:
        logger.error(f"Error creating context: {e}")
        traceback.print_exc()
        return StandardResponse(status=ResponseStatus.ERROR, message="Error creating context", data=None)

async def handler_fetch_conversation_agent_results(form: FetchConversationAgentResultsForm, db: DBSession) -> List[Dict[str, Any]]:
    """
    Fetches agent results for a given protocol ID.
    """
    try:

        logger.info(f"Fetching agent results for protocol {form.protocol_id} and conversation {form.conversation_id}")


        stmt = (
            select(KnowledgeBaseAgentResults, KnowledgeBase)
            .join(
                KnowledgeBase,
                KnowledgeBase.source_url == KnowledgeBaseAgentResults.url,
            )
            .where(
                KnowledgeBaseAgentResults.protocol_id == form.protocol_id,
                KnowledgeBaseAgentResults.conversation_id == form.conversation_id
            )
        )
        result = await db.execute(stmt)
        records = result.fetchall()

        records_json = [
            {
                "id": kb.id,
                "protocol_id": kb.protocol_id,
                "title": agent_result.title,
                "date": agent_result.date.isoformat() if agent_result.date else None,
                "url": agent_result.url,
                "is_active": kb.is_active,
            }
            for agent_result, kb in records
        ]
        records = records_json
        
        if not records:
            return StandardResponse(status=ResponseStatus.ERROR, message="No agent results found for this protocol", data=None)
        
        return StandardResponse(status=ResponseStatus.SUCCESS, data=records, message="Agent results fetched successfully").model_dump()

    except Exception as e:
        logger.error(f"Error fetching agent results: {e}")
        return StandardResponse(status=ResponseStatus.ERROR, message="Error fetching agent results", data=None)

async def handler_fetch_knowledge_base(form: FetchingKnowledgeBaseForm, db: DBSession) -> List[Dict[str, Any]]:
    """
    Fetches agent results for a given protocol ID.
    """
    try:
        
        logger.info(f"Fetching agent results for protocol {form.protocol_id}")
        
        stmt = (
            select(KnowledgeBase) 
            .where(
                KnowledgeBase.protocol_id == form.protocol_id,
                KnowledgeBase.is_active.is_(True)
            )
        )
        result = await db.execute(stmt)

        records = result.scalars().all()

        # Convert SQLAlchemy objects to JSON-serializable format
        records_json = [
            {
                "id": kb.id,
                "protocol_id": kb.protocol_id,
                "document_name": kb.title,
                "source_type": kb.source_type,
                "tags": kb.tags,
                "notes": kb.notes,
                "is_active": kb.is_active,
            }
            for kb in records
        ]
        records = records_json
        
        if not records:
            return StandardResponse(status=ResponseStatus.ERROR, message="No agent results found for this protocol", data=None)

        return StandardResponse(status=ResponseStatus.SUCCESS, data=records, message="Agent results fetched successfully").model_dump()


    except Exception as e:
        logger.error(f"Error fetching agent results: {e}")
        raise HTTPException(status_code=500, detail="Internal Server Error")

#############################################
## These are the test handlers
#############################################

async def handler_fetch_similar_results_test(form: FetchSimilarResultsForm, db: DBSession) -> List[Dict[str, Any]]:
    """
    Fetches similar results from the knowledge base using a query.
    """
    try:
        logger.info(f"Fetching similar results for query: {form.query}")
        knowledge_base_service = KnowledgeBaseService(db,form.protocol_id, form.user_id)

        similar_results = await knowledge_base_service.fetch_similar_results(form.query, form.k)

        if not similar_results:
            raise StandardResponse(status=ResponseStatus.ERROR, message="No similar results found",data=None)

        return similar_results

    except Exception as e:
        logger.error(f"Error fetching similar results: {e}")
        raise HTTPException(status_code=500, detail="Internal Server Error while fetching similar results")

async def handler_create_knowledge_base_test(form: CreateKnowledgeBaseForm, db: DBSession):
    """
    Creates a knowledge base for a protocol by running a knowledge agent with the provided query.
    """
    try:
        logger.info(f"Creating knowledge base for protocol {form.protocol_id} with query: {form.query}")
        agent  = KnowledgeBaseAgent().section_agent
        response = await agent.run(form.query, deps=SectionAgentDeps(db_session=db, protocol_id=form.protocol_id, knowledge_service=KnowledgeBaseService(db, form.protocol_id, form.user_id),conversation_id=6,section_id=6))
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
    #     query="I need to understand the landscape of SGLT2 inhibitors in cardiovascular diseases, especially any existing data on empagliflozin in heart failure or atherosclerosis. Also find similar 505(b)(2) successful applications.",
    # )
    # # Inject values like the route would do
    # request.protocol_id = 1
    # request.user_id = 1
    # result = test_handler(handler_create_knowledge_base_test, request, stage='dev')

    # request = CreateContextForm(
    #     source_ids=[102, 101]
    # )
    # # Inject values like the route would do
    # request.protocol_id = 1
    # request.user_id = 1
    # result = test_handler(handler_create_context, request, stage='dev')
    # print(result)

    # request = FetchConversationAgentResultsForm(conversation_id=5,protocol_id=1)
    # # Inject values like the route would do
    # request.user_id = 1
    # result = test_handler(handler_fetch_conversation_agent_results, request, stage='dev')
    # print(result)

    # request = FetchingKnowledgeBaseForm(protocol_id=1)
    # # Inject values like the route would do
    # request.user_id = 1
    # result = test_handler(handler_fetch_knowledge_base, request, stage='dev')
    # print(result)

    # request = FetchSimilarResultsForm(
    #     query="SGLT2 inhibitors in cardiovascular diseases",
    #     k=4
    # )
    # # Inject values like the route would do
    # request.protocol_id = 1
    # request.user_id = 1
    # result = test_handler(handler_fetch_similar_results_test, request, stage='dev')
    # print(result)
