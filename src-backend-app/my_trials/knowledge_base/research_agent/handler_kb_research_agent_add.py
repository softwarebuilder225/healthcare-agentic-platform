"""
Handler for adding Research Agent results to Knowledge Base.

The research agent (Perplexity) fetches web content — HTML pages, PDFs, Word docs,
images, etc. — and stores results in KnowledgeBaseResearchAgentResults. When a user
toggles a result into their KB, this handler:

  1. Loads the result record (url, title, snippet, existing kb_research_agent_id)
  2. Resolves content:
       a. If KnowledgeBaseResearchAgent already exists with stored content → use it
       b. Otherwise → download the URL
  3. Checks KB for deduplication (same three-tier logic as data hub / ctgov):
       - KB row + KB embeddings both exist → full skip
       - KB embeddings missing + source embeddings exist → copy vectors (no Bedrock)
       - Source embeddings also absent → parse, embed via Bedrock, store everything
  4. Upserts KnowledgeBase, KnowledgeBaseEmbedding, KnowledgeBaseSource,
     KnowledgeBaseAssociations
  5. Sets in_kb=True and knowledge_base_id on the result record

The API returns 202 immediately; actual processing runs in a BackgroundTask.
"""

import asyncio
import hashlib
import logging
from typing import List, Optional

from pydantic import BaseModel, Field
from sqlalchemy import select, delete, update, text
from sqlalchemy.dialects.postgresql import insert

from common.models.api_models import StandardResponse, ResponseStatus
from common.llm.util_bedrock_embed import BedrockEmbedder
from common.llm.util_document_embed import EmbeddingItem, process_file, embed_parallel
from common.utils.config_settings import get_settings
from common.utils.util_general import download_url, filename_from_url
from common.media.storage import MediaBucketS3Storage
from common.media.s3_paths import get_s3_paths

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


# ──────────────────────────────────────────────────────────────────────────────
# Request form
# ──────────────────────────────────────────────────────────────────────────────

class AddResearchAgentToKBForm(BaseModel):
    """Form for adding Research Agent results to the knowledge base."""
    result_ids:     List[int]      = Field(..., description="List of KnowledgeBaseResearchAgentResults IDs")
    trial_id:       int            = Field(..., description="Trial ID to associate with")
    module_id:      int            = Field(..., description="Module ID to associate with")
    deliverable_id: Optional[int]  = Field(None)
    section_id:     Optional[int]  = Field(None)
    user_id:        Optional[int]  = Field(None)


# ──────────────────────────────────────────────────────────────────────────────
# Core processing logic
# ──────────────────────────────────────────────────────────────────────────────

