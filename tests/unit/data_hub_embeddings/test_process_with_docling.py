"""
Unit tests for process_with_docling().

docling is not installed in the test environment, so all tests use the
`docling_sys_modules` fixture from conftest.py to inject MagicMock modules
into sys.modules before the imports inside process_with_docling() run.

describe_image_bedrock() is always patched to avoid real Bedrock calls.

Covers:
  - Document with no figures → text chunks only
  - Document with one embedded figure → figure described and spliced back
  - Document with two figures in different sections → both described
  - Bad base64 in figure → decode-error placeholder instead of real description
  - chunk_metadata carries section_path
  - plain_text strips base64 blobs (no data URIs in returned text)
  - All embedding items are of type "text_chunk"
  - Returns (str, list) tuple
"""
import base64
import os
import tempfile
from unittest.mock import patch, MagicMock, call

import pytest

MODULE = "common.llm.util_document_embed"

# Minimal valid 1×1 PNG (same bytes as conftest TINY_PNG_BYTES)
_TINY_PNG = (
    b'\x89PNG\r\n\x1a\n'
    b'\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x00\x00\x00\x00'
    b':~\x9bU'
    b'\x00\x00\x00\nIDATx\x9cc`\x00\x00\x00\x02\x00\x01\xe2!\xbc3'
    b'\x00\x00\x00\x00IEND\xaeB`\x82'
)


def _b64(data: bytes = _TINY_PNG) -> str:
    return base64.b64encode(data).decode()


def _make_picture_item_mock(MockPictureItem, caption: str, valid_image: bool = True):
    """
    Create a PictureItem instance whose isinstance() check passes against MockPictureItem.
    MockPictureItem must be a real class (not a MagicMock) — see docling_sys_modules fixture.
    """
    pic = MockPictureItem()  # real instance → isinstance(pic, MockPictureItem) is True
    pic.caption_text = MagicMock(return_value=caption)
    if valid_image:
        mock_pil = MagicMock()
        mock_pil.convert.return_value.save.side_effect = lambda buf, format=None: buf.write(_TINY_PNG)
        pic.get_image = MagicMock(return_value=mock_pil)
    else:
        pic.get_image = MagicMock(return_value=None)
    return pic


def _setup_mock_docling(mocks, markdown_text: str, picture_captions=None):
    """
    Wire the mocked docling modules so that DocumentConverter.convert()
    returns a result with:
      - doc.export_to_markdown() returning markdown_text (should use <!-- picture --> tokens)
      - doc.iterate_items() yielding one (PictureItem, depth) per caption in picture_captions
    """
    MockPictureItem = mocks["docling_core.types.doc"].PictureItem
    mock_doc = MagicMock()
    mock_doc.export_to_markdown.return_value = markdown_text
    picture_items = [_make_picture_item_mock(MockPictureItem, c) for c in (picture_captions or [])]
    mock_doc.iterate_items.return_value = [(pic, 0) for pic in picture_items]

    mock_result = MagicMock()
    mock_result.document = mock_doc

    mock_converter_cls = mocks["docling.document_converter"].DocumentConverter
    mock_converter_cls.return_value.convert.return_value = mock_result


def _run_process_with_docling(markdown_text: str, mocks, describe_return="[Mock figure description]", picture_captions=None):
    """
    Call process_with_docling with mocked docling + describe_image_bedrock.
    Returns (plain_text, items).
    """
    _setup_mock_docling(mocks, markdown_text, picture_captions=picture_captions)
    with patch(f"{MODULE}.describe_image_bedrock", return_value=describe_return), \
         patch("os.unlink"):
        from common.llm.util_document_embed import process_with_docling
        return process_with_docling(b"%PDF-1.4", "test.pdf")


# ── Basic contract ─────────────────────────────────────────────────────────────

