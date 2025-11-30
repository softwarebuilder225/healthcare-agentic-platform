import logging
import traceback
import time
import hashlib
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, insert, update, and_
from sqlalchemy.dialects.postgresql import insert
from tqdm import tqdm
from fastapi import HTTPException

from my_trials._util.utils_knowledge_base import KnowledgeBaseHelper, sanitize_text, generate_source_id_from_url
from my_trials._util.util_openai_embed import OpenAIEmbedder
from common.models.protocol.knowledge_base_models import KnowledgeBaseDeps
from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.my_trials import MyTrialsDeliverables
from common.sqlalchemy_models.my_trials._general.enum import KnowledgeBaseType, KnowledgeBaseScope

from common.sqlalchemy_models.my_trials._general.knowledge_base import (
    KnowledgeBaseResearchAgentResults,
    KnowledgeBaseResearchAgent,
    KnowledgeBaseResearchAgentEmbedding,
    KnowledgeBase
)


logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class AddAgentResultsToKBForm(BaseModel):
    """Form for adding selected agent results to knowledge base."""
    deliverable_id      : int = Field(..., description="Deliverable ID to add sources to")
    conversation_id     : int = Field(..., description="Conversation ID to get agent results from")
    agent_result_ids    : List[int] = Field(..., description="List of agent result IDs to add to knowledge base")
    
    org_id              : Optional[int] = Field(None, description="Organization ID")
    user_id             : Optional[int] = Field(None, description="ID of user making the request")

    model_config = {
        "json_schema_extra": {
            "example": {
                "deliverable_id": 2,
                "conversation_id": 6,
                "agent_result_ids": [45, 46, 47],
                "user_id": 1,
                "org_id": 1
            }
        }
    }


