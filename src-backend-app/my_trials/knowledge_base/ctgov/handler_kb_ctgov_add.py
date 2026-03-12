"""
Handler for adding CTGov trials to Knowledge Base

This handler:
1. Reads CTGov trial data from db_m database
2. Formats trial data into structured text blocks
3. Creates content hash for deduplication
4. Generates embeddings using AWS Bedrock Nova
5. Upserts into CtgovContent, KnowledgeBase, and their embeddings tables
"""

import logging
import hashlib
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, delete, text
from sqlalchemy.dialects.postgresql import insert

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.ctgov.ctgov_content import CtgovContent, CtgovContentEmbedding
from common.sqlalchemy_models.my_trials._main.knowledge_base import (
    KnowledgeBase,
    KnowledgeBaseEmbedding,
    KnowledgeBaseSource,
    KnowledgeBaseAssociations
)
from common.sqlalchemy_models.my_trials._main.enum import KnowledgeBaseType
from my_trials._util.util_ctgov_reader import CTGovDataReader
from common.llm.util_bedrock_embed import BedrockEmbedder

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class AddCtgovToKBForm(BaseModel):
    """Form for adding CTGov trials to knowledge base."""
    nct_ids: List[str] = Field(..., description="List of NCT IDs to add to knowledge base")
    trial_id: int = Field(..., description="Trial ID to associate the KB entries with")
    module_id: int = Field(..., description="Module ID to associate the KB entries with")
    deliverable_id: Optional[int] = Field(None, description="Deliverable ID for more granular association")
    section_id: Optional[int] = Field(None, description="Section ID for most granular association")
    user_id: Optional[int] = Field(None, description="User ID performing the action")

    model_config = {
        "json_schema_extra": {
            "example": {
                "nct_ids": ["NCT04280783", "NCT03915678"],
                "trial_id": 1,
                "module_id": 2,
                "deliverable_id": 3,
                "section_id": None,
                "user_id": 1
            }
        }
    }


def create_content_hash(content: str) -> str:
    """
    Create SHA-256 hash of content for deduplication.
    
    Args:
        content: Text content to hash
        
    Returns:
        64-character hex string
    """
    return hashlib.sha256(content.encode('utf-8')).hexdigest()