class TestProcessWithDoclingContract:
    def test_returns_tuple_of_str_and_list(self, docling_sys_modules):
        plain_text, items = _run_process_with_docling("# H1\n\nSome content here.", docling_sys_modules)
        assert isinstance(plain_text, str)
        assert isinstance(items, list)

    def test_all_items_are_text_chunk_type(self, docling_sys_modules):
        plain_text, items = _run_process_with_docling(
            "# Methods\n\nPatient population description.\n", docling_sys_modules
        )
        for item in items:
            assert item.embedding_type == "text_chunk"

    def test_items_have_chunk_metadata_with_section_path(self, docling_sys_modules):
        _, items = _run_process_with_docling(
            "# 3. Results\n\nPrimary endpoint data.\n", docling_sys_modules
        )
        for item in items:
            assert item.chunk_metadata is not None
            assert "section_path" in item.chunk_metadata

    def test_no_figure_all_items_have_text_content(self, docling_sys_modules):
        _, items = _run_process_with_docling(
            "# Introduction\n\nBackground information.\n", docling_sys_modules
        )
        assert all(item.text_content for item in items)

    def test_no_figure_no_image_bytes(self, docling_sys_modules):
        _, items = _run_process_with_docling(
            "# Methods\n\nStatistical analysis description.\n", docling_sys_modules
        )
        assert all(item.image_bytes is None for item in items)


# ── Documents without figures ─────────────────────────────────────────────────

class TestProcessWithDoclingNoFigures:
    def test_no_figure_produces_items(self, docling_sys_modules):
        md = "# Background\n\nThis study evaluated the primary endpoint.\n"
        _, items = _run_process_with_docling(md, docling_sys_modules)
        assert len(items) >= 1

    def test_no_figure_describe_never_called(self, docling_sys_modules):
        _setup_mock_docling(docling_sys_modules, "# H\n\nSimple text.\n")
        with patch(f"{MODULE}.describe_image_bedrock") as mock_desc, \
             patch("os.unlink"):
            from common.llm.util_document_embed import process_with_docling
            process_with_docling(b"%PDF", "report.pdf")
        mock_desc.assert_not_called()

    def test_plain_text_contains_markdown_content(self, docling_sys_modules):
        md = "# Methods\n\nPatient selection criteria described here.\n"
        plain_text, _ = _run_process_with_docling(md, docling_sys_modules)
        assert "Patient selection criteria" in plain_text

    def test_plain_text_has_no_data_uri(self, docling_sys_modules):
        # PLACEHOLDER mode never emits base64; the token is replaced by description.
        md = "# Figure\n\n<!-- picture -->\n\nText after.\n"
        plain_text, _ = _run_process_with_docling(md, docling_sys_modules, picture_captions=["Fig"])
        assert "data:image/png;base64," not in plain_text
        assert "<!-- picture -->" not in plain_text


# ── Documents with figures ─────────────────────────────────────────────────────

class TestProcessWithDoclingWithFigures:
    def test_single_figure_describe_called_once(self, docling_sys_modules):
        md = "# Results\n\n<!-- picture -->\n\nContent.\n"
        _setup_mock_docling(docling_sys_modules, md, picture_captions=["KM curve"])
        with patch(f"{MODULE}.describe_image_bedrock", return_value="A Kaplan-Meier curve") as mock_desc, \
             patch("os.unlink"):
            from common.llm.util_document_embed import process_with_docling
            process_with_docling(b"%PDF", "study.pdf")
        assert mock_desc.call_count == 1

    def test_single_figure_description_spliced_into_items(self, docling_sys_modules):
        md = "# Results\n\n<!-- picture -->\n\nText after.\n"
        desc = "UNIQUE_DESCRIPTION_TEXT_12345"
        _, items = _run_process_with_docling(md, docling_sys_modules, describe_return=desc, picture_captions=["Primary endpoint"])
        combined = " ".join(item.text_content for item in items)
        assert desc in combined

    def test_two_figures_both_described(self, docling_sys_modules):
        md = (
            "# Efficacy\n\n<!-- picture -->\n\nText.\n\n"
            "# Safety\n\n<!-- picture -->\n\nText.\n"
        )
        _setup_mock_docling(docling_sys_modules, md, picture_captions=["Figure 1", "Figure 2"])
        with patch(f"{MODULE}.describe_image_bedrock", return_value="desc") as mock_desc, \
             patch("os.unlink"):
            from common.llm.util_document_embed import process_with_docling
            process_with_docling(b"%PDF", "report.pdf")
        assert mock_desc.call_count == 2

    def test_figure_caption_in_items_text(self, docling_sys_modules):
        md = "# Section\n\n<!-- picture -->\n"
        _, items = _run_process_with_docling(md, docling_sys_modules, picture_captions=["My special caption"])
        combined = " ".join(item.text_content for item in items)
        assert "My special caption" in combined

    def test_text_around_figure_preserved(self, docling_sys_modules):
        md = (
            "# Section\n\n"
            "Before figure text.\n\n"
            "<!-- picture -->\n\n"
            "After figure text.\n"
        )
        _, items = _run_process_with_docling(md, docling_sys_modules, picture_captions=["Fig"])
        combined = " ".join(item.text_content for item in items)
        assert "Before figure text" in combined
        assert "After figure text" in combined

    def test_section_path_passed_to_describe(self, docling_sys_modules):
        md = "# Results\n\n<!-- picture -->\n"
        _setup_mock_docling(docling_sys_modules, md, picture_captions=["Fig"])
        with patch(f"{MODULE}.describe_image_bedrock", return_value="ok") as mock_desc, \
             patch("os.unlink"):
            from common.llm.util_document_embed import process_with_docling
            process_with_docling(b"%PDF", "doc.pdf")
        # First positional arg is png_bytes, second is section_path
        _, section_path_arg = mock_desc.call_args[0]
        assert isinstance(section_path_arg, list)
        assert "Results" in section_path_arg


