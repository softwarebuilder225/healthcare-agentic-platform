"""
Module-scoped fixtures shared across all data_hub_embeddings tests.

Shared fixtures:
  - mock_embedder         : BedrockEmbedder mock that returns deterministic vectors
  - mock_dh               : MyTrialDataHub-like mock with common attributes pre-set
  - tiny_png              : inherited from root conftest (also available here for clarity)
  - sample_markdown_with_figure : markdown containing an embedded base64 figure
  - docling_sys_modules   : patches sys.modules with MagicMocks for docling/docling_core
"""
import base64
import io
import sys
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

# ── Deterministic test vectors ────────────────────────────────────────────────
FAKE_TEXT_VECTOR  = [0.1] * 1024
FAKE_IMAGE_VECTOR = [0.2] * 1024

# Minimal valid 1×1 greyscale PNG (same as root conftest — here for convenience)
TINY_PNG_BYTES: bytes = (
    b'\x89PNG\r\n\x1a\n'
    b'\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x00\x00\x00\x00'
    b':~\x9bU'
    b'\x00\x00\x00\nIDATx\x9cc`\x00\x00\x00\x02\x00\x01\xe2!\xbc3'
    b'\x00\x00\x00\x00IEND\xaeB`\x82'
)


@pytest.fixture
def mock_embedder():
    """BedrockEmbedder with deterministic return values; never touches AWS."""
    from common.llm.util_bedrock_embed import BedrockEmbedder

    m = MagicMock(spec=BedrockEmbedder)
    m.get_text_embedding.return_value  = FAKE_TEXT_VECTOR
    m.get_image_embedding.return_value = FAKE_IMAGE_VECTOR
    return m


@pytest.fixture
def tiny_png() -> bytes:
    return TINY_PNG_BYTES


@pytest.fixture
def sample_markdown_with_figure() -> str:
    """Markdown document with a single embedded PNG figure."""
    b64 = base64.b64encode(TINY_PNG_BYTES).decode()
    return (
        "# Results\n\n"
        "The following figure shows the primary endpoint.\n\n"
        f"![Primary endpoint KM curve](data:image/png;base64,{b64})\n\n"
        "As shown above, the treatment group had improved survival.\n"
    )


@pytest.fixture
def sample_markdown_two_figures() -> str:
    """Markdown with two embedded figures in separate sections."""
    b64 = base64.b64encode(TINY_PNG_BYTES).decode()
    return (
        "# Efficacy\n\n"
        f"![Figure 1](data:image/png;base64,{b64})\n\n"
        "# Safety\n\n"
        f"![Figure 2](data:image/png;base64,{b64})\n\n"
        "No serious adverse events.\n"
    )


# ── docling sys.modules mock ──────────────────────────────────────────────────

_DOCLING_MOD_NAMES = [
    "docling",
    "docling.document_converter",
    "docling.datamodel",
    "docling.datamodel.pipeline_options",
    "docling.datamodel.base_models",
    "docling_core",
    "docling_core.types",
    "docling_core.types.doc",
]


@pytest.fixture
def docling_sys_modules():
    """
    Replace all docling/docling_core modules in sys.modules with MagicMocks.
    Tests that exercise process_with_docling() must use this fixture to avoid
    ModuleNotFoundError (docling is not installed in the test environment).

    docling_core.types.doc.PictureItem is set to a real (lightweight) class so
    that isinstance(item, PictureItem) works correctly in Python 3.11+, where
    MagicMock objects can no longer be used as spec targets.

    The module-level _docling_converter singleton is reset to None before and
    after each test so that each test gets its own fresh DocumentConverter mock
    (created inside process_with_docling's _get_docling_converter() call while
    the patched sys.modules are active).
    """
    class _PictureItemSentinel:
        """Lightweight stand-in for docling_core.types.doc.PictureItem."""

    from common.llm import util_document_embed as _embed_mod
    _embed_mod._docling_converter = None  # reset before test

    mocks = {name: MagicMock() for name in _DOCLING_MOD_NAMES}
    mocks["docling_core.types.doc"].PictureItem = _PictureItemSentinel
    with patch.dict(sys.modules, mocks):
        yield mocks

    _embed_mod._docling_converter = None  # clean up after test


@pytest.fixture
def mock_db_session():
    """
    Async DB session mock for handler tests.
    Callers configure .execute.side_effect to return the right objects per call.
    """
    db = AsyncMock()
    db.commit   = AsyncMock()
    db.rollback = AsyncMock()
    return db


@pytest.fixture
def base_form():
    """A minimal AddDataHubToKBForm-compatible dict for constructing form objects."""
    from my_trials.data_hub.operations.handler_my_trials_data_hub_embedd import (
        AddDataHubToKBForm,
    )
    return AddDataHubToKBForm(
        data_hub_ids=[1],
        trial_id=42,
        user_id=99,
    )
