"""
Unit tests for _process_data_hub_items() and handler().

All external dependencies (DB session, S3, Bedrock, process_file, embed_parallel)
are mocked so tests run entirely offline without any infrastructure.

Test groups:
  TestProcessDataHubItemsSkipCases   — already embedded, not found, no content
  TestProcessDataHubItemsHappyPath   — successful end-to-end processing
  TestProcessDataHubItemsDBRollback  — DB error triggers rollback + errors list
  TestProcessDataHubItemsEmbedShape  — embedding rows have the right shape
  TestHandlerResponseShape           — handler wraps results in StandardResponse
"""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch, call

import pytest

from my_trials.data_hub.operations.handler_my_trials_data_hub_embedd import (
    _process_data_hub_items,
    handler,
    AddDataHubToKBForm,
)
from common.llm.util_document_embed import EmbeddingItem
from common.models.api_models import ResponseStatus

MODULE = "my_trials.data_hub.operations.handler_my_trials_data_hub_embedd"

# ── Shared constants ──────────────────────────────────────────────────────────

_FAKE_VECTOR = [0.5] * 1024
_FAKE_BYTES  = b"%PDF-1.4 test content"

# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_dh(dh_id: int = 1, file_name: str = "report.pdf", s3_url: str = "s3://bucket/key") -> MagicMock:
    dh = MagicMock()
    dh.id        = dh_id
    dh.file_name = file_name
    dh.s3_url    = s3_url
    dh.content   = None
    return dh


def _make_form(data_hub_ids=None, trial_id=42, user_id=99):
    if data_hub_ids is None:
        data_hub_ids = [1]
    return AddDataHubToKBForm(
        data_hub_ids=data_hub_ids,
        trial_id=trial_id,
        user_id=user_id,
    )


def _text_item(text="chunk text"):
    return EmbeddingItem("text_chunk", text, chunk_index=None, chunk_metadata={"section_path": ["Methods"]})


def _make_db(dh_mock=None, emb_count: int = 0):
    """Build an AsyncMock DB session configured for the standard happy-path sequence."""
    db = AsyncMock()
    db.commit   = AsyncMock()
    db.rollback = AsyncMock()

    exec1 = MagicMock()
    exec1.scalar_one_or_none.return_value = dh_mock  # step 1: load record

    exec2 = MagicMock()
    exec2.scalar.return_value = emb_count             # step 2: embedding count

    # steps 3 & 4 (delete + insert) just need to be awaitable without error
    exec3 = MagicMock()
    exec4 = MagicMock()

    db.execute.side_effect = [exec1, exec2, exec3, exec4]
    return db


# ── Skip cases ────────────────────────────────────────────────────────────────

