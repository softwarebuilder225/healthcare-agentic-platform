"""
Shared fixtures for all Kitsa unit tests.

Factories are plain functions (call them directly); pytest fixtures are injected
by name into test parameters as usual.
"""
import io
import pytest


# ── Minimal 1×1 greyscale PNG ─────────────────────────────────────────────────
# Avoids PIL/Pillow dependency in fixture — valid PNG header + IHDR + IDAT + IEND.
TINY_PNG_BYTES: bytes = (
    b'\x89PNG\r\n\x1a\n'
    b'\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x00\x00\x00\x00'
    b':~\x9bU'
    b'\x00\x00\x00\nIDATx\x9cc`\x00\x00\x00\x02\x00\x01\xe2!\xbc3'
    b'\x00\x00\x00\x00IEND\xaeB`\x82'
)


@pytest.fixture
def tiny_png() -> bytes:
    """A minimal valid PNG as bytes — use wherever image bytes are needed."""
    return TINY_PNG_BYTES


@pytest.fixture
def sample_markdown() -> str:
    """A short markdown document with two heading levels and a preamble."""
    return (
        "Preamble text before any heading.\n\n"
        "# Introduction\n\nThis section introduces the study.\n\n"
        "## Background\n\nPrior work in this area.\n\n"
        "# Methods\n\nPatient population and design.\n\n"
        "## Statistical Analysis\n\nPrimary endpoint analysis.\n"
    )