async def handler(form: AddCtgovToKBForm, db_t: DBSession, db_m: DBSession) -> StandardResponse:
    """
    Add CTGov trials to knowledge base.
    
    Process:
    1. Read trial data from db_m (ctgov schema)
    2. Format into structured text
    3. Check if content hash exists in CtgovContent
    4. If new or changed, generate embeddings and upsert
    5. Create/update KnowledgeBase entry and link via KnowledgeBaseSource
    
    Args:
        form: AddCtgovToKBForm with NCT IDs to process
        db_t: Portal database session (for my_trials schema)
        db_m: Manage database session (for ctgov schema)
        
    Returns:
        StandardResponse with processing results
    """
    try:
        if not form.nct_ids:
            return StandardResponse(
                status=ResponseStatus.ERROR,
                message="No NCT IDs provided",
                data=None
            )
        
        logger.info(f"Processing {len(form.nct_ids)} CTGov trials for knowledge base")
        
        # Initialize utilities
        ctgov_reader = CTGovDataReader(db_m)
        embedder = BedrockEmbedder()
        
        # Track results
        processed = []
        skipped = []
        errors = []
        
        for nct_id in form.nct_ids:
            try:
                logger.info(f"Processing {nct_id}...")
                
                # Step 1: Read and format trial data
                trial_data = await ctgov_reader.read_trial_data(nct_id)
                if not trial_data:
                    skipped.append({"nct_id": nct_id, "reason": "Trial data not found in database"})
                    continue
                
                formatted_text = ctgov_reader.format_trial_as_text(trial_data)
                content_hash = create_content_hash(formatted_text)
                
                # Step 2: Check CtgovContent and KB embeddings for deduplication.
                #    Skip re-embedding only when content hash matches AND KB embeddings exist.
                #    If KB embeddings are missing (partial failure), copy from CtgovContentEmbedding
                #    instead of calling Bedrock again.
                existing_ctgov_row = (await db_t.execute(
                    select(CtgovContent).where(CtgovContent.nct_id == nct_id)
                )).scalar_one_or_none()

                content_unchanged = (
                    existing_ctgov_row is not None and
                    existing_ctgov_row.source_content_hash == content_hash
                )
                ctgov_content_id = existing_ctgov_row.id if existing_ctgov_row else None

                if content_unchanged:
                    existing_kb = (await db_t.execute(
                        select(KnowledgeBase).where(KnowledgeBase.content_hash == content_hash)
                    )).scalar_one_or_none()
                    kb_embeddings_exist = (
                        existing_kb is not None and
                        (await db_t.execute(
                            select(KnowledgeBaseEmbedding.id)
                            .where(KnowledgeBaseEmbedding.knowledge_base_id == existing_kb.id)
                            .limit(1)
                        )).scalar_one_or_none() is not None
                    )
                    needs_update = not kb_embeddings_exist
                    logger.info(
                        f"{nct_id}: Content unchanged, "
                        f"{'KB embeddings missing — will copy from source' if needs_update else 'skipping'}"
                    )
                else:
                    needs_update = True

                # Step 3: Resolve embedding vector — copy from source or call Bedrock
                embedding_vector = None
                token_length = 0
                source_was_created = False

                if needs_update:
                    if content_unchanged and ctgov_content_id:
                        # Content is current — try copying vector from CtgovContentEmbedding
                        source_emb = (await db_t.execute(
                            select(CtgovContentEmbedding)
                            .where(CtgovContentEmbedding.ctgov_content_id == ctgov_content_id)
                            .limit(1)
                        )).scalar_one_or_none()

                        if source_emb:
                            logger.info(f"{nct_id}: Copying vector from CtgovContentEmbedding (no Bedrock call)")
                            embedding_vector = source_emb.embedding
                            token_length = source_emb.content_token_length or 0
                        else:
                            source_was_created = True  # source also empty — fall through to Bedrock
                    else:
                        source_was_created = True  # content changed or new trial

                    if source_was_created:
                        logger.info(f"{nct_id}: Generating embeddings...")
                        embedding_result = embedder.get_text_embeddings([formatted_text])

                        if formatted_text not in embedding_result:
                            errors.append({"nct_id": nct_id, "error": "Failed to generate embedding"})
                            continue

                        embedding_data = embedding_result[formatted_text]
                        embedding_vector = embedding_data['embedding']
                        token_length = embedding_data['token_length']

                        # Step 4: Upsert CtgovContent
                        ctgov_content_stmt = insert(CtgovContent).values(
                            nct_id=nct_id,
                            source_content_hash=content_hash,
                            content=formatted_text,
                            title=trial_data.get('brief_title'),
                            trial_title=trial_data.get('official_title'),
                            additional_metadata={
                                'phase': trial_data.get('phase'),
                                'study_type': trial_data.get('study_type'),
                                'overall_status': trial_data.get('overall_status'),
                                'conditions': trial_data.get('conditions', []),
                                'interventions': [i.get('intervention_name') for i in trial_data.get('interventions', [])]
                            },
                            updated_by=form.user_id,
                            created_by=form.user_id
                        ).on_conflict_do_update(
                            index_elements=['nct_id'],
                            set_={
                                'source_content_hash': content_hash,
                                'content': formatted_text,
                                'title': trial_data.get('brief_title'),
                                'trial_title': trial_data.get('official_title'),
                                'additional_metadata': {
                                    'phase': trial_data.get('phase'),
                                    'study_type': trial_data.get('study_type'),
                                    'overall_status': trial_data.get('overall_status'),
                                    'conditions': trial_data.get('conditions', []),
                                    'interventions': [i.get('intervention_name') for i in trial_data.get('interventions', [])]
                                },
                                'updated_by': form.user_id
                            }
                        ).returning(CtgovContent.id)

                        result = await db_t.execute(ctgov_content_stmt)
                        ctgov_content_id = result.scalar_one()

                        # Step 5: Delete old embeddings and insert new ones
                        await db_t.execute(
                            delete(CtgovContentEmbedding).where(
                                CtgovContentEmbedding.ctgov_content_id == ctgov_content_id
                            )
                        )
                        await db_t.execute(
                            insert(CtgovContentEmbedding).values(
                                ctgov_content_id=ctgov_content_id,
                                embedding_type='full_text',
                                text_content=formatted_text,
                                content_token_length=token_length,
                                embedding=embedding_vector,
                                created_by=form.user_id,
                                updated_by=form.user_id
                            )
                        )
                
                # Step 6: Upsert KnowledgeBase entry
                ctgov_url = f"https://clinicaltrials.gov/study/{nct_id}"
                kb_stmt = insert(KnowledgeBase).values(
                    content_hash=content_hash,
                    content=formatted_text,
                    title=trial_data.get('brief_title'),
                    nct_id=nct_id,
                    url=ctgov_url,
                    additional_metadata={
                        'phase': trial_data.get('phase'),
                        'study_type': trial_data.get('study_type'),
                        'overall_status': trial_data.get('overall_status')
                    }
                ).on_conflict_do_update(
                    index_elements=['content_hash'],
                    set_={
                        'content': formatted_text,
                        'title': trial_data.get('brief_title'),
                        'nct_id': nct_id,
                        'url': ctgov_url
                    }
                ).returning(KnowledgeBase.id)
                
                kb_result = await db_t.execute(kb_stmt)
                kb_id = kb_result.scalar_one()
                
                # Step 7: Update KnowledgeBase embeddings if needed
                if needs_update:
                    # Delete old embeddings
                    await db_t.execute(
                        delete(KnowledgeBaseEmbedding).where(
                            KnowledgeBaseEmbedding.knowledge_base_id == kb_id
                        )
                    )
                    
                    # Insert new embedding
                    kb_embedding_stmt = insert(KnowledgeBaseEmbedding).values(
                        knowledge_base_id=kb_id,
                        embedding_type='full_text',
                        text_content=formatted_text,
                        content_token_length=token_length,
                        embedding=embedding_vector
                    )
                    await db_t.execute(kb_embedding_stmt)
                
                # Step 8: Create KnowledgeBaseSource link (if doesn't exist)
                existing_source = await db_t.execute(
                    select(KnowledgeBaseSource.id).where(
                        KnowledgeBaseSource.knowledge_base_id == kb_id,
                        KnowledgeBaseSource.source_ctgov_content_id == ctgov_content_id,
                    )
                )
                if not existing_source.scalar():
                    await db_t.execute(
                        insert(KnowledgeBaseSource).values(
                            knowledge_base_id=kb_id,
                            source_type=KnowledgeBaseType.CTGOV,
                            source_ctgov_content_id=ctgov_content_id,
                        )
                    )
                
                # Step 9: Create KnowledgeBaseAssociations entry (NULL-safe existence check)
                existing_assoc = await db_t.execute(
                    select(KnowledgeBaseAssociations.id).where(
                        KnowledgeBaseAssociations.knowledge_base_id == kb_id,
                        KnowledgeBaseAssociations.trial_id == form.trial_id,
                        KnowledgeBaseAssociations.module_id == form.module_id,
                        KnowledgeBaseAssociations.deliverable_id == form.deliverable_id,
                        KnowledgeBaseAssociations.section_id == form.section_id,
                    )
                )
                if not existing_assoc.scalar():
                    await db_t.execute(
                        insert(KnowledgeBaseAssociations).values(
                            knowledge_base_id=kb_id,
                            trial_id=form.trial_id,
                            module_id=form.module_id,
                            deliverable_id=form.deliverable_id,
                            section_id=form.section_id,
                        )
                    )
                
                await db_t.commit()
                
                processed.append({
                    "nct_id": nct_id,
                    "title": trial_data.get('brief_title'),
                    "updated": needs_update,
                    "embedding_source": "generated" if source_was_created else ("copied" if needs_update else "skipped"),
                })
                logger.info(f"{nct_id}: Successfully processed")
                
            except Exception as e:
                logger.error(f"Error processing {nct_id}: {e}", exc_info=True)
                errors.append({"nct_id": nct_id, "error": str(e)})
                await db_t.rollback()
        
        # Compile results
        summary = {
            "total_requested": len(form.nct_ids),
            "processed": len(processed),
            "skipped": len(skipped),
            "errors": len(errors)
        }
        
        return StandardResponse(
            status=ResponseStatus.SUCCESS if processed else ResponseStatus.ERROR,
            message=f"Processed {len(processed)}/{len(form.nct_ids)} CTGov trials",
            data={
                "summary": summary,
                "processed": processed,
                "skipped": skipped,
                "errors": errors
            }
        )
        
    except Exception as e:
        logger.error(f"Error in CTGov KB add handler: {e}", exc_info=True)
        await db_t.rollback()
        return StandardResponse(
            status=ResponseStatus.ERROR,
            message=f"Error adding CTGov trials to knowledge base: {str(e)}",
            data=None
        )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = AddCtgovToKBForm(
        nct_ids=["NCT04280783"],  # Replace with valid NCT IDs
        trial_id=3,
        module_id=20,
        deliverable_id=30,
        section_id=36,
        user_id=1
    )

    result = test_handler(handler, request, stage='dev', db='mt')
    print("Add CTGov to KB result:", result)
