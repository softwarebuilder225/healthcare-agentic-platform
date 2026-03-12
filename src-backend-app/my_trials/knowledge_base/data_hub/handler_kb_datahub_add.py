"""
Handler for adding Data Hub items to Knowledge Base

Supports: Text (.txt), HTML (.html/.htm), PDF (.pdf), Word (.docx/.doc),
          and Image files (.png, .jpg, .jpeg, .gif, .webp, .bmp, .tiff)

Embedding strategy:
  text / HTML       → chunk text if > TEXT_CHUNK_SIZE chars, one embedding per chunk
  DOCX              → same text chunking + one image embedding per embedded image
  PDF               → chunk full extracted text + image-only pages rendered at 150 DPI
                      (image-only = page with < IMAGE_PAGE_TEXT_THRESHOLD chars of text)
  standalone image  → single image embedding

The API returns 202 Accepted immediately; actual processing runs in a FastAPI
BackgroundTask that opens its own DB session.
"""

import asyncio
import hashlib
import logging
from typing import List, Optional

from pydantic import BaseModel, Field
from sqlalchemy import select, delete, text
from sqlalchemy.dialects.postgresql import insert

from common.models.api_models import StandardResponse, ResponseStatus
from common.llm.util_bedrock_embed import BedrockEmbedder
from common.llm.util_document_embed import EmbeddingItem, process_file, embed_parallel
from common.utils.config_settings import get_settings
from common.media.storage import MediaBucketS3Storage

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


# ──────────────────────────────────────────────────────────────────────────────
# Request form
# ──────────────────────────────────────────────────────────────────────────────

class AddDataHubToKBForm(BaseModel):
    """Form for adding Data Hub items to the knowledge base."""
    data_hub_ids:   List[int]      = Field(..., description="List of MyTrialDataHub IDs to embed")
    trial_id:       int            = Field(..., description="Trial ID to associate with")
    module_id:      int            = Field(..., description="Module ID to associate with")
    deliverable_id: Optional[int]  = Field(None)
    section_id:     Optional[int]  = Field(None)
    user_id:        Optional[int]  = Field(None)


# ──────────────────────────────────────────────────────────────────────────────
# Core processing logic (used by both background task and direct test calls)
# ──────────────────────────────────────────────────────────────────────────────

