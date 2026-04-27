"""
Handler for adding CTGov trials to Knowledge Base

This handler:
1. Reads CTGov trial data from db_m database
2. Formats trial data into structured text blocks
3. Creates content hash for deduplication
4. Generates embeddings using AWS Bedrock Cohere Embed v4
5. Upserts into CtgovContent, KnowledgeBase, and their embeddings tables
"""

import logging
from typing import List, Optional
from pydantic import BaseModel, Field
from sqlalchemy import select, delete
from sqlalchemy.dialects.postgresql import insert

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.knowledge_base import (
    KnowledgeBase,
    KnowledgeBaseEmbedding,
    KnowledgeBaseSource,
    KnowledgeBaseAssociations
)
from common.sqlalchemy_models.my_trials._main.enum import KnowledgeBaseType
from common.ctgov.ctgov_embed import ctgov_embed, create_content_hash
from common.llm.util_cohere_embed import CohereEmbedder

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
        embedder = CohereEmbedder()
        
        # Track results
        processed = []
        skipped = []
        errors = []
        
        for nct_id in form.nct_ids:
            try:
                logger.info(f"Processing {nct_id}...")
                
                # Step 1: Ensure CtgovContent + CtgovContentEmbedding are up to date
                embed_result = await ctgov_embed(nct_id, db_m, db_t, embedder, form.user_id)
                if not embed_result:
                    skipped.append({"nct_id": nct_id, "reason": "Trial data not found in database"})
                    continue

                trial_data = embed_result.trial_data
                ctgov_content_id = embed_result.ctgov_content_id

                # Check required chunk types are present (results_and_safety is optional)
                REQUIRED_CHUNK_TYPES = {'design_rationale', 'endpoints', 'eligibility', 'context'}
                if trial_data.get('has_results') and 'results_and_safety' in embed_result.chunk_results:
                    REQUIRED_CHUNK_TYPES = REQUIRED_CHUNK_TYPES | {'results_and_safety'}
                present_chunks = set(embed_result.chunk_results.keys())
                if not REQUIRED_CHUNK_TYPES.issubset(present_chunks):
                    missing = REQUIRED_CHUNK_TYPES - present_chunks
                    logger.warning(f"{nct_id}: missing chunk types {missing} — re-embed forced")
                    # ctgov_embed already attempted; log and continue with what we have

                if not embed_result.chunk_results:
                    skipped.append({"nct_id": nct_id, "reason": "No chunk embeddings available"})
                    continue

                # Derive canonical content and hash from chunk texts — consistent with ctgov_embed.py
                chunk_texts = {ct: cr.text_content for ct, cr in embed_result.chunk_results.items()}
                chunk_hashes = {ct: create_content_hash(text) for ct, text in chunk_texts.items()}
                content_hash = create_content_hash("".join(sorted(chunk_hashes.values())))
                canonical_content = "\n\n".join(f"[{ct}]\n{chunk_texts[ct]}" for ct in sorted(chunk_texts))

                # Step 2: Check if KnowledgeBase + KB embeddings are already current
                existing_kb = (await db_t.execute(
                    select(KnowledgeBase).where(KnowledgeBase.content_hash == content_hash)
                )).scalar_one_or_none()

                REQUIRED_KB_CHUNK_TYPES = {'design_rationale', 'endpoints', 'eligibility', 'context'}
                if trial_data.get('has_results') and 'results_and_safety' in embed_result.chunk_results:
                    REQUIRED_KB_CHUNK_TYPES = REQUIRED_KB_CHUNK_TYPES | {'results_and_safety'}
                if existing_kb is not None:
                    existing_chunk_types = set((await db_t.execute(
                        select(KnowledgeBaseEmbedding.embedding_type)
                        .where(KnowledgeBaseEmbedding.knowledge_base_id == existing_kb.id)
                    )).scalars().all())
                    kb_embeddings_exist = REQUIRED_KB_CHUNK_TYPES.issubset(existing_chunk_types)
                else:
                    kb_embeddings_exist = False

                needs_kb_update = embed_result.needs_update or not kb_embeddings_exist

                if not needs_kb_update:
                    logger.info(f"{nct_id}: KB entry fully up to date — skipping KB writes")
                
                # Step 3: Upsert KnowledgeBase entry (skip when content is unchanged)
                ctgov_url = f"https://clinicaltrials.gov/study/{nct_id}"
                if needs_kb_update:
                    kb_stmt = insert(KnowledgeBase).values(
                        content_hash=content_hash,
                        content=canonical_content,
                        title=trial_data.get('brief_title'),
                        nct_id=nct_id,
                        url=ctgov_url,
                        additional_metadata={
                            'source': 'ctgov',
                            'phase': trial_data.get('phase'),
                            'study_type': trial_data.get('study_type'),
                            'overall_status': trial_data.get('overall_status')
                        }
                    ).on_conflict_do_update(
                        index_elements=['content_hash'],
                        set_={
                            'content': canonical_content,
                            'title': trial_data.get('brief_title'),
                            'nct_id': nct_id,
                            'url': ctgov_url,
                            'additional_metadata': {
                                'source': 'ctgov',
                                'phase': trial_data.get('phase'),
                                'study_type': trial_data.get('study_type'),
                                'overall_status': trial_data.get('overall_status')
                            }
                        }
                    ).returning(KnowledgeBase.id)
                    kb_result = await db_t.execute(kb_stmt)
                    kb_id = kb_result.scalar_one()
                else:
                    # existing_kb is guaranteed non-None when needs_kb_update is False
                    kb_id = existing_kb.id
                
                # Step 4: Update KB embeddings if needed — one row per chunk so the
                # text_content and embedding are always the same semantic object.
                if needs_kb_update:
                    await db_t.execute(
                        delete(KnowledgeBaseEmbedding).where(
                            KnowledgeBaseEmbedding.knowledge_base_id == kb_id
                        )
                    )
                    for chunk_type, chunk_result in embed_result.chunk_results.items():
                        await db_t.execute(
                            insert(KnowledgeBaseEmbedding).values(
                                knowledge_base_id=kb_id,
                                embedding_type=chunk_type,
                                text_content=chunk_result.text_content,
                                content_token_length=chunk_result.token_length,
                                embedding=chunk_result.embedding,
                            )
                        )
                
                # Step 5: Create KnowledgeBaseSource link (if doesn't exist)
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
                
                # Step 6: Create KnowledgeBaseAssociations entry (NULL-safe existence check)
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
                    "updated": needs_kb_update,
                    "embedding_source": embed_result.embedding_source if needs_kb_update else "skipped",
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