async def _process_research_agent_results(form: AddResearchAgentToKBForm, db_t) -> dict:
    """
    Process each research agent result: resolve content → embed → upsert KB.
    Returns a summary dict.
    """
    from common.sqlalchemy_models.my_trials._agent.kb_research_agent import (
        KnowledgeBaseResearchAgent, KnowledgeBaseResearchAgentEmbedding,
        KnowledgeBaseResearchAgentResults,
    )
    from common.sqlalchemy_models.my_trials._main.knowledge_base import (
        KnowledgeBase, KnowledgeBaseEmbedding, KnowledgeBaseSource, KnowledgeBaseAssociations,
    )
    from common.sqlalchemy_models.my_trials._main.enum import KnowledgeBaseType

    embedder  = BedrockEmbedder()
    processed = []
    skipped   = []
    errors    = []

    for result_id in form.result_ids:
        try:
            # 1. Load result record
            result_row = (await db_t.execute(
                select(KnowledgeBaseResearchAgentResults)
                .where(KnowledgeBaseResearchAgentResults.id == result_id)
            )).scalar_one_or_none()

            if not result_row:
                skipped.append({"result_id": result_id, "reason": "Not found"})
                continue

            url      = result_row.url
            filename = filename_from_url(url)
            logger.info(f"[{result_id}] Processing {url}")

            # 2. Load existing KnowledgeBaseResearchAgent record (if any)
            ra_record = None
            if result_row.kb_research_agent_id:
                ra_record = (await db_t.execute(
                    select(KnowledgeBaseResearchAgent)
                    .where(KnowledgeBaseResearchAgent.id == result_row.kb_research_agent_id)
                )).scalar_one_or_none()

            # 3. Resolve content bytes and content hash.
            #    S3 key is deterministic — compute it upfront so we can check existence
            #    before falling back to a URL fetch.
            settings  = get_settings()
            loop      = asyncio.get_event_loop()
            url_hash  = hashlib.sha256(url.encode('utf-8')).hexdigest()
            s3_key    = ra_record.s3_key if (ra_record and ra_record.s3_key) else get_s3_paths(
                "trial_research_agent",
                url_hash=url_hash,
                filename=filename,
            ).key

            _storage = MediaBucketS3Storage()
            already_in_s3 = await loop.run_in_executor(
                None, _storage.exists, s3_key
            )

            if already_in_s3:
                file_bytes   = await loop.run_in_executor(
                    None, _storage.download, s3_key
                )
                content_hash = ra_record.source_content_hash if (ra_record and ra_record.source_content_hash) else hashlib.sha256(file_bytes).hexdigest()
                logger.info(f"[{result_id}] Loaded {len(file_bytes)} bytes from S3 ({s3_key})")
            else:
                file_bytes   = await loop.run_in_executor(None, download_url, url)
                content_hash = hashlib.sha256(file_bytes).hexdigest()
                await loop.run_in_executor(
                    None, _storage.upload, file_bytes, s3_key, "application/octet-stream"
                )
                logger.info(f"[{result_id}] Fetched {len(file_bytes)} bytes from URL, uploaded to S3 ({s3_key})")

            # 4. Deduplication check — same three-tier logic as data hub
            existing_kb = (await db_t.execute(
                select(KnowledgeBase).where(KnowledgeBase.content_hash == content_hash)
            )).scalar_one_or_none()

            if existing_kb is not None:
                kb_embeddings_exist = (await db_t.execute(
                    select(KnowledgeBaseEmbedding.id)
                    .where(KnowledgeBaseEmbedding.knowledge_base_id == existing_kb.id)
                    .limit(1)
                )).scalar_one_or_none() is not None
            else:
                kb_embeddings_exist = False

            needs_update = (existing_kb is None) or (not kb_embeddings_exist)

            # 5. Resolve embedding vectors
            extracted_text   = ''
            embedding_items: List[EmbeddingItem] = []
            computed_vectors: List[List[float]]  = []
            source_was_created = False
            ra_id = ra_record.id if ra_record else None  # filled in if we upsert below

            if needs_update:
                # Try copying from KnowledgeBaseResearchAgentEmbedding first
                source_rows = []
                if ra_record:
                    source_rows = (await db_t.execute(
                        select(KnowledgeBaseResearchAgentEmbedding)
                        .where(KnowledgeBaseResearchAgentEmbedding.kb_research_agent_id == ra_record.id)
                        .order_by(KnowledgeBaseResearchAgentEmbedding.chunk_index.nullsfirst())
                    )).scalars().all()

                if source_rows:
                    # Copy from source — no Bedrock call
                    logger.info(f"[{result_id}] Copying {len(source_rows)} vector(s) from source embeddings")
                    embedding_items  = [
                        EmbeddingItem(row.embedding_type, row.text_content or '', chunk_index=row.chunk_index)
                        for row in source_rows
                    ]
                    computed_vectors = [row.embedding for row in source_rows]
                    extracted_text   = (
                        ra_record.content
                        or '\n\n'.join(
                            r.text_content for r in source_rows
                            if r.embedding_type == 'text_chunk' and r.text_content
                        )
                    )
                else:
                    # No source embeddings — parse file bytes and call Bedrock
                    # file_bytes always holds the original binary (S3 or freshly downloaded)
                    # process_file is CPU+blocking-IO bound (docling + Bedrock vision) —
                    # must run off the event loop.
                    extracted_text, embedding_items = await loop.run_in_executor(
                        None, process_file, file_bytes, filename
                    )

                    logger.info(
                        f"[{result_id}] {len(embedding_items)} embedding item(s) "
                        f"({sum(1 for i in embedding_items if i.image_bytes)} image, "
                        f"{sum(1 for i in embedding_items if not i.image_bytes)} text) — calling Bedrock"
                    )
                    computed_vectors   = await embed_parallel(embedding_items, embedder)
                    source_was_created = True

                    # Upsert KnowledgeBaseResearchAgent (include s3_key)
                    _url_hash = hashlib.sha256(url.encode('utf-8')).hexdigest()
                    ra_id = (await db_t.execute(
                        insert(KnowledgeBaseResearchAgent).values(
                            source_id_hash=_url_hash,
                            source_url=url,
                            source_content_hash=content_hash,
                            content=extracted_text or None,
                            title=result_row.title,
                            s3_key=s3_key,
                        ).on_conflict_do_update(
                            index_elements=['source_content_hash'],
                            set_={
                                'content': extracted_text or None,
                                'title': result_row.title,
                                's3_key': s3_key,
                            },
                        ).returning(KnowledgeBaseResearchAgent.id)
                    )).scalar_one()

                    # Clear old source embeddings (if any) and insert fresh ones
                    await db_t.execute(
                        delete(KnowledgeBaseResearchAgentEmbedding)
                        .where(KnowledgeBaseResearchAgentEmbedding.kb_research_agent_id == ra_id)
                    )
                    for item, vec in zip(embedding_items, computed_vectors):
                        await db_t.execute(
                            insert(KnowledgeBaseResearchAgentEmbedding).values(
                                kb_research_agent_id=ra_id,
                                embedding_type=item.embedding_type,
                                chunk_index=item.chunk_index,
                                text_content=item.text_content,
                                content_token_length=len(item.text_content),
                                embedding=vec,
                            )
                        )

                    # Link result row to the (possibly new) research agent record
                    await db_t.execute(
                        update(KnowledgeBaseResearchAgentResults)
                        .where(KnowledgeBaseResearchAgentResults.id == result_id)
                        .values(kb_research_agent_id=ra_id)
                    )

            # 6. Upsert KnowledgeBase
            kb_id = (await db_t.execute(
                insert(KnowledgeBase).values(
                    content_hash=content_hash,
                    content=extracted_text or None,
                    title=result_row.title,
                    url=url,
                    additional_metadata={
                        'source':       'research_agent',
                        'search_query': result_row.search_query,
                        'snippet':      result_row.snippet,
                        'date':         result_row.date,
                    },
                ).on_conflict_do_update(
                    index_elements=['content_hash'],
                    set_={
                        'content': extracted_text or None,
                        'title':   result_row.title,
                        'url':     url,
                    },
                ).returning(KnowledgeBase.id)
            )).scalar_one()

            # 7. Upsert KnowledgeBaseEmbedding
            if needs_update:
                await db_t.execute(
                    delete(KnowledgeBaseEmbedding)
                    .where(KnowledgeBaseEmbedding.knowledge_base_id == kb_id)
                )
                for item, vec in zip(embedding_items, computed_vectors):
                    await db_t.execute(
                        insert(KnowledgeBaseEmbedding).values(
                            knowledge_base_id=kb_id,
                            embedding_type=item.embedding_type,
                            chunk_index=item.chunk_index,
                            text_content=item.text_content,
                            content_token_length=len(item.text_content),
                            embedding=vec,
                        )
                    )

            # 8. Source link
            existing_source = await db_t.execute(
                select(KnowledgeBaseSource.id).where(
                    KnowledgeBaseSource.knowledge_base_id == kb_id,
                    KnowledgeBaseSource.source_research_agent_id == ra_id,
                )
            )
            if not existing_source.scalar():
                await db_t.execute(
                    insert(KnowledgeBaseSource).values(
                        knowledge_base_id=kb_id,
                        source_type=KnowledgeBaseType.RESEARCH_AGENT,
                        source_research_agent_id=ra_id,
                    )
                )

            # 9. Hierarchical association (NULL-safe existence check)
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

            # 10. Mark result as added to KB
            await db_t.execute(
                update(KnowledgeBaseResearchAgentResults)
                .where(KnowledgeBaseResearchAgentResults.id == result_id)
                .values(in_kb=True, knowledge_base_id=kb_id)
            )

            await db_t.commit()

            processed.append({
                "result_id":          result_id,
                "url":                url,
                "embeddings_copied":  len(embedding_items) if (needs_update and not source_was_created) else 0,
                "embeddings_generated": len(embedding_items) if source_was_created else 0,
                "updated":            needs_update,
            })
            logger.info(
                f"[{result_id}] Done — {len(embedding_items)} embedding(s), "
                f"{'generated' if source_was_created else 'copied from source' if needs_update else 'no-op'}"
            )

        except Exception as e:
            logger.error(f"[{result_id}] Error: {e}", exc_info=True)
            errors.append({"result_id": result_id, "error": str(e)})
            await db_t.rollback()

    return {
        "summary": {
            "total_requested": len(form.result_ids),
            "processed":       len(processed),
            "skipped":         len(skipped),
            "errors":          len(errors),
        },
        "processed": processed,
        "skipped":   skipped,
        "errors":    errors,
    }