async def _process_data_hub_items(form: AddDataHubToKBForm, db_t) -> dict:
    """
    Process each data hub item: download → parse → embed → upsert.
    Returns a summary dict.
    """
    from common.sqlalchemy_models.my_trials._main.data_hub import MyTrialDataHub, MyTrialDataHubEmbedding
    from common.sqlalchemy_models.my_trials._main.knowledge_base import (
        KnowledgeBase, KnowledgeBaseEmbedding, KnowledgeBaseSource, KnowledgeBaseAssociations,
    )
    from common.sqlalchemy_models.my_trials._main.enum import KnowledgeBaseType

    embedder  = BedrockEmbedder()
    cfg       = get_settings()
    processed = []
    skipped   = []
    errors    = []

    for dh_id in form.data_hub_ids:
        try:
            # 1. Load record
            result = await db_t.execute(select(MyTrialDataHub).where(MyTrialDataHub.id == dh_id))
            dh = result.scalar_one_or_none()
            if not dh:
                skipped.append({"data_hub_id": dh_id, "reason": "Not found"})
                continue

            filename = dh.file_name or f"document_{dh_id}"
            logger.info(f"[{dh_id}] Processing {filename}")

            # 2. Download from S3 (offload blocking IO to thread)
            loop       = asyncio.get_event_loop()
            _storage   = MediaBucketS3Storage()
            file_bytes = await loop.run_in_executor(
                None, _storage.download, dh.s3_url
            )
            content_hash = hashlib.sha256(file_bytes).hexdigest()

            # 3. Deduplication check — skip entirely when both the KnowledgeBase
            #    row AND its embeddings are already present.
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

            # 4. Resolve vectors and extracted text.
            #    If source (MyTrialDataHubEmbedding) already has vectors for this
            #    item, copy them directly — no file parsing or Bedrock calls needed.
            #    Only fall back to Bedrock when the source table is also empty.
            extracted_text   = ''
            embedding_items  = []
            computed_vectors = []
            source_was_created = False  # True only when we just generated new vectors

            if needs_update:
                source_rows = (await db_t.execute(
                    select(MyTrialDataHubEmbedding)
                    .where(MyTrialDataHubEmbedding.data_hub_id == dh_id)
                    .order_by(MyTrialDataHubEmbedding.chunk_index.nullsfirst())
                )).scalars().all()

                if source_rows:
                    # Copy from source — Bedrock call skipped entirely
                    logger.info(f"[{dh_id}] Copying {len(source_rows)} vector(s) from source embeddings (no re-embedding)")
                    embedding_items  = [
                        EmbeddingItem(row.embedding_type, row.text_content or '', chunk_index=row.chunk_index)
                        for row in source_rows
                    ]
                    computed_vectors = [row.embedding for row in source_rows]
                    # Prefer already-stored full text; fall back to joining text chunks
                    if existing_kb is not None and existing_kb.content:
                        extracted_text = existing_kb.content
                    else:
                        extracted_text = '\n\n'.join(
                            row.text_content for row in source_rows
                            if row.embedding_type == 'text_chunk' and row.text_content
                        )
                else:
                    # Source is also empty — parse file and call Bedrock
                    extracted_text, embedding_items = process_file(file_bytes, filename)
                    logger.info(
                        f"[{dh_id}] {len(embedding_items)} embedding item(s) "
                        f"({sum(1 for i in embedding_items if i.image_bytes)} image, "
                        f"{sum(1 for i in embedding_items if not i.image_bytes)} text)"
                    )
                    computed_vectors   = await embed_parallel(embedding_items, embedder)
                    source_was_created = True

            # 5. Upsert MyTrialDataHubEmbedding (only for freshly generated vectors)
            if source_was_created:
                await db_t.execute(
                    delete(MyTrialDataHubEmbedding).where(
                        MyTrialDataHubEmbedding.data_hub_id == dh_id
                    )
                )
                for item, vec in zip(embedding_items, computed_vectors):
                    await db_t.execute(
                        insert(MyTrialDataHubEmbedding).values(
                            data_hub_id=dh_id,
                            embedding_type=item.embedding_type,
                            chunk_index=item.chunk_index,
                            text_content=item.text_content,
                            content_token_length=len(item.text_content),
                            embedding=vec,
                            created_by=form.user_id,
                            updated_by=form.user_id,
                        )
                    )

            # 6. Upsert KnowledgeBase
            s3_url = cfg.s3_key_to_datastore_url(dh.s3_url) if dh.s3_url else None
            kb_id = (await db_t.execute(
                insert(KnowledgeBase).values(
                    content_hash=content_hash,
                    content=extracted_text or None,
                    title=dh.title or filename,
                    file_name=filename,
                    url=s3_url,
                    additional_metadata={
                        'file_type': dh.file_type,
                        'file_size_bytes': dh.file_size_bytes,
                        'category': dh.category,
                        'source': dh.source,
                    },
                ).on_conflict_do_update(
                    index_elements=['content_hash'],
                    set_={
                        'content': extracted_text or None,
                        'title': dh.title or filename,
                        'file_name': filename,
                        'url': s3_url,
                    },
                ).returning(KnowledgeBase.id)
            )).scalar_one()

            # 7. Upsert KnowledgeBaseEmbedding
            if needs_update:
                await db_t.execute(
                    delete(KnowledgeBaseEmbedding).where(
                        KnowledgeBaseEmbedding.knowledge_base_id == kb_id
                    )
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
                    KnowledgeBaseSource.source_data_hub_id == dh_id,
                )
            )
            if not existing_source.scalar():
                await db_t.execute(
                    insert(KnowledgeBaseSource).values(
                        knowledge_base_id=kb_id,
                        source_type=KnowledgeBaseType.DATA_HUB,
                        source_data_hub_id=dh_id,
                    )
                )

            # 10. Hierarchical association (NULL-safe existence check)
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
                "data_hub_id": dh_id,
                "filename": filename,
                "embeddings_copied": len(embedding_items) if (needs_update and not source_was_created) else 0,
                "embeddings_generated": len(embedding_items) if source_was_created else 0,
                "updated": needs_update,
            })
            logger.info(
                f"[{dh_id}] Done — {len(embedding_items)} embedding(s), "
                f"{'generated' if source_was_created else 'copied from source' if needs_update else 'no-op'}"
            )

        except Exception as e:
            logger.error(f"[{dh_id}] Error: {e}", exc_info=True)
            errors.append({"data_hub_id": dh_id, "error": str(e)})
            await db_t.rollback()

    return {
        "summary": {
            "total_requested": len(form.data_hub_ids),
            "processed": len(processed),
            "skipped": len(skipped),
            "errors": len(errors),
        },
        "processed": processed,
        "skipped":   skipped,
        "errors":    errors,
    }


# ──────────────────────────────────────────────────────────────────────────────
# Background task entry-point (called from the route)
# ──────────────────────────────────────────────────────────────────────────────

async def background_task(form: AddDataHubToKBForm) -> None:
    """
    Background task that opens its own DB session and runs the full pipeline.
    Called via FastAPI BackgroundTasks — response has already been sent.
    """
    from common.db.multi_db_session import get_multi_db_session

    logger.info(
        f"[BG] Starting data hub KB ingestion for {len(form.data_hub_ids)} item(s), "
        f"trial={form.trial_id}, module={form.module_id}"
    )
    try:
        async with get_multi_db_session("portal") as db_t:
            result = await _process_data_hub_items(form, db_t)
            s = result["summary"]
            logger.info(
                f"[BG] Done — processed={s['processed']}, skipped={s['skipped']}, errors={s['errors']}"
            )
    except Exception as e:
        logger.error(f"[BG] Fatal error in background_task: {e}", exc_info=True)


# ──────────────────────────────────────────────────────────────────────────────
# Synchronous handler (for direct / test calls)
# ──────────────────────────────────────────────────────────────────────────────

async def handler(form: AddDataHubToKBForm, db_t) -> StandardResponse:
    """Direct (non-background) handler — useful for testing."""
    try:
        if not form.data_hub_ids:
            return StandardResponse(status=ResponseStatus.ERROR, message="No data hub IDs provided", data=None)

        result = await _process_data_hub_items(form, db_t)
        s = result["summary"]
        return StandardResponse(
            status=ResponseStatus.SUCCESS if result["processed"] else ResponseStatus.ERROR,
            message=f"Processed {s['processed']}/{s['total_requested']} data hub items",
            data=result,
        )
    except Exception as e:
        logger.error(f"handler error: {e}", exc_info=True)
        return StandardResponse(status=ResponseStatus.ERROR, message=str(e), data=None)


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = AddDataHubToKBForm(
        data_hub_ids=[2],   # Replace with a valid MyTrialDataHub ID
        trial_id=1,
        module_id=1,
        deliverable_id=None,
        section_id=None,
        user_id=1,
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print("Add Data Hub to KB result:", result)