class AddAgentResultsToKBResponse(BaseModel):
    """Response model for adding agent results to knowledge base"""
    deliverable_id          : int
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
        # Verify deliverable exists and belongs to organization
        deliverable_query = select(MyTrialsDeliverables).where(
            MyTrialsDeliverables.id == form.deliverable_id,
            MyTrialsDeliverables.org_id == form.org_id
        )
        deliverable_result = await db.execute(deliverable_query)
        deliverable = deliverable_result.scalar_one_or_none()
        
        if not deliverable:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="Deliverable not found or access denied",
                data=None
            )
        
        logger.info(f"Adding agent results {form.agent_result_ids} to knowledge base for deliverable {form.deliverable_id}")
        start_time = time.time()

        # Step 1: Fetch selected agent results
        agent_results_query = select(KnowledgeBaseResearchAgentResults).where(
            KnowledgeBaseResearchAgentResults.deliverable_id == form.deliverable_id,
            KnowledgeBaseResearchAgentResults.conversation_id == form.conversation_id,
            KnowledgeBaseResearchAgentResults.id.in_(form.agent_result_ids)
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
        
        # Step 2: Check which sources already exist in KnowledgeBaseResearchAgent content table
        agent_urls = [ar.url for ar in agent_results]
        
        # Check existing research agent content by URL hash
        url_hashes = [hashlib.sha256(url.encode('utf-8')).hexdigest()[:64] for url in agent_urls]
        existing_research_content_query = select(KnowledgeBaseResearchAgent).where(
            KnowledgeBaseResearchAgent.source_id_hash.in_(url_hashes)
        )
        existing_research_content_result = await db.execute(existing_research_content_query)
        existing_research_content = existing_research_content_result.scalars().all()
        
        # Create mapping of URL hash to content entries
        existing_url_to_content = {rc.source_id_hash: rc for rc in existing_research_content}
        
        # Step 3: Check which of these are already linked to this deliverable via KnowledgeBase
        existing_content_ids = [rc.id for rc in existing_research_content]
        existing_kb_query = select(KnowledgeBase).where(
            KnowledgeBase.deliverable_id == form.deliverable_id,
            KnowledgeBase.kb_research_agent_id.in_(existing_content_ids)
        )
        existing_kb_result = await db.execute(existing_kb_query)
        existing_kb_entries = existing_kb_result.scalars().all()
        
        # Create mapping of research content ID to KB entry
        existing_content_to_kb = {kb.kb_research_agent_id: kb for kb in existing_kb_entries}
        
        # Separate into existing vs new sources
        existing_protocol_links = []  # Already linked to this deliverable
        existing_content_new_links = []  # Content exists but not linked to this deliverable
        new_sources = []  # Completely new content
        
        for agent_result in agent_results:
            url_hash = hashlib.sha256(agent_result.url.encode('utf-8')).hexdigest()[:64]
            
            if url_hash in existing_url_to_content:
                research_content = existing_url_to_content[url_hash]
                if research_content.id in existing_content_to_kb:
                    # Already linked to this deliverable - just activate
                    existing_protocol_links.append((agent_result, existing_content_to_kb[research_content.id], research_content))
                else:
                    # Content exists but not linked to this deliverable - create link
                    existing_content_new_links.append((agent_result, research_content))
            else:
                # Completely new content
                new_sources.append(agent_result)
        
        logger.info(f"Found {len(existing_protocol_links)} existing protocol links, {len(existing_content_new_links)} existing content needing new links, and {len(new_sources)} completely new sources")
        
        # Initialize knowledge base service and embedder for new sources
        if new_sources or existing_content_new_links:
            knowledge_base_service = KnowledgeBaseHelper(
                db, KnowledgeBaseDeps(user_id=form.user_id, deliverable_id=form.deliverable_id)
            )
            embedder = OpenAIEmbedder()
        
        # Step 3: Handle existing protocol links - just activate them
        existing_activated = 0
        if existing_protocol_links:
            existing_kb_ids = [kb.id for _, kb, _ in existing_protocol_links]
            agent_result_ids_to_update = [ar.id for ar, _, _ in existing_protocol_links]
            
            # Activate existing knowledge base entries
            await db.execute(
                update(KnowledgeBase)
                .where(KnowledgeBase.id.in_(existing_kb_ids))
                .values(is_active=True)
            )
            
            # Update agent results to mark as in_kb
            await db.execute(
                update(KnowledgeBaseResearchAgentResults)
                .where(KnowledgeBaseResearchAgentResults.id.in_(agent_result_ids_to_update))
                .values(in_kb=True)
            )
            
            existing_activated = len(existing_protocol_links)
            logger.info(f"Activated {existing_activated} existing knowledge base protocol links")
        
        # Step 4: Handle existing content needing new protocol links
        new_links_created = 0
        if existing_content_new_links:
            logger.info(f"Creating deliverable links for {len(existing_content_new_links)} existing content entries")
            
            for agent_result, research_content in existing_content_new_links:
                try:
                    # Create KB entry linking to existing research content
                    new_kb_entry = KnowledgeBase(
                        deliverable_id=form.deliverable_id,
                        scope=KnowledgeBaseScope.GLOBAL,  # Shared content
                        type=KnowledgeBaseType.RESEARCH_AGENT,
                        kb_research_agent_id=research_content.id,
                        is_active=True,
                        tags=[],
                        notes=""
                    )
                    
                    db.add(new_kb_entry)
                    
                    # Update agent result to mark as in_kb
                    agent_result.in_kb = True
                    
                    new_links_created += 1
                    
                except Exception as e:
                    logger.error(f"Error creating protocol link for agent result {agent_result.id}: {e}")
                    continue
            
            await db.flush()
            logger.info(f"Created {new_links_created} new protocol links to existing content")
        
        # Step 5: Handle completely new sources - create content, embeddings, and KB entries
        new_kb_entries_created = 0
        summaries_generated = 0
        embeddings_created = 0
        
        if new_sources:
            logger.info(f"Processing {len(new_sources)} completely new sources")
            
            # Generate summaries for new URLs using helper
            new_urls = [ar.url for ar in new_sources]
            summaries = knowledge_base_service.batch_summary(new_urls)
            summaries_generated = len([s for s in summaries.values() if not s.startswith("Error")])
            
            # Generate embeddings for successful summaries
            successful_summaries = {url: summary for url, summary in summaries.items() 
                                  if not summary.startswith("Error")}
            embeddings_dict = {}
            if successful_summaries:
                embeddings_dict = embedder.get_text_embeddings(list(successful_summaries.values()))
                logger.info(f"Generated embeddings for {len(embeddings_dict)} summaries")
            
            # Process each new source
            for agent_result in tqdm(new_sources, desc="Creating knowledge base entries"):
                try:
                    # Sanitize data using shared utility functions
                    clean_title = sanitize_text(agent_result.title)
                    clean_url = sanitize_text(agent_result.url)
                    
                    # Calculate hashes for deduplication
                    source_id_hash = hashlib.sha256(clean_url.encode('utf-8')).hexdigest()[:64]
                    
                    # Only create if we have a successful summary
                    if agent_result.url not in successful_summaries:
                        logger.warning(f"Skipping {agent_result.url} - no valid summary")
                        continue
                    
                    summary_text = successful_summaries[agent_result.url]
                    source_content_hash = hashlib.sha256(summary_text.encode('utf-8')).hexdigest()[:64]
                    
                    # Create Research Agent content entry (shared across all protocols)
                    new_research_content = KnowledgeBaseResearchAgent(
                        source_id_hash=source_id_hash,
                        source_url=clean_url,
                        source_content_hash=source_content_hash,
                        content=None,  # Raw content not available from agent results
                        summary=summary_text,
                        title=clean_title,
                        additional_metadata={
                            "conversation_id": form.conversation_id,
                            "agent_result_id": agent_result.id,
                            "added_by_user": form.user_id
                        }
                    )
                    
                    db.add(new_research_content)
                    await db.flush()  # Get the ID
                    
                    # Create embedding for the summary
                    embedding_data = embeddings_dict[summary_text]
                    new_embedding = KnowledgeBaseResearchAgentEmbedding(
                        kb_research_agent_id=new_research_content.id,
                        embedding_type='summary',
                        chunk_index=None,
                        text_content=summary_text,
                        content_token_length=embedding_data["token_length"],
                        embedding=embedding_data["embedding"]
                    )
                    
                    db.add(new_embedding)
                    embeddings_created += 1
                    
                    # Create KB entry linking deliverable to this research content
                    new_kb_entry = KnowledgeBase(
                        deliverable_id=form.deliverable_id,
                        scope=KnowledgeBaseScope.GLOBAL,  # Shared content
                        type=KnowledgeBaseType.RESEARCH_AGENT,
                        kb_research_agent_id=new_research_content.id,
                        is_active=True,
                        tags=[],
                        notes=""
                    )
                    
                    db.add(new_kb_entry)
                    
                    # Update agent result to mark as in_kb
                    agent_result.in_kb = True
                    
                    new_kb_entries_created += 1
                    
                except Exception as e:
                    logger.error(f"Error processing agent result {agent_result.id}: {e}")
                    traceback.print_exc()
                    continue
        
        # Commit all changes
        await db.commit()
        
        elapsed_time = time.time() - start_time
        logger.info(f"Agent results added to knowledge base in {elapsed_time:.2f} seconds")
        
        # Calculate total sources created/linked
        total_sources_added = existing_activated + new_links_created + new_kb_entries_created
        
        # Create response data
        response_data = AddAgentResultsToKBResponse(
            deliverable_id=form.deliverable_id,
            conversation_id=form.conversation_id,
            agent_results_processed=len(agent_results),
            existing_sources_activated=existing_activated + new_links_created,  # Combined reactivation + new links
            new_sources_created=new_kb_entries_created,
            summaries_generated=summaries_generated,
            embeddings_created=embeddings_created,
            processing_time_seconds=elapsed_time
        )
        
        message = f"Successfully processed {len(agent_results)} agent results: {existing_activated} existing links activated, {new_links_created} new protocol links created, {new_kb_entries_created} completely new sources created"
        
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


    from common.utils.utils_test import test_handler
    from common.llm.config import initialize_llm_config
    
    initialize_llm_config()


    request = AddAgentResultsToKBForm(
        deliverable_id=1,
        conversation_id=6,
        agent_result_ids=[260, 261, 262],
        user_id=1,
        org_id=1
    )
    
    result = test_handler(handler, request, stage='dev')
    print(result)