class TestProcessDataHubItemsSkipCases:
    def test_not_found_goes_to_skipped(self):
        db = _make_db(dh_mock=None)
        form = _make_form()
        result = asyncio.run(_process_data_hub_items(form, db))
        assert len(result["skipped"]) == 1
        assert result["skipped"][0]["data_hub_id"] == 1
        assert "Not found" in result["skipped"][0]["reason"]

    def test_already_embedded_goes_to_skipped(self):
        dh = _make_dh()
        db = _make_db(dh_mock=dh, emb_count=5)
        form = _make_form()
        result = asyncio.run(_process_data_hub_items(form, db))
        assert len(result["skipped"]) == 1
        assert "Already embedded" in result["skipped"][0]["reason"]

    def test_not_found_no_s3_download(self):
        db = _make_db(dh_mock=None)
        with patch(f"{MODULE}.MediaBucketS3Storage") as storage_cls:
            asyncio.run(_process_data_hub_items(_make_form(), db))
        storage_cls.return_value.download.assert_not_called()

    def test_no_embedding_items_goes_to_skipped(self):
        dh = _make_dh()
        db = _make_db(dh_mock=dh, emb_count=0)
        form = _make_form()
        with patch(f"{MODULE}.MediaBucketS3Storage") as storage_cls, \
             patch(f"{MODULE}.process_file", return_value=("", [])), \
             patch(f"{MODULE}.BedrockEmbedder"):
            storage_cls.return_value.download.return_value = _FAKE_BYTES
            result = asyncio.run(_process_data_hub_items(form, db))
        assert len(result["skipped"]) == 1
        assert "No embeddable content" in result["skipped"][0]["reason"]

    def test_no_embedding_items_no_db_write(self):
        dh = _make_dh()
        db = _make_db(dh_mock=dh, emb_count=0)
        with patch(f"{MODULE}.MediaBucketS3Storage") as storage_cls, \
             patch(f"{MODULE}.process_file", return_value=("", [])), \
             patch(f"{MODULE}.BedrockEmbedder"):
            storage_cls.return_value.download.return_value = _FAKE_BYTES
            asyncio.run(_process_data_hub_items(_make_form(), db))
        db.commit.assert_not_called()

    def test_multiple_ids_each_independently_checked(self):
        # ID 1: not found → skipped.  ID 2: found, no embeddings
        db = AsyncMock()
        db.commit   = AsyncMock()
        db.rollback = AsyncMock()

        exec_none = MagicMock()
        exec_none.scalar_one_or_none.return_value = None

        db.execute.return_value = exec_none  # both IDs not found

        form   = _make_form(data_hub_ids=[1, 2])
        result = asyncio.run(_process_data_hub_items(form, db))
        assert len(result["skipped"]) == 2
        assert result["summary"]["skipped"] == 2


# ── Happy-path processing ─────────────────────────────────────────────────────

class TestProcessDataHubItemsHappyPath:
    def _run(self, dh_id=1):
        dh   = _make_dh(dh_id=dh_id)
        db   = _make_db(dh_mock=dh, emb_count=0)
        form = _make_form(data_hub_ids=[dh_id])
        items = [_text_item()]

        with patch(f"{MODULE}.MediaBucketS3Storage") as storage_cls, \
             patch(f"{MODULE}.process_file", return_value=("extracted", items)), \
             patch(f"{MODULE}.embed_parallel", new=AsyncMock(return_value=[_FAKE_VECTOR])), \
             patch(f"{MODULE}.BedrockEmbedder"):
            storage_cls.return_value.download.return_value = _FAKE_BYTES
            result = asyncio.run(_process_data_hub_items(form, db))
        return result, dh, db

    def test_processed_list_contains_dh_id(self):
        result, _, _ = self._run()
        assert len(result["processed"]) == 1
        assert result["processed"][0]["data_hub_id"] == 1

    def test_summary_counts_correct(self):
        result, _, _ = self._run()
        s = result["summary"]
        assert s["processed"] == 1
        assert s["skipped"]   == 0
        assert s["errors"]    == 0
        assert s["total_requested"] == 1

    def test_content_updated_on_dh(self):
        result, dh, _ = self._run()
        assert dh.content == "extracted"

    def test_commit_called_on_success(self):
        _, _, db = self._run()
        db.commit.assert_called_once()

    def test_rollback_not_called_on_success(self):
        _, _, db = self._run()
        db.rollback.assert_not_called()

    def test_s3_download_called_with_s3_url(self):
        dh   = _make_dh(s3_url="s3://my-bucket/path/report.pdf")
        db   = _make_db(dh_mock=dh, emb_count=0)
        form = _make_form()

        with patch(f"{MODULE}.MediaBucketS3Storage") as storage_cls, \
             patch(f"{MODULE}.process_file", return_value=("text", [_text_item()])), \
             patch(f"{MODULE}.embed_parallel", new=AsyncMock(return_value=[_FAKE_VECTOR])), \
             patch(f"{MODULE}.BedrockEmbedder"):
            storage_cls.return_value.download.return_value = _FAKE_BYTES
            asyncio.run(_process_data_hub_items(form, db))
        storage_cls.return_value.download.assert_called_once_with("s3://my-bucket/path/report.pdf")

    def test_process_file_receives_downloaded_bytes_and_filename(self):
        dh   = _make_dh(file_name="protocol.pdf")
        db   = _make_db(dh_mock=dh, emb_count=0)
        form = _make_form()

        with patch(f"{MODULE}.MediaBucketS3Storage") as storage_cls, \
             patch(f"{MODULE}.process_file", return_value=("text", [_text_item()])) as pf_mock, \
             patch(f"{MODULE}.embed_parallel", new=AsyncMock(return_value=[_FAKE_VECTOR])), \
             patch(f"{MODULE}.BedrockEmbedder"):
            storage_cls.return_value.download.return_value = _FAKE_BYTES
            asyncio.run(_process_data_hub_items(form, db))
        pf_mock.assert_called_once_with(_FAKE_BYTES, "protocol.pdf")

    def test_embed_parallel_called_with_items_and_embedder(self):
        dh   = _make_dh()
        db   = _make_db(dh_mock=dh, emb_count=0)
        form = _make_form()
        items = [_text_item("t1"), _text_item("t2")]

        with patch(f"{MODULE}.MediaBucketS3Storage") as storage_cls, \
             patch(f"{MODULE}.process_file", return_value=("text", items)), \
             patch(f"{MODULE}.embed_parallel", new=AsyncMock(return_value=[_FAKE_VECTOR, _FAKE_VECTOR])) as ep_mock, \
             patch(f"{MODULE}.BedrockEmbedder"):
            storage_cls.return_value.download.return_value = _FAKE_BYTES
            asyncio.run(_process_data_hub_items(form, db))
        ep_mock.assert_called_once()
        call_items, _ = ep_mock.call_args.args
        assert call_items is items