# ──────────────────────────────────────────────────────────────────────────────
# Background task entry-point (called from the route)
# ──────────────────────────────────────────────────────────────────────────────

async def background_task(form: AddResearchAgentToKBForm) -> None:
    from common.db.multi_db_session import get_multi_db_session

    logger.info(
        f"[BG] Starting research agent KB ingestion for {len(form.result_ids)} result(s), "
        f"trial={form.trial_id}, module={form.module_id}"
    )
    try:
        async with get_multi_db_session("portal") as db_t:
            result = await _process_research_agent_results(form, db_t)
            s = result["summary"]
            logger.info(
                f"[BG] Done — processed={s['processed']}, skipped={s['skipped']}, errors={s['errors']}"
            )
    except Exception as e:
        logger.error(f"[BG] Fatal error in background_task: {e}", exc_info=True)


# ──────────────────────────────────────────────────────────────────────────────
# Direct handler (for testing)
# ──────────────────────────────────────────────────────────────────────────────

async def handler(form: AddResearchAgentToKBForm, db_t) -> StandardResponse:
    try:
        if not form.result_ids:
            return StandardResponse(status=ResponseStatus.ERROR, message="No result IDs provided", data=None)

        result = await _process_research_agent_results(form, db_t)
        s = result["summary"]
        return StandardResponse(
            status=ResponseStatus.SUCCESS if result["processed"] else ResponseStatus.ERROR,
            message=f"Processed {s['processed']}/{s['total_requested']} research agent results",
            data=result,
        )
    except Exception as e:
        logger.error(f"handler error: {e}", exc_info=True)
        return StandardResponse(status=ResponseStatus.ERROR, message=str(e), data=None)


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = AddResearchAgentToKBForm(
        result_ids=[1],   # Replace with a valid KnowledgeBaseResearchAgentResults ID
        trial_id=1,
        module_id=1,
        deliverable_id=None,
        section_id=None,
        user_id=1,
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print("Add Research Agent to KB result:", result)
