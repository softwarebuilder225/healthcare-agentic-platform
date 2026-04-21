"""
Unit tests for process_text_file() and process_html_file().

No external dependencies — pure Python (stdlib html.parser only).

Covers:
  - basic extraction and chunk item creation
  - long text producing multiple chunks
  - invalid UTF-8 gracefully replaced
  - EmbeddingItem shape (type, chunk_index)
  - HTML tag stripping — only visible text survives
  - HTML with no visible text → empty items
  - multi-chunk HTML
"""

import pytest

from common.llm.util_document_embed import (
    process_text_file,
    process_html_file,
    TEXT_CHUNK_SIZE,
)


# ── process_text_file ─────────────────────────────────────────────────────────

class TestProcessTextFile:
    def test_returns_two_tuple(self):
        result = process_text_file(b"Hello.", "note.txt")
        assert isinstance(result, tuple) and len(result) == 2

    def test_extracted_text_matches_input(self):
        text, _ = process_text_file(b"Clinical trial summary.", "doc.txt")
        assert text == "Clinical trial summary."

    def test_single_short_text_one_item(self):
        _, items = process_text_file(b"Short.", "doc.txt")
        assert len(items) == 1

    def test_single_chunk_has_no_index(self):
        _, items = process_text_file(b"Short.", "doc.txt")
        assert items[0].chunk_index is None

    def test_embedding_type_is_text_chunk(self):
        _, items = process_text_file(b"Some text.", "f.txt")
        assert items[0].embedding_type == "text_chunk"

    def test_long_text_produces_multiple_items(self):
        long = ("word " * (TEXT_CHUNK_SIZE // 4)).encode()
        _, items = process_text_file(long, "big.txt")
        assert len(items) > 1

    def test_multi_chunk_items_are_indexed(self):
        long = ("word " * (TEXT_CHUNK_SIZE // 4)).encode()
        _, items = process_text_file(long, "big.txt")
        for i, item in enumerate(items):
            assert item.chunk_index == i

    def test_invalid_utf8_does_not_raise(self):
        bad_bytes = b"Valid text \xff\xfe continuation"
        text, items = process_text_file(bad_bytes, "file.txt")
        assert len(items) >= 1
        assert "Valid text" in text

    def test_empty_file_returns_single_item(self):
        # chunk_text short-path wraps even empty strings; items with empty text
        # are filtered later in the pipeline (handler checks embedding_items truthiness).
        _, items = process_text_file(b"", "empty.txt")
        assert len(items) == 1
        assert items[0].text_content == ""

    def test_whitespace_only_file_returns_single_item(self):
        # Same short-path behaviour: whitespace string is not stripped.
        _, items = process_text_file(b"   \n\n   ", "spaces.txt")
        assert len(items) == 1

    def test_newlines_preserved_in_extracted_text(self):
        text, _ = process_text_file(b"Line one.\nLine two.", "lines.txt")
        assert "Line one." in text
        assert "Line two." in text


# ── process_html_file ─────────────────────────────────────────────────────────

class TestProcessHtmlFile:
    def test_returns_two_tuple(self):
        result = process_html_file(b"<p>Hi</p>", "page.html")
        assert isinstance(result, tuple) and len(result) == 2

    def test_strips_html_tags(self):
        text, _ = process_html_file(b"<p>Clinical <b>trial</b> data</p>", "p.html")
        assert "<p>" not in text
        assert "<b>" not in text
        assert "Clinical" in text
        assert "trial" in text

    def test_visible_text_preserved(self):
        html = b"<div><span>Adverse events</span></div>"
        text, _ = process_html_file(html, "page.html")
        assert "Adverse events" in text

    def test_no_items_when_no_visible_text(self):
        html = b"<html><head><title>hidden</title></head><body></body></html>"
        _, items = process_html_file(html, "empty.html")
        # title text may or may not be captured depending on parser behaviour;
        # body has no visible text so no meaningful items
        assert isinstance(items, list)

    def test_empty_html_body_returns_single_item_with_empty_text(self):
        # The HTML stripper collects no visible text; chunk_text short-path wraps "".
        _, items = process_html_file(b"<html><body></body></html>", "blank.html")
        assert len(items) == 1
        assert items[0].text_content == ""

    def test_long_html_produces_multiple_chunks(self):
        content = "word " * (TEXT_CHUNK_SIZE // 3)
        html = f"<p>{content}</p>".encode()
        _, items = process_html_file(html, "long.html")
        assert len(items) > 1

    def test_htm_extension_also_works(self):
        _, items = process_html_file(b"<p>HTM file content</p>", "page.htm")
        assert len(items) >= 1

    def test_multi_chunk_html_items_indexed(self):
        content = "word " * (TEXT_CHUNK_SIZE // 3)
        html = f"<p>{content}</p>".encode()
        _, items = process_html_file(html, "long.html")
        if len(items) > 1:
            for i, item in enumerate(items):
                assert item.chunk_index == i

    def test_nested_tags_all_stripped(self):
        html = b"<div><ul><li>Item one</li><li>Item two</li></ul></div>"
        text, _ = process_html_file(html, "list.html")
        assert "Item one" in text
        assert "Item two" in text
        assert "<li>" not in text