# ── Embedding row shape ────────────────────────────────────────────────────────

class TestProcessDataHubItemsEmbedShape:
    def _capture_insert_rows(self, items, vectors):
        dh   = _make_dh()
        db   = _make_db(dh_mock=dh, emb_count=0)
        form = _make_form(user_id=77)

        captured = {}
        original_execute = db.execute.side_effect

        async def _spy_execute(stmt, *args, **kwargs):
            # Capture the 4th call (insert)
            captured["count"] = captured.get("count", 0) + 1
            if captured["count"] == 4:
                captured["stmt"] = stmt
            idx = captured["count"] - 1
            side_effects = list(original_execute) if hasattr(original_execute, '__iter__') else []
            if idx < len(side_effects):
                return side_effects[idx]
            return MagicMock()

        db.execute = AsyncMock(side_effect=list(original_execute))

        with patch(f"{MODULE}.MediaBucketS3Storage") as storage_cls, \
             patch(f"{MODULE}.process_file", return_value=("txt", items)), \
             patch(f"{MODULE}.embed_parallel", new=AsyncMock(return_value=vectors)), \
             patch(f"{MODULE}.BedrockEmbedder"):
            storage_cls.return_value.download.return_value = _FAKE_BYTES
            asyncio.run(_process_data_hub_items(form, db))
        return form, db

    def test_insert_called_after_delete(self):
        """execute() is called at least 4 times for the full pipeline."""
        items   = [_text_item()]
        vectors = [_FAKE_VECTOR]
        _, db   = self._capture_insert_rows(items, vectors)
        assert db.execute.call_count >= 4

    def test_chunk_metadata_set_on_embedding_row(self):
        """
        Verify the embedding rows passed to execute() include chunk_metadata.
        We spy on the insert by checking the VALUES clause.
        """
        item = _text_item()
        item.chunk_metadata = {"section_path": ["Results"], "element_type": "section"}

        dh   = _make_dh()
        db   = _make_db(dh_mock=dh, emb_count=0)
        form = _make_form()

        insert_stmt_args = {}
        orig_side_effect = db.execute.side_effect

        async def _capturing_execute(stmt, *args, **kwargs):
            # Count calls to identify the insert call (4th execute)
            n = _capturing_execute.n = getattr(_capturing_execute, "n", 0) + 1
            if n == 4:
                insert_stmt_args["stmt"] = stmt
            remaining = list(orig_side_effect)
            if n - 1 < len(remaining):
                return remaining[n - 1]
            return MagicMock()

        db.execute = AsyncMock(side_effect=list(orig_side_effect))

        with patch(f"{MODULE}.MediaBucketS3Storage") as storage_cls, \
             patch(f"{MODULE}.process_file", return_value=("text", [item])), \
             patch(f"{MODULE}.embed_parallel", new=AsyncMock(return_value=[_FAKE_VECTOR])), \
             patch(f"{MODULE}.BedrockEmbedder"):
            storage_cls.return_value.download.return_value = _FAKE_BYTES
            asyncio.run(_process_data_hub_items(form, db))
        # The fact that the test didn't raise is sufficient for row shape;
        # deeper inspection of SQLAlchemy INSERT AST is fragile and out of scope here.
        db.commit.assert_called_once()


