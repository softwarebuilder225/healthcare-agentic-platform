"""
Attached files service for drag-and-drop file/trial context in chat.

Fetches metadata and content from MyTrialDataHub and KnowledgeBase by ID.
Provides summaries for context injection and full content via tool call.

Persistence: file metadata (ref, title, type, summary) stored in scratchpad
key 'attached_files'. On follow-up turns, summaries loaded from scratchpad
directly — zero DB queries. Only full content reads hit the DB.

Max files: oldest files evicted when the limit is exceeded (FIFO).
"""
import logging
from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

import asyncio

from sqlalchemy.dialects.postgresql import insert as pg_insert

from common.sqlalchemy_models.my_trials._main.data_hub import MyTrialDataHub, MyTrialDataHubEmbedding
from common.sqlalchemy_models.my_trials._main.knowledge_base import KnowledgeBase, KnowledgeBaseEmbedding
from common.llm.util_bedrock_embed import BedrockEmbedder, BedrockEmbedderConfig
from common.llm.util_document_embed import process_file, embed_parallel, text_to_embedding_items
from common.media.storage import MediaBucketS3Storage
from common.db.multi_db_session import get_multi_db_session

logger = logging.getLogger(__name__)

# Max summary length injected per file (~200 words)
_SUMMARY_MAX_CHARS = 800

# Max number of attached files in context at any time.
# Oldest files evicted FIFO when exceeded.
MAX_ATTACHED_FILES = 10


@dataclass
class AttachedFileInfo:
    """Metadata for a single attached file or clinical trial."""
    ref: str
    title: str
    file_type: str
    summary: str
    source: str
    nct_id: Optional[str] = None
    phase: Optional[str] = None
    status: Optional[str] = None

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "AttachedFileInfo":
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


