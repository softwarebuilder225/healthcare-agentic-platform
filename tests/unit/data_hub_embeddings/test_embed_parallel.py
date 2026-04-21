"""
Unit tests for embed_parallel().

embed_parallel() is an async function that fans out embedding calls across
a ThreadPoolExecutor, routing text items to get_text_embedding() and
image items to get_image_embedding().

Covers:
  - Empty item list → empty vector list
  - Text items routed to get_text_embedding
  - Image items routed to get_image_embedding
  - Mixed items each routed to the correct call
  - Result order matches input order
  - Returns same count as input items
  - Max-workers parameter accepted without error
"""

import asyncio
from unittest.mock import MagicMock, call

import pytest

from common.llm.util_document_embed import embed_parallel, EmbeddingItem
from common.llm.util_bedrock_embed import BedrockEmbedder

# Deterministic test vectors
TEXT_VEC  = [0.1] * 1024
IMAGE_VEC = [0.9] * 1024

_TINY_PNG = (
    b'\x89PNG\r\n\x1a\n'
    b'\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x00\x00\x00\x00'
    b':~\x9bU'
    b'\x00\x00\x00\nIDATx\x9cc`\x00\x00\x00\x02\x00\x01\xe2!\xbc3'
    b'\x00\x00\x00\x00IEND\xaeB`\x82'
)


def _make_embedder(text_vec=None, image_vec=None):
    m = MagicMock(spec=BedrockEmbedder)
    m.get_text_embedding.return_value  = text_vec  or TEXT_VEC
    m.get_image_embedding.return_value = image_vec or IMAGE_VEC
    return m


def _text_item(content="some text"):
    return EmbeddingItem("text_chunk", content)


def _image_item(png_bytes=_TINY_PNG):
    return EmbeddingItem("full_image", "[Image]", png_bytes, "png")


# ── Empty input ───────────────────────────────────────────────────────────────

class TestEmbedParallelEmpty:
    def test_empty_input_returns_empty_list(self):
        embedder = _make_embedder()
        result = asyncio.run(embed_parallel([], embedder))
        assert result == []

    def test_empty_input_no_aws_calls(self):
        embedder = _make_embedder()
        asyncio.run(embed_parallel([], embedder))
        embedder.get_text_embedding.assert_not_called()
        embedder.get_image_embedding.assert_not_called()


# ── Text items ────────────────────────────────────────────────────────────────

class TestEmbedParallelTextItems:
    def test_single_text_item_calls_get_text_embedding(self):
        embedder = _make_embedder()
        item = _text_item("clinical text")
        asyncio.run(embed_parallel([item], embedder))
        embedder.get_text_embedding.assert_called_once_with("clinical text")

    def test_single_text_item_returns_correct_vector(self):
        embedder = _make_embedder()
        result = asyncio.run(embed_parallel([_text_item()], embedder))
        assert result == [TEXT_VEC]

    def test_three_text_items_all_routed_to_text_embedding(self):
        embedder = _make_embedder()
        items = [_text_item(f"text {i}") for i in range(3)]
        asyncio.run(embed_parallel(items, embedder))
        assert embedder.get_text_embedding.call_count == 3
        embedder.get_image_embedding.assert_not_called()

    def test_text_items_content_passed_correctly(self):
        embedder = _make_embedder()
        items = [_text_item("alpha"), _text_item("beta")]
        asyncio.run(embed_parallel(items, embedder))
        calls = [c.args[0] for c in embedder.get_text_embedding.call_args_list]
        assert "alpha" in calls
        assert "beta" in calls


# ── Image items ───────────────────────────────────────────────────────────────

class TestEmbedParallelImageItems:
    def test_single_image_item_calls_get_image_embedding(self):
        embedder = _make_embedder()
        item = _image_item()
        asyncio.run(embed_parallel([item], embedder))
        embedder.get_image_embedding.assert_called_once()

    def test_image_embedding_receives_bytes_and_format(self):
        embedder = _make_embedder()
        item = EmbeddingItem("full_image", "[Img]", _TINY_PNG, "png")
        asyncio.run(embed_parallel([item], embedder))
        args = embedder.get_image_embedding.call_args.args
        assert args[0] == _TINY_PNG
        assert args[1] == "png"

    def test_single_image_item_returns_image_vector(self):
        embedder = _make_embedder()
        result = asyncio.run(embed_parallel([_image_item()], embedder))
        assert result == [IMAGE_VEC]

    def test_image_item_does_not_call_text_embedding(self):
        embedder = _make_embedder()
        asyncio.run(embed_parallel([_image_item()], embedder))
        embedder.get_text_embedding.assert_not_called()


# ── Mixed items ───────────────────────────────────────────────────────────────

class TestEmbedParallelMixedItems:
    def test_text_and_image_both_routed_correctly(self):
        embedder = _make_embedder()
        items = [_text_item("hello"), _image_item()]
        asyncio.run(embed_parallel(items, embedder))
        embedder.get_text_embedding.assert_called_once()
        embedder.get_image_embedding.assert_called_once()

    def test_mixed_result_count_matches_input_count(self):
        embedder = _make_embedder()
        items = [_text_item(), _image_item(), _text_item()]
        result = asyncio.run(embed_parallel(items, embedder))
        assert len(result) == 3


# ── Result ordering ───────────────────────────────────────────────────────────

class TestEmbedParallelOrdering:
    def test_result_count_matches_input_count(self):
        embedder = _make_embedder()
        items = [_text_item(f"chunk {i}") for i in range(5)]
        result = asyncio.run(embed_parallel(items, embedder))
        assert len(result) == len(items)

    def test_result_order_stable_for_large_batch(self):
        """Each item gets a distinct vector; verify the i-th result matches item i."""
        def make_vec(i):
            return [float(i)] * 1024

        embedder = MagicMock(spec=BedrockEmbedder)
        embedder.get_text_embedding.side_effect = lambda txt: make_vec(int(txt.split()[-1]))

        n = 20
        items = [_text_item(f"chunk {i}") for i in range(n)]
        result = asyncio.run(embed_parallel(items, embedder))

        assert len(result) == n
        for i, vec in enumerate(result):
            assert vec[0] == float(i), f"Item {i} has wrong vector"

    def test_single_item_result_is_list_with_one_vector(self):
        embedder = _make_embedder()
        result = asyncio.run(embed_parallel([_text_item()], embedder))
        assert isinstance(result, list)
        assert len(result) == 1
        assert isinstance(result[0], list)


# ── Shared pool (no per-call max_workers) ────────────────────────────────────

class TestEmbedParallelSharedPool:
    """embed_parallel uses _EMBED_POOL (module-level); no per-call max_workers param."""

    def test_large_batch_produces_correct_count(self):
        embedder = _make_embedder()
        items = [_text_item(f"t {i}") for i in range(5)]
        result = asyncio.run(embed_parallel(items, embedder))
        assert len(result) == 5

    def test_small_batch_produces_all_results(self):
        embedder = _make_embedder()
        items = [_text_item("a"), _text_item("b")]
        result = asyncio.run(embed_parallel(items, embedder))
        assert len(result) == 2
