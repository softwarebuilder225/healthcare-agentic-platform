"""
Unit tests for process_file() routing logic.

Verifies that the correct processor is called for each supported file extension,
and that unknown/missing extensions fall back to plain-text processing.
No actual file content is required — the processors themselves are mocked.
"""

from unittest.mock import patch, MagicMock

import pytest

from common.llm.util_document_embed import process_file, EmbeddingItem

MODULE = "common.llm.util_document_embed"

# Sentinel return value any mocked processor can return
_TEXT_RESULT  = ("extracted text", [EmbeddingItem("text_chunk", "chunk")])
_IMAGE_RESULT = ("image label", [EmbeddingItem("full_image", "img", b"\x89PNG")])


# ── Text file routing ─────────────────────────────────────────────────────────

class TestProcessFileTextRouting:
    def test_txt_calls_process_text_file(self):
        with patch(f"{MODULE}.process_text_file", return_value=_TEXT_RESULT) as m:
            result = process_file(b"hello", "document.txt")
        m.assert_called_once_with(b"hello", "document.txt")
        assert result == _TEXT_RESULT

    def test_txt_uppercase_extension_treated_as_text(self):
        # Extension comparison uses lower() so TXT should map to text processor
        with patch(f"{MODULE}.process_text_file", return_value=_TEXT_RESULT) as m:
            process_file(b"hello", "DOCUMENT.TXT")
        m.assert_called_once()

    def test_unknown_extension_falls_back_to_text(self):
        with patch(f"{MODULE}.process_text_file", return_value=_TEXT_RESULT) as m:
            result = process_file(b"data", "file.xyz")
        m.assert_called_once()
        assert result == _TEXT_RESULT

    def test_no_extension_falls_back_to_text(self):
        with patch(f"{MODULE}.process_text_file", return_value=_TEXT_RESULT) as m:
            result = process_file(b"data", "README")
        m.assert_called_once()

    def test_dotfile_falls_back_to_text(self):
        # ".gitignore" → ext = "" (empty string after split)
        with patch(f"{MODULE}.process_text_file", return_value=_TEXT_RESULT) as m:
            process_file(b"data", ".gitignore")
        m.assert_called_once()

    def test_multiple_dots_uses_last_extension(self):
        # "notes.backup.txt" → ext = "txt"
        with patch(f"{MODULE}.process_text_file", return_value=_TEXT_RESULT) as m:
            process_file(b"data", "notes.backup.txt")
        m.assert_called_once()


# ── HTML file routing ─────────────────────────────────────────────────────────

class TestProcessFileHtmlRouting:
    def test_html_calls_process_html_file(self):
        with patch(f"{MODULE}.process_html_file", return_value=_TEXT_RESULT) as m:
            result = process_file(b"<p>hi</p>", "page.html")
        m.assert_called_once_with(b"<p>hi</p>", "page.html")
        assert result == _TEXT_RESULT

    def test_htm_calls_process_html_file(self):
        with patch(f"{MODULE}.process_html_file", return_value=_TEXT_RESULT) as m:
            result = process_file(b"<p>hi</p>", "page.htm")
        m.assert_called_once()

    def test_html_does_not_call_text_file_processor(self):
        with patch(f"{MODULE}.process_html_file", return_value=_TEXT_RESULT), \
             patch(f"{MODULE}.process_text_file") as text_mock:
            process_file(b"<p>hi</p>", "page.html")
        text_mock.assert_not_called()


# ── PDF / DOCX routing ────────────────────────────────────────────────────────

class TestProcessFileDoclingRouting:
    def test_pdf_calls_process_with_docling(self):
        with patch(f"{MODULE}.process_with_docling", return_value=_TEXT_RESULT) as m:
            result = process_file(b"%PDF-1.4", "report.pdf")
        m.assert_called_once_with(b"%PDF-1.4", "report.pdf")
        assert result == _TEXT_RESULT

    def test_docx_calls_process_with_docling(self):
        with patch(f"{MODULE}.process_with_docling", return_value=_TEXT_RESULT) as m:
            result = process_file(b"PK\x03\x04", "protocol.docx")
        m.assert_called_once()

    def test_doc_calls_process_with_docling(self):
        with patch(f"{MODULE}.process_with_docling", return_value=_TEXT_RESULT) as m:
            process_file(b"\xd0\xcf\x11\xe0", "old_report.doc")
        m.assert_called_once()

    def test_pdf_does_not_call_text_processor(self):
        with patch(f"{MODULE}.process_with_docling", return_value=_TEXT_RESULT), \
             patch(f"{MODULE}.process_text_file") as text_mock:
            process_file(b"%PDF", "doc.pdf")
        text_mock.assert_not_called()


# ── Image routing ─────────────────────────────────────────────────────────────

class TestProcessFileImageRouting:
    @pytest.mark.parametrize("ext", ["png", "jpg", "jpeg", "gif", "webp", "bmp", "tiff", "tif"])
    def test_image_extension_calls_process_image_file(self, ext):
        with patch(f"{MODULE}.process_image_file", return_value=_IMAGE_RESULT) as m:
            result = process_file(b"\x89PNG", f"scan.{ext}")
        m.assert_called_once_with(b"\x89PNG", f"scan.{ext}")

    def test_png_does_not_call_text_processor(self):
        with patch(f"{MODULE}.process_image_file", return_value=_IMAGE_RESULT), \
             patch(f"{MODULE}.process_text_file") as text_mock:
            process_file(b"\x89PNG", "image.png")
        text_mock.assert_not_called()

    def test_image_does_not_call_docling(self):
        with patch(f"{MODULE}.process_image_file", return_value=_IMAGE_RESULT), \
             patch(f"{MODULE}.process_with_docling") as dl_mock:
            process_file(b"\x89PNG", "fig.png")
        dl_mock.assert_not_called()


# ── Return value passthrough ──────────────────────────────────────────────────

class TestProcessFileReturnValue:
    def test_returns_processor_result_unchanged(self):
        custom_items = [EmbeddingItem("text_chunk", "custom chunk")]
        custom_result = ("custom text", custom_items)
        with patch(f"{MODULE}.process_text_file", return_value=custom_result):
            result = process_file(b"content", "note.txt")
        assert result[0] == "custom text"
        assert result[1] is custom_items

    def test_returns_tuple_always(self):
        with patch(f"{MODULE}.process_text_file", return_value=("t", [])):
            result = process_file(b"bytes", "file.txt")
        assert isinstance(result, tuple)
        assert len(result) == 2
