import logging
import traceback
import time
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, insert, update, and_
from sqlalchemy.dialects.postgresql import insert
from tqdm import tqdm
from fastapi import HTTPException

from protocol.knowledge_base.research_agent.knowledge_base_helper_functions import KnowledgeBaseHelper
from common.models.protocol.knowledge_base_models import KnowledgeBaseDeps
from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.protocol.my_protocol import MyProtocol
from common.sqlalchemy_models.protocol.enum import KnowledgeBaseType, KnowledgeBaseScope

from common.sqlalchemy_models.protocol.knowledge_base import (
    KnowledgeBaseAgentResults,
    KnowledgeBaseEmbeddings,
    KnowledgeBase,
    KnowledgeBaseContent
)


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class AddAgentResultsToKBForm(BaseModel):
    """Form for adding selected agent results to knowledge base."""
    protocol_id         : int = Field(..., description="Protocol ID to add sources to")
    conversation_id     : int = Field(..., description="Conversation ID to get agent results from")
    agent_result_ids    : List[int] = Field(..., description="List of agent result IDs to add to knowledge base")
    
    org_id              : Optional[int] = Field(None, description="Organization ID")
    user_id             : Optional[int] = Field(None, description="ID of user making the request")

    model_config = {
        "json_schema_extra": {
            "example": {
                "protocol_id": 2,
                "conversation_id": 6,
                "agent_result_ids": [45, 46, 47],
                "user_id": 1,
                "org_id": 1
            }
        }
    }


class AddAgentResultsToKBResponse(BaseModel):
    """Response model for adding agent results to knowledge base"""
    protocol_id             : int
    conversation_id         : int
    agent_results_processed : int
    existing_sources_activated : int
    new_sources_created     : int
    summaries_generated     : int
    embeddings_created      : int
    processing_time_seconds : float