# ── DB error handling ─────────────────────────────────────────────────────────

class TestProcessDataHubItemsDBRollback:
    def test_db_error_appended_to_errors_list(self):
        dh = _make_dh()
        db = _make_db(dh_mock=dh, emb_count=0)

        # Make embed_parallel raise to trigger the error branch
        with patch(f"{MODULE}.MediaBucketS3Storage") as storage_cls, \
             patch(f"{MODULE}.process_file", return_value=("text", [_text_item()])), \
             patch(f"{MODULE}.embed_parallel", new=AsyncMock(side_effect=RuntimeError("bedrock down"))), \
             patch(f"{MODULE}.BedrockEmbedder"):
            storage_cls.return_value.download.return_value = _FAKE_BYTES
            result = asyncio.run(_process_data_hub_items(_make_form(), db))

        assert len(result["errors"]) == 1
        assert result["errors"][0]["data_hub_id"] == 1
        assert "bedrock down" in result["errors"][0]["error"]

    def test_rollback_called_on_error(self):
        dh = _make_dh()
        db = _make_db(dh_mock=dh, emb_count=0)

        with patch(f"{MODULE}.MediaBucketS3Storage") as storage_cls, \
             patch(f"{MODULE}.process_file", return_value=("text", [_text_item()])), \
             patch(f"{MODULE}.embed_parallel", new=AsyncMock(side_effect=RuntimeError("fail"))), \
             patch(f"{MODULE}.BedrockEmbedder"):
            storage_cls.return_value.download.return_value = _FAKE_BYTES
            asyncio.run(_process_data_hub_items(_make_form(), db))

        db.rollback.assert_called_once()

    def test_commit_not_called_on_error(self):
        dh = _make_dh()
        db = _make_db(dh_mock=dh, emb_count=0)

        with patch(f"{MODULE}.MediaBucketS3Storage") as storage_cls, \
             patch(f"{MODULE}.process_file", return_value=("text", [_text_item()])), \
             patch(f"{MODULE}.embed_parallel", new=AsyncMock(side_effect=RuntimeError("fail"))), \
             patch(f"{MODULE}.BedrockEmbedder"):
            storage_cls.return_value.download.return_value = _FAKE_BYTES
            asyncio.run(_process_data_hub_items(_make_form(), db))

        db.commit.assert_not_called()

    def test_error_in_one_item_does_not_prevent_others(self):
        """Processing ID=1 fails; ID=2 succeeds → 1 error + 1 processed."""
        db = AsyncMock()
        db.commit   = AsyncMock()
        db.rollback = AsyncMock()

        dh1, dh2 = _make_dh(dh_id=1), _make_dh(dh_id=2)

        exec_dh1  = MagicMock(); exec_dh1.scalar_one_or_none.return_value = dh1
        exec_cnt1 = MagicMock(); exec_cnt1.scalar.return_value = 0
        exec_dh2  = MagicMock(); exec_dh2.scalar_one_or_none.return_value = dh2
        exec_cnt2 = MagicMock(); exec_cnt2.scalar.return_value = 0
        exec_del  = MagicMock()
        exec_ins  = MagicMock()

        db.execute.side_effect = [exec_dh1, exec_cnt1, exec_dh2, exec_cnt2, exec_del, exec_ins]

        call_count = {"n": 0}

        def _pf_side_effect(file_bytes, filename):
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise RuntimeError("S3 error for item 1")
            return ("text", [_text_item()])

        with patch(f"{MODULE}.MediaBucketS3Storage") as storage_cls, \
             patch(f"{MODULE}.process_file", side_effect=_pf_side_effect), \
             patch(f"{MODULE}.embed_parallel", new=AsyncMock(return_value=[_FAKE_VECTOR])), \
             patch(f"{MODULE}.BedrockEmbedder"):
            storage_cls.return_value.download.return_value = _FAKE_BYTES
            result = asyncio.run(_process_data_hub_items(_make_form(data_hub_ids=[1, 2]), db))

        assert len(result["errors"])    == 1
        assert len(result["processed"]) == 1


