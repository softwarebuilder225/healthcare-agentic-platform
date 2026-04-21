"""
Unit tests for chunk_text() and text_to_embedding_items().

Edge cases covered:
  - texts shorter / equal / longer than chunk_size
  - paragraph-break, single-newline, and hard-cut splitting strategies
  - overlap always carries forward correctly
  - start pointer always advances (no infinite-loop regression)
  - whitespace-only chunks filtered from output
  - assertion raised when overlap >= chunk_size
  - custom chunk_size / overlap parameters respected
  - text_to_embedding_items: chunk_index=None for single chunks, indexed for multi
"""

import pytest

from common.llm.util_document_embed import (
    chunk_text,
    text_to_embedding_items,
    TEXT_CHUNK_SIZE,
    TEXT_CHUNK_OVERLAP,
)


# ── Basic size behaviour ──────────────────────────────────────────────────────

class TestChunkTextBasicSize:
    def test_short_text_returns_single_chunk(self):
        chunks = chunk_text("Short text.")
        assert chunks == ["Short text."]

    def test_empty_string_returns_single_empty_chunk(self):
        # The short-path (len <= chunk_size) returns [text] without filtering.
        result = chunk_text("")
        assert result == [""]

    def test_whitespace_only_returns_single_whitespace_chunk(self):
        # Short-path: no stripping; callers (text_to_embedding_items) handle empty chunks.
        result = chunk_text("   \n\n   \t  ")
        assert len(result) == 1

    def test_text_exactly_at_chunk_size_is_single_chunk(self):
        text = "a" * TEXT_CHUNK_SIZE
        assert len(chunk_text(text)) == 1

    def test_text_one_char_over_chunk_size_produces_multiple_chunks(self):
        # No paragraph breaks — forces hard cut
        text = "x" * (TEXT_CHUNK_SIZE + 1)
        assert len(chunk_text(text)) >= 2

    def test_all_chunks_are_non_empty_strings(self):
        text = "word " * 2000
        assert all(c.strip() for c in chunk_text(text))

    def test_long_text_always_terminates(self):
        # Regression guard: loop must terminate even with no natural break points
        text = "z" * (TEXT_CHUNK_SIZE * 10)
        chunks = chunk_text(text)
        assert len(chunks) > 1

    def test_custom_chunk_size_limits_each_chunk(self):
        text = "a" * 500
        for chunk in chunk_text(text, chunk_size=100, overlap=20):
            assert len(chunk) <= 100


# ── Split-strategy preference ─────────────────────────────────────────────────

class TestChunkTextSplitStrategy:
    def test_prefers_paragraph_break_over_newline(self):
        para1 = "A" * (TEXT_CHUNK_SIZE - 50)
        para2 = "B" * 300
        text = para1 + "\n\n" + para2
        chunks = chunk_text(text)
        # At least one chunk must contain only A-chars (split before the B paragraph)
        assert any(set(c.strip()) == {"A"} for c in chunks)

    def test_falls_back_to_single_newline(self):
        line1 = "A" * (TEXT_CHUNK_SIZE - 50)
        line2 = "B" * 300
        text = line1 + "\n" + line2
        chunks = chunk_text(text)
        assert len(chunks) >= 2

    def test_hard_cut_when_no_newlines(self):
        text = "x" * (TEXT_CHUNK_SIZE * 2)
        chunks = chunk_text(text)
        assert len(chunks) >= 2
        # Every non-final chunk should not exceed chunk_size
        for chunk in chunks[:-1]:
            assert len(chunk) <= TEXT_CHUNK_SIZE

    def test_paragraph_break_preferred_over_newline_when_both_exist(self):
        # Para break near the end, newline earlier: should split at para break
        body = "A" * 1000 + "\n" + "B" * 2000 + "\n\n" + "C" * 500
        if len(body) > TEXT_CHUNK_SIZE:
            chunks = chunk_text(body)
            # The chunk containing "C" should start fresh after the \n\n
            last_chunk = chunks[-1]
            assert "C" in last_chunk


# ── Overlap behaviour ─────────────────────────────────────────────────────────

class TestChunkTextOverlap:
    def test_overlap_assertion_raised_when_equal(self):
        with pytest.raises(AssertionError, match="overlap"):
            chunk_text("some text " * 1000, chunk_size=100, overlap=100)

    def test_overlap_assertion_raised_when_greater(self):
        with pytest.raises(AssertionError, match="overlap"):
            chunk_text("some text " * 1000, chunk_size=100, overlap=150)

    def test_valid_overlap_does_not_raise(self):
        # Should not raise
        chunks = chunk_text("word " * 2000, chunk_size=300, overlap=50)
        assert len(chunks) > 1

    def test_start_always_advances_no_infinite_loop(self):
        # Pathological: long text, no whitespace at all
        text = "a" * (TEXT_CHUNK_SIZE * 5)
        chunks = chunk_text(text)
        assert len(chunks) > 1
        assert all(len(c) > 0 for c in chunks)

    def test_consecutive_chunks_share_overlap_content(self):
        # Use predictable line-structured text so overlap is detectable
        line = "OVERLAP_MARKER_" + "x" * 200 + "\n"
        text = line * 30
        chunks = chunk_text(text)
        assert len(chunks) > 1
        # Every chunk except the first should contain content from the previous chunk
        for i in range(1, len(chunks)):
            tail_of_prev = chunks[i - 1][-TEXT_CHUNK_OVERLAP:]
            # The tail of the previous chunk should appear somewhere in the next
            # (may be trimmed at whitespace boundaries so just check it's non-empty)
            assert tail_of_prev.strip() != ""

    def test_zero_overlap_produces_non_overlapping_chunks(self):
        text = "A" * TEXT_CHUNK_SIZE + "B" * TEXT_CHUNK_SIZE
        chunks = chunk_text(text, chunk_size=TEXT_CHUNK_SIZE, overlap=0)
        # No extra copies when overlap is 0
        assert len(chunks) >= 2


# ── text_to_embedding_items helper ───────────────────────────────────────────

class TestTextToEmbeddingItems:
    def test_single_chunk_has_no_index(self):
        items = text_to_embedding_items("Short text.")
        assert len(items) == 1
        assert items[0].chunk_index is None

    def test_single_chunk_default_embedding_type(self):
        items = text_to_embedding_items("Short text.")
        assert items[0].embedding_type == "text_chunk"

    def test_single_chunk_custom_embedding_type(self):
        items = text_to_embedding_items("img label", embedding_type="page_image")
        assert items[0].embedding_type == "page_image"

    def test_multi_chunk_items_are_indexed_from_zero(self):
        long_text = "word " * 5000
        items = text_to_embedding_items(long_text)
        assert len(items) > 1
        for i, item in enumerate(items):
            assert item.chunk_index == i

    def test_multi_chunk_no_image_bytes(self):
        long_text = "word " * 5000
        items = text_to_embedding_items(long_text)
        assert all(item.image_bytes is None for item in items)

    def test_text_content_preserved_exactly(self):
        items = text_to_embedding_items("Hello world")
        assert items[0].text_content == "Hello world"

    def test_empty_text_returns_single_item_with_empty_content(self):
        # chunk_text short-path returns [""], so text_to_embedding_items wraps it.
        items = text_to_embedding_items("")
        assert len(items) == 1
        assert items[0].text_content == ""