async def handler(form: AddAgentResultsToKBForm, db: DBSession) -> Dict[str, Any]:
    """
    Adds selected agent results to the knowledge base by creating new entries or activating existing ones.
    """
    try:
        # Verify protocol exists and belongs to organization
        protocol_query = select(MyProtocol).where(
            MyProtocol.id == form.protocol_id,
            MyProtocol.org_id == form.org_id
        )
        protocol_result = await db.execute(protocol_query)
        protocol = protocol_result.scalar_one_or_none()
        
        if not protocol:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Protocol not found or access denied",
                data=None
            )
        
        logger.info(f"Adding agent results {form.agent_result_ids} to knowledge base for protocol {form.protocol_id}")
        start_time = time.time()

        # Step 1: Fetch selected agent results
        agent_results_query = select(KnowledgeBaseAgentResults).where(
            KnowledgeBaseAgentResults.protocol_id == form.protocol_id,
            KnowledgeBaseAgentResults.conversation_id == form.conversation_id,
            KnowledgeBaseAgentResults.id.in_(form.agent_result_ids)
        )
        agent_results_result = await db.execute(agent_results_query)
        agent_results = agent_results_result.scalars().all()
        
        if not agent_results:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="No agent results found for the specified IDs",
                data=None
            )
        
        logger.info(f"Found {len(agent_results)} agent results to process")
        
        # Step 2: Check which sources already exist in knowledge base
        agent_urls = [ar.url for ar in agent_results]
        existing_kb_query = select(KnowledgeBase).where(
            KnowledgeBase.protocol_id == form.protocol_id,
            KnowledgeBase.source_url.in_(agent_urls)
        )
        existing_kb_result = await db.execute(existing_kb_query)
        existing_kb_entries = existing_kb_result.scalars().all()
        
        # Create mapping of existing URLs to KB entries
        existing_urls = {kb.source_url: kb for kb in existing_kb_entries}
        
        # Separate into existing vs new sources
        existing_sources = []
        new_sources = []
        
        for agent_result in agent_results:
            if agent_result.url in existing_urls:
                existing_sources.append((agent_result, existing_urls[agent_result.url]))
            else:
                new_sources.append(agent_result)
        
        logger.info(f"Found {len(existing_sources)} existing sources and {len(new_sources)} new sources")
        
        # Initialize knowledge base service for new sources
        if new_sources:
            knowledge_base_service = KnowledgeBaseHelper(
                db, KnowledgeBaseDeps(user_id=form.user_id, protocol_id=form.protocol_id)
            )
        
        # Step 3: Handle existing sources - activate them
        existing_activated = 0
        if existing_sources:
            existing_kb_ids = [kb.id for _, kb in existing_sources]
            agent_result_ids_to_update = [ar.id for ar, _ in existing_sources]
            
            # Activate existing knowledge base entries
            await db.execute(
                update(KnowledgeBase)
                .where(KnowledgeBase.id.in_(existing_kb_ids))
                .values(is_active=True)
            )
            
            # Update agent results to mark as in_kb
            await db.execute(
                update(KnowledgeBaseAgentResults)
                .where(KnowledgeBaseAgentResults.id.in_(agent_result_ids_to_update))
                .values(in_kb=True)
            )
            
            existing_activated = len(existing_sources)
            logger.info(f"Activated {existing_activated} existing knowledge base entries")
        
        # Step 4: Handle new sources - create KB entries, summaries, and embeddings
        new_kb_entries_created = 0
        summaries_generated = 0
        embeddings_created = 0
        
        if new_sources:
            logger.info(f"Processing {len(new_sources)} new sources")
            
            # Generate summaries for new URLs using helper
            new_urls = [ar.url for ar in new_sources]
            summaries = knowledge_base_service.batch_summary(new_urls)
            summaries_generated = len([s for s in summaries.values() if not s.startswith("Error")])
            
            # Generate embeddings for successful summaries
            successful_summaries = {url: summary for url, summary in summaries.items() 
                                  if not summary.startswith("Error")}
            embeddings = {}
            if successful_summaries:
                embeddings = knowledge_base_service.embedder.get_text_embeddings(list(successful_summaries.values()))
                logger.info(f"Generated embeddings for {len(embeddings)} summaries")
            
            # Process each new source
            for agent_result in tqdm(new_sources, desc="Creating knowledge base entries"):
                try:
                    # Sanitize data using helper
                    clean_title = knowledge_base_service._sanitize_text(agent_result.title)
                    clean_url = knowledge_base_service._sanitize_text(agent_result.url)
                    source_id = knowledge_base_service.generate_source_id_from_url(agent_result.url)
                    
                    # Create knowledge base entry
                    new_kb_entry = KnowledgeBase(
                        protocol_id=form.protocol_id,
                        scope=KnowledgeBaseScope.PROTOCOL,
                        type=KnowledgeBaseType.RESEARCH_AGENT,
                        source_id=source_id,
                        source_type="research_agent",
                        title=clean_title,
                        source_url=clean_url,
                        is_active=True,
                        research_context={
                            "conversation_id": form.conversation_id, 
                            "agent_result_id": agent_result.id,
                            "added_by_user": form.user_id
                        },
                        tags=[],
                        notes=""
                    )
                    
                    db.add(new_kb_entry)
                    await db.flush()  # Get the ID
                    
                    # Create content and embedding if summary exists and is successful
                    if agent_result.url in successful_summaries:
                        summary_text = successful_summaries[agent_result.url]
                        
                        # Create embedding
                        embedding_data = embeddings[summary_text]
                        new_embedding = KnowledgeBaseEmbeddings(
                            knowledge_base_id=new_kb_entry.id,
                            content_token_length=embedding_data["token_length"],
                            embeddings=embedding_data["embedding"]
                        )
                        
                        db.add(new_embedding)
                        await db.flush()  # Get the embedding ID
                        
                        # Create content entry
                        new_content = KnowledgeBaseContent(
                            knowledge_base_id=new_kb_entry.id,
                            content=None,  # Raw content not available from agent results
                            summary=summary_text,
                            structured_data={},
                            embedding_id=new_embedding.id
                        )
                        
                        db.add(new_content)
                        embeddings_created += 1
                    
                    # Update agent result to mark as in_kb
                    agent_result.in_kb = True
                    
                    new_kb_entries_created += 1
                    
                except Exception as e:
                    logger.error(f"Error processing agent result {agent_result.id}: {e}")
                    continue
        
        # Commit all changes
        await db.commit()
        
        elapsed_time = time.time() - start_time
        logger.info(f"Agent results added to knowledge base in {elapsed_time:.2f} seconds")
        
        # Create response data
        response_data = AddAgentResultsToKBResponse(
            protocol_id=form.protocol_id,
            conversation_id=form.conversation_id,
            agent_results_processed=len(agent_results),
            existing_sources_activated=existing_activated,
            new_sources_created=new_kb_entries_created,
            summaries_generated=summaries_generated,
            embeddings_created=embeddings_created,
            processing_time_seconds=elapsed_time
        )
        
        message = f"Successfully processed {len(agent_results)} agent results: {existing_activated} existing sources activated, {new_kb_entries_created} new sources created"
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            data=response_data.model_dump(),
            message=message
        )
    
    except Exception as e:
        logger.error(f"Error adding agent results to knowledge base: {e}")
        traceback.print_exc()
        await db.rollback()
        raise HTTPException(status_code=500, detail="Internal Server Error while adding agent results to knowledge base")


if __name__ == "__main__":
    import os
    os.environ['TYPE'] = 'portal'
    os.environ['STAGE'] = 'dev'

    from common.utils.utils_test import test_handler
    from common.llm.config import initialize_llm_config
    
    initialize_llm_config()


    request = AddAgentResultsToKBForm(
        protocol_id=1,
        conversation_id=6,
        agent_result_ids=[260, 261, 262],
        user_id=1,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)