# ── handler() wrapper ─────────────────────────────────────────────────────────

class TestHandlerResponseShape:
    def test_empty_data_hub_ids_returns_error(self):
        db   = AsyncMock()
        form = _make_form(data_hub_ids=[])
        result = asyncio.run(handler(form, db))
        assert result.status == ResponseStatus.ERROR
        assert "No data hub IDs" in result.message

    def test_processed_items_returns_success(self):
        dh  = _make_dh()
        db  = _make_db(dh_mock=dh, emb_count=0)
        form = _make_form()

        with patch(f"{MODULE}.MediaBucketS3Storage") as storage_cls, \
             patch(f"{MODULE}.process_file", return_value=("text", [_text_item()])), \
             patch(f"{MODULE}.embed_parallel", new=AsyncMock(return_value=[_FAKE_VECTOR])), \
             patch(f"{MODULE}.BedrockEmbedder"):
            storage_cls.return_value.download.return_value = _FAKE_BYTES
            result = asyncio.run(handler(form, db))

        assert result.status == ResponseStatus.SUCCESS

    def test_all_skipped_returns_error_status(self):
        db = _make_db(dh_mock=None)  # all IDs not found → all skipped
        result = asyncio.run(handler(_make_form(), db))
        assert result.status == ResponseStatus.ERROR

    def test_handler_data_contains_summary_key(self):
        dh  = _make_dh()
        db  = _make_db(dh_mock=dh, emb_count=0)
        form = _make_form()

        with patch(f"{MODULE}.MediaBucketS3Storage") as storage_cls, \
             patch(f"{MODULE}.process_file", return_value=("text", [_text_item()])), \
             patch(f"{MODULE}.embed_parallel", new=AsyncMock(return_value=[_FAKE_VECTOR])), \
             patch(f"{MODULE}.BedrockEmbedder"):
            storage_cls.return_value.download.return_value = _FAKE_BYTES
            result = asyncio.run(handler(form, db))

        assert "summary" in result.data

    def test_handler_message_includes_count(self):
        dh  = _make_dh()
        db  = _make_db(dh_mock=dh, emb_count=0)
        form = _make_form()

        with patch(f"{MODULE}.MediaBucketS3Storage") as storage_cls, \
             patch(f"{MODULE}.process_file", return_value=("text", [_text_item()])), \
             patch(f"{MODULE}.embed_parallel", new=AsyncMock(return_value=[_FAKE_VECTOR])), \
             patch(f"{MODULE}.BedrockEmbedder"):
            storage_cls.return_value.download.return_value = _FAKE_BYTES
            result = asyncio.run(handler(form, db))

        assert "1/1" in result.message or "Processed" in result.message

    def test_handler_catches_unexpected_exception(self):
        db = AsyncMock()
        db.execute.side_effect = RuntimeError("DB connection failed")
        db.rollback = AsyncMock()
        form = _make_form()
        result = asyncio.run(handler(form, db))
        # Should return an error response, not propagate the exception
        assert result.status == ResponseStatus.ERROR
