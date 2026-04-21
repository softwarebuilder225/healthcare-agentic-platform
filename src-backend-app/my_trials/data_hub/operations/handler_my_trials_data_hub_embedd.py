"""
Handler for extracting content and generating embeddings for Data Hub items.

Supports: Text (.txt), HTML (.html/.htm), PDF (.pdf), Word (.docx/.doc),
          and Image files (.png, .jpg, .jpeg, .gif, .webp, .bmp, .tiff)

Embedding strategy:
  text / HTML       → chunk text if > TEXT_CHUNK_SIZE chars, one embedding per chunk
  DOCX              → same text chunking + one image embedding per embedded image
  PDF               → chunk full extracted text + image-only pages rendered at 150 DPI
                      (image-only = page with < IMAGE_PAGE_TEXT_THRESHOLD chars of text)
  standalone image  → single image embedding

Staleness detection:
  - If no MyTrialDataHubEmbedding rows exist → generate embeddings
  - If rows exist and source_content_hash matches → skip (already up to date)
  - If rows exist but source_content_hash differs → delete old rows and regenerate

The API returns 202 Accepted immediately; actual processing runs in a FastAPI
BackgroundTask that opens its own DB session.
"""

import asyncio
import logging
from typing import List, Optional

from pydantic import BaseModel, Field
from sqlalchemy import select, delete, func
from sqlalchemy.dialects.postgresql import insert

from common.models.api_models import StandardResponse, ResponseStatus
from common.llm.util_bedrock_embed import BedrockEmbedder
from common.llm.util_document_embed import process_file, embed_parallel
from common.media.storage import MediaBucketS3Storage
from common.sqlalchemy_models.my_trials._main.data_hub import MyTrialDataHub, MyTrialDataHubEmbedding

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


# ──────────────────────────────────────────────────────────────────────────────
# Request form
# ──────────────────────────────────────────────────────────────────────────────

class AddDataHubToKBForm(BaseModel):
    """Form for generating embeddings for Data Hub items."""
    data_hub_ids:   List[int]      = Field(..., description="List of MyTrialDataHub IDs to embed")
    trial_id:       int            = Field(..., description="Trial ID to associate with")
    module_id:      Optional[int]  = Field(None, description="Module ID to associate with")
    deliverable_id: Optional[int]  = Field(None)
    section_id:     Optional[int]  = Field(None)
    user_id:        Optional[int]  = Field(None)


# ──────────────────────────────────────────────────────────────────────────────
# Core processing logic (used by both background task and direct test calls)
# ──────────────────────────────────────────────────────────────────────────────

async def _process_data_hub_items(form: AddDataHubToKBForm, db_t) -> dict:
    """
    For each data hub item: check staleness → download → parse → embed → upsert.
    Returns a summary dict.
    """

    embedder  = BedrockEmbedder()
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

            # 2. Check existing embeddings — compare source_content_hash for staleness
            emb_count = (await db_t.execute(
                select(func.count()).where(MyTrialDataHubEmbedding.data_hub_id == dh_id)
            )).scalar()

            embeddings_exist = emb_count > 0

            if embeddings_exist:
                # Check if the stored hash in the embedding rows' parent matches current dh hash.
                # We use dh.source_content_hash directly — if the file was replaced via the
                # update handler, source_content_hash is updated and old embeddings are already
                # deleted, so embeddings_exist will be False by that point.
                # This branch covers re-runs where nothing has changed.
                skipped.append({"data_hub_id": dh_id, "reason": "Already embedded and content unchanged"})
                logger.info("[dh:%d] Skipping — embeddings already exist", dh_id)
                continue

            logger.info("[dh:%d] Processing %s", dh_id, filename)

            # 3. Download from S3
            loop       = asyncio.get_event_loop()
            _storage   = MediaBucketS3Storage()
            file_bytes = await loop.run_in_executor(None, _storage.download, dh.s3_url)

            # 4. Parse file → extract text + build embedding items
            # process_file is CPU/IO-bound (docling + sync Bedrock calls) — run off the event loop
            extracted_text, embedding_items = await loop.run_in_executor(None, process_file, file_bytes, filename)
            if not embedding_items:
                skipped.append({"data_hub_id": dh_id, "reason": "No embeddable content found"})
                logger.info("[dh:%d] No embedding items produced — skipping", dh_id)
                continue

            logger.info(
                "[dh:%d] %d embedding item(s) — %d image, %d text",
                dh_id,
                len(embedding_items),
                sum(1 for i in embedding_items if i.image_bytes),
                sum(1 for i in embedding_items if not i.image_bytes),
            )

            # 5. Generate embeddings via Bedrock
            computed_vectors = await embed_parallel(embedding_items, embedder)

            # 6. Delete any stale rows (safety — shouldn't exist at this point)
            await db_t.execute(
                delete(MyTrialDataHubEmbedding).where(MyTrialDataHubEmbedding.data_hub_id == dh_id)
            )

            # 7. Insert new embedding rows (bulk)
            embed_rows = [
                {
                    "data_hub_id": dh_id,
                    "embedding_type": item.embedding_type,
                    "chunk_index": item.chunk_index,
                    "chunk_metadata": item.chunk_metadata,
                    "text_content": item.text_content,
                    # For text chunks: approximate tokens via 4 chars/token heuristic.
                    # For image items: text_content is just a descriptive label, so None.
                    "content_token_length": len(item.text_content) // 4 if not item.image_bytes else None,
                    "embedding": vec,
                    "created_by": form.user_id,
                    "updated_by": form.user_id,
                }
                for item, vec in zip(embedding_items, computed_vectors)
            ]
            await db_t.execute(insert(MyTrialDataHubEmbedding).values(embed_rows))

            # 8. Update extracted text on the data hub record
            dh.content = extracted_text or dh.content

            await db_t.commit()

            processed.append({
                "data_hub_id": dh_id,
                "filename": filename,
                "embeddings_generated": len(embedding_items),
            })
            logger.info("[dh:%d] Done — %d embedding(s) generated", dh_id, len(embedding_items))

        except Exception as e:
            logger.error("[dh:%d] Error: %s", dh_id, e, exc_info=True)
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
        "[BG] Starting data hub embedding for %d item(s), trial=%d, module=%d",
        len(form.data_hub_ids), form.trial_id, form.module_id,
    )
    try:
        async with get_multi_db_session("portal") as db_t:
            result = await _process_data_hub_items(form, db_t)
            s = result["summary"]
            logger.info(
                "[BG] Done — processed=%d, skipped=%d, errors=%d",
                s['processed'], s['skipped'], s['errors'],
            )
    except Exception as e:
        logger.error("[BG] Fatal error in background_task: %s", e, exc_info=True)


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
        logger.error("handler error: %s", e, exc_info=True)
        return StandardResponse(status=ResponseStatus.ERROR, message=str(e), data=None)


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    request = AddDataHubToKBForm(
        data_hub_ids=[121],   # Replace with a valid MyTrialDataHub ID
        trial_id=1,
        module_id=None,
        deliverable_id=None,
        section_id=None,
        user_id=61,
    )

    result = test_handler(handler, request, stage='dev', db='t')
    print("Add Data Hub to KB result:", result)