# ── Bad/malformed figures ──────────────────────────────────────────────────────

class TestProcessWithDoclingBadFigures:
    """Covers the case where PictureItem.get_image() returns None (image data unavailable)."""

    def _setup_null_image_doc(self, mocks, caption="Bad fig"):
        MockPictureItem = mocks["docling_core.types.doc"].PictureItem
        pic = _make_picture_item_mock(MockPictureItem, caption, valid_image=False)
        mock_doc = MagicMock()
        mock_doc.export_to_markdown.return_value = "# Section\n\n<!-- picture -->\n"
        mock_doc.iterate_items.return_value = [(pic, 0)]
        mock_result = MagicMock()
        mock_result.document = mock_doc
        mocks["docling.document_converter"].DocumentConverter.return_value.convert.return_value = mock_result

    def test_missing_pil_image_produces_placeholder(self, docling_sys_modules):
        # When get_image() returns None the caption is still emitted in the output.
        self._setup_null_image_doc(docling_sys_modules, caption="Bad fig")
        with patch(f"{MODULE}.describe_image_bedrock"), patch("os.unlink"):
            from common.llm.util_document_embed import process_with_docling
            _, items = process_with_docling(b"%PDF", "doc.pdf")
        combined = " ".join(item.text_content for item in items)
        assert "Bad fig" in combined

    def test_missing_pil_image_does_not_call_describe(self, docling_sys_modules):
        # When get_image() returns None, describe_image_bedrock must not be called.
        self._setup_null_image_doc(docling_sys_modules)
        with patch(f"{MODULE}.describe_image_bedrock") as mock_desc, patch("os.unlink"):
            from common.llm.util_document_embed import process_with_docling
            process_with_docling(b"%PDF", "doc.pdf")
        mock_desc.assert_not_called()


# ── Chunk metadata ─────────────────────────────────────────────────────────────

class TestProcessWithDoclingChunkMetadata:
    def test_section_path_in_chunk_metadata(self, docling_sys_modules):
        md = "# 3. Methods\n\nA" * 10 + "\n"
        _, items = _run_process_with_docling(md, docling_sys_modules)
        assert items, "Expected at least one item"
        for item in items:
            assert item.chunk_metadata["section_path"] == ["3. Methods"]

    def test_element_type_is_section(self, docling_sys_modules):
        md = "# Analysis\n\nContent.\n"
        _, items = _run_process_with_docling(md, docling_sys_modules)
        for item in items:
            assert item.chunk_metadata["element_type"] == "section"

    def test_multi_chunk_section_items_indexed(self, docling_sys_modules):
        from common.llm.util_document_embed import TEXT_CHUNK_SIZE
        # Create a section body long enough to produce multiple chunks
        long_body = "A word " * (TEXT_CHUNK_SIZE // 5)
        md = f"# Big Section\n\n{long_body}\n"
        _, items = _run_process_with_docling(md, docling_sys_modules)
        if len(items) > 1:
            assert items[0].chunk_index == 0
            assert items[1].chunk_index == 1