class AttachedFilesService:
    """
    Fetches and serves attached file metadata and content.

    Two modes:
      1. From DB (new attachments): load() fetches metadata from DB, caches in _files
      2. From scratchpad (follow-up turns): from_scratchpad_data() loads cached metadata
         without any DB query

    Full content always fetched from DB on demand via get_full_content().
    """

    def __init__(self, db_session: AsyncSession):
        self.db_session = db_session
        self._files: Dict[str, AttachedFileInfo] = {}
        # In-memory cache: refs confirmed to have embeddings this request — avoids
        # redundant count queries when the agent searches the same file multiple times.
        self._embeddings_confirmed: set = set()

    async def load_from_db(
        self,
        data_hub_ids: Optional[List[int]] = None,
        kb_ids: Optional[List[int]] = None,
    ) -> None:
        """Fetch metadata from DB for new attachments. Called once per new attachment."""
        if data_hub_ids:
            stmt = select(
                MyTrialDataHub.id,
                MyTrialDataHub.title,
                MyTrialDataHub.file_type,
                MyTrialDataHub.file_name,
                MyTrialDataHub.summary,
            ).where(MyTrialDataHub.id.in_(data_hub_ids))
            result = await self.db_session.execute(stmt)
            for row in result.all():
                ref = f"dh:{row.id}"
                file_type = (row.file_type or "Document").upper()
                self._files[ref] = AttachedFileInfo(
                    ref=ref,
                    title=row.title or row.file_name or f"Data Hub Item {row.id}",
                    file_type=file_type,
                    summary=(row.summary or "")[:_SUMMARY_MAX_CHARS],
                    source="Data Hub",
                )

        if kb_ids:
            stmt = select(
                KnowledgeBase.id,
                KnowledgeBase.title,
                KnowledgeBase.nct_id,
                KnowledgeBase.url,
                KnowledgeBase.file_name,
                KnowledgeBase.summary,
                KnowledgeBase.additional_metadata,
            ).where(KnowledgeBase.id.in_(kb_ids))
            result = await self.db_session.execute(stmt)
            for row in result.all():
                ref = f"kb:{row.id}"
                metadata = row.additional_metadata or {}

                if row.nct_id:
                    file_type = "Clinical Trial"
                elif row.file_name:
                    ext = (row.file_name.rsplit(".", 1)[-1] if "." in (row.file_name or "") else "").upper()
                    file_type = ext or "Document"
                else:
                    file_type = "Document"

                self._files[ref] = AttachedFileInfo(
                    ref=ref,
                    title=row.title or row.file_name or f"KB Item {row.id}",
                    file_type=file_type,
                    summary=(row.summary or "")[:_SUMMARY_MAX_CHARS],
                    source="Knowledge Base",
                    nct_id=row.nct_id,
                    phase=metadata.get("phase"),
                    status=metadata.get("overall_status"),
                )

        logger.info("AttachedFilesService: loaded %d files from DB", len(self._files))

    def load_from_scratchpad_data(self, file_data: List[dict]) -> None:
        """Load cached metadata from scratchpad — zero DB queries."""
        for entry in file_data:
            try:
                info = AttachedFileInfo.from_dict(entry)
                self._files[info.ref] = info
            except Exception:
                logger.warning("Invalid scratchpad file entry: %s", entry)
        logger.debug("AttachedFilesService: loaded %d files from scratchpad", len(self._files))

    def has_files(self) -> bool:
        return len(self._files) > 0

    def get_scratchpad_data(self) -> List[dict]:
        """Return serializable metadata for scratchpad storage."""
        # Enforce max limit — keep most recent, evict oldest (FIFO by insertion order)
        files_list = list(self._files.values())
        if len(files_list) > MAX_ATTACHED_FILES:
            files_list = files_list[-MAX_ATTACHED_FILES:]
            self._files = {f.ref: f for f in files_list}
        return [f.to_dict() for f in files_list]

    def get_file_refs(self) -> List[str]:
        return list(self._files.keys())

    def get_summaries_text(self) -> str:
        """Formatted summary of all attached files for context injection."""
        if not self._files:
            return ""

        parts = [
            "=== ATTACHED FILES ===",
            "You have access to the following files attached by the user. "
            'Use search_attached_file("<ref>", "<query>") to find specific content within a file.\n',
        ]

        for info in self._files.values():
            type_label = info.file_type
            if info.nct_id:
                extras = []
                if info.phase:
                    extras.append(info.phase)
                if info.status:
                    extras.append(info.status.replace("_", " ").title())
                type_label = f"Clinical Trial, {', '.join(extras)}" if extras else "Clinical Trial"

            parts.append(f'[{info.ref}] "{info.title}" ({type_label})')
            if info.summary:
                parts.append(f"Summary: {info.summary}\n")
            else:
                parts.append("")

        return "\n".join(parts)

    async def _ensure_embeddings_exist(self, source_type: str, file_id: int) -> bool:
        """
        Check if embeddings exist for a file. If not, extract content from S3 and generate them
        using the same pipeline as the embed endpoint (process_file + embed_parallel).

        Uses a fresh DB session for all writes so the parent agent session (which is
        mid-transaction) is never committed or interfered with.

        Returns True if embeddings are available (existed or just created).
        """
        ref = f"{source_type}:{file_id}"
        if ref in self._embeddings_confirmed:
            return True

        try:
            if source_type == "dh":
                # Check using the parent session (read-only, safe)
                count = (await self.db_session.execute(
                    select(func.count()).where(MyTrialDataHubEmbedding.data_hub_id == file_id)
                )).scalar()
                if count > 0:
                    self._embeddings_confirmed.add(ref)
                    return True

                # Fetch s3_url + file_name via parent session (read-only)
                dh_row = (await self.db_session.execute(
                    select(MyTrialDataHub.s3_url, MyTrialDataHub.file_name).where(MyTrialDataHub.id == file_id)
                )).one_or_none()
                if not dh_row or not dh_row.s3_url:
                    logger.warning("Data hub item %d has no s3_url — cannot extract content", file_id)
                    return False

                logger.info("On-demand extraction for data hub item %d (%s)", file_id, dh_row.file_name)

                # Download + parse outside any session (CPU/IO bound)
                # process_file is CPU+blocking-IO bound (docling + Bedrock vision) —
                # must run off the event loop.
                loop = asyncio.get_event_loop()
                file_bytes = await loop.run_in_executor(None, MediaBucketS3Storage().download, dh_row.s3_url)
                extracted_text, embedding_items = await loop.run_in_executor(
                    None, process_file, file_bytes, dh_row.file_name or f"document_{file_id}"
                )
                if not embedding_items:
                    logger.warning("No embeddable content found in data hub item %d", file_id)
                    return False

                computed_vectors = await embed_parallel(embedding_items, BedrockEmbedder())

                embed_rows = [
                    {
                        "data_hub_id": file_id,
                        "embedding_type": item.embedding_type,
                        "chunk_index": item.chunk_index,
                        "chunk_metadata": item.chunk_metadata,
                        "text_content": item.text_content,
                        "content_token_length": len(item.text_content) // 4 if not item.image_bytes else None,
                        "embedding": vec,
                    }
                    for item, vec in zip(embedding_items, computed_vectors)
                ]

                # Write in a fresh session so we never commit the parent agent session
                async with get_multi_db_session("portal") as db:
                    await db.execute(pg_insert(MyTrialDataHubEmbedding).values(embed_rows))
                    dh_write = await db.get(MyTrialDataHub, file_id)
                    if dh_write:
                        dh_write.content = extracted_text or dh_write.content
                    await db.commit()

                logger.info(
                    "On-demand extraction complete for data hub item %d — %d embedding(s) generated",
                    file_id, len(embedding_items),
                )
                self._embeddings_confirmed.add(ref)
                return True

            elif source_type == "kb":
                # Check using the parent session (read-only, safe)
                count = (await self.db_session.execute(
                    select(func.count()).where(KnowledgeBaseEmbedding.knowledge_base_id == file_id)
                )).scalar()
                if count > 0:
                    self._embeddings_confirmed.add(ref)
                    return True

                # Fetch content via parent session (read-only, safe)
                kb_row = (await self.db_session.execute(
                    select(KnowledgeBase.content).where(KnowledgeBase.id == file_id)
                )).one_or_none()
                if not kb_row or not kb_row.content:
                    logger.warning("KB item %d has no content to embed", file_id)
                    return False

                content = kb_row.content

                # Chunk the text (same pipeline as data hub / research agent)
                embedding_items = text_to_embedding_items(content)
                embedder = BedrockEmbedder(embedding_purpose=BedrockEmbedderConfig.INDEX_PURPOSE)
                computed_vectors = await embed_parallel(embedding_items, embedder)

                if not computed_vectors:
                    logger.warning("Bedrock returned no vectors for KB item %d", file_id)
                    return False

                embed_rows = [
                    {
                        "knowledge_base_id": file_id,
                        "embedding_type": item.embedding_type,
                        "chunk_index": item.chunk_index,
                        "text_content": item.text_content,
                        "content_token_length": len(item.text_content) // 4,
                        "embedding": vec,
                    }
                    for item, vec in zip(embedding_items, computed_vectors)
                ]

                # Write in a fresh session so we never commit the parent agent session
                async with get_multi_db_session("portal") as db:
                    await db.execute(pg_insert(KnowledgeBaseEmbedding).values(embed_rows))
                    await db.commit()

                logger.info(
                    "On-demand embedding complete for KB item %d — %d chunk(s) generated",
                    file_id, len(embedding_items),
                )
                self._embeddings_confirmed.add(ref)
                return True

        except Exception as exc:
            logger.error("Failed to ensure embeddings for %s:%d: %s", source_type, file_id, exc)
        return False

    async def search_file_content(self, file_ref: str, query: str, max_chunks: int = 5) -> str:
        """
        Semantic search within an attached file's chunked embeddings.

        Instead of returning the entire document (which could be 200+ pages),
        returns the most relevant chunks matching the query. If no embeddings
        exist, generates them automatically before searching.

        Args:
            file_ref: 'dh:<id>' or 'kb:<id>'
            query: What to search for within the file
            max_chunks: Max chunks to return (default 5)
        """
        if file_ref not in self._files:
            return f"File '{file_ref}' is not in the attached files list."

        try:
            from sqlalchemy import func, literal, desc

            parts = file_ref.split(":", 1)
            if len(parts) != 2:
                return f"Invalid file reference: '{file_ref}'"

            source_type, id_str = parts
            file_id = int(id_str)
            info = self._files[file_ref]

            # Ensure embeddings exist (generate if missing)
            has_embeddings = await self._ensure_embeddings_exist(source_type, file_id)
            if not has_embeddings:
                return f"No content available for {file_ref}. The file may be empty or not yet processed."

            # Get query embedding
            embedder = BedrockEmbedder(embedding_purpose=BedrockEmbedderConfig.QUERY_PURPOSE)
            embedding = embedder.get_text_embeddings([query])[query]["embedding"]

            if source_type == "dh":
                from common.sqlalchemy_models.my_trials._main.data_hub import MyTrialDataHubEmbedding
                similarity_expr = func.coalesce(
                    literal(1) - MyTrialDataHubEmbedding.embedding.cosine_distance(embedding), 0
                )
                stmt = (
                    select(
                        MyTrialDataHubEmbedding.text_content,
                        MyTrialDataHubEmbedding.embedding_type,
                        MyTrialDataHubEmbedding.chunk_index,
                        similarity_expr.label("similarity"),
                    )
                    .where(MyTrialDataHubEmbedding.data_hub_id == file_id)
                    .order_by(desc("similarity"))
                    .limit(max_chunks)
                )
            elif source_type == "kb":
                similarity_expr = func.coalesce(
                    literal(1) - KnowledgeBaseEmbedding.embedding.cosine_distance(embedding), 0
                )
                stmt = (
                    select(
                        KnowledgeBaseEmbedding.text_content,
                        KnowledgeBaseEmbedding.embedding_type,
                        KnowledgeBaseEmbedding.chunk_index,
                        similarity_expr.label("similarity"),
                    )
                    .where(KnowledgeBaseEmbedding.knowledge_base_id == file_id)
                    .order_by(desc("similarity"))
                    .limit(max_chunks)
                )
            else:
                return f"Unknown source type: '{source_type}'"

            result = await self.db_session.execute(stmt)
            rows = result.all()

            if not rows:
                return f"No matching content found in {file_ref} for '{query}'."

            output_parts = [f'=== Relevant sections from "{info.title}" ({info.file_type}) ===\n']
            for row in rows:
                similarity_pct = round(row.similarity * 100, 1)
                chunk_label = f"chunk {row.chunk_index}" if row.chunk_index is not None else row.embedding_type
                output_parts.append(f"--- [{chunk_label}] (relevance: {similarity_pct}%) ---")
                output_parts.append(row.text_content)
                output_parts.append("")

            return "\n".join(output_parts)

        except Exception as exc:
            logger.error("Failed to search %s for '%s': %s", file_ref, query[:50], exc)
            return f"Error searching {file_ref}: {str(exc)}"


def parse_file_refs(refs: List[str]) -> tuple[List[int], List[int]]:
    """Parse scratchpad file refs back into data_hub_ids and kb_ids."""
    data_hub_ids = []
    kb_ids = []
    for ref in refs:
        try:
            source_type, id_str = ref.split(":", 1)
            file_id = int(id_str)
            if source_type == "dh":
                data_hub_ids.append(file_id)
            elif source_type == "kb":
                kb_ids.append(file_id)
        except (ValueError, IndexError):
            logger.warning("Invalid file ref: %s", ref)
    return data_hub_ids, kb_ids
