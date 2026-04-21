"""
Unit tests for split_by_headings() and _merge_short_sections().

split_by_headings():
  - no headings → single section with empty path
  - preamble before first heading captured with empty path
  - single heading, nested headings, heading stack reset at same level
  - empty bodies excluded
  - body of last section included

_merge_short_sections():
  - long sections pass through unchanged
  - trailing short section never lost
  - short + next short → accumulated until threshold
  - short + long → flushed, canonical path is the short section's path
  - empty input → empty output
"""

import pytest

from common.llm.util_document_embed import (
    split_by_headings,
    _merge_short_sections,
    MIN_SECTION_CHARS,
)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _long(n_words: int = None) -> str:
    """String long enough to exceed MIN_SECTION_CHARS."""
    words = n_words or (MIN_SECTION_CHARS // 4 + 50)
    return ("word " * words)


def _short() -> str:
    """String well below MIN_SECTION_CHARS."""
    return "x " * (MIN_SECTION_CHARS // 20)


# ── split_by_headings ─────────────────────────────────────────────────────────

class TestSplitByHeadings:
    def test_no_headings_single_section_empty_path(self):
        md = "Just plain text with no headings."
        sections = split_by_headings(md)
        assert len(sections) == 1
        assert sections[0][0] == []  # empty section path
        assert "plain text" in sections[0][1]

    def test_returns_list_of_path_body_tuples(self):
        sections = split_by_headings("# H1\n\nBody")
        assert isinstance(sections, list)
        for path, body in sections:
            assert isinstance(path, list)
            assert isinstance(body, str)

    def test_single_h1_heading_produces_one_section(self):
        sections = split_by_headings("# Introduction\n\nContent here.")
        assert len(sections) == 1
        assert sections[0][0] == ["Introduction"]
        assert "Content here" in sections[0][1]

    def test_preamble_captured_with_empty_path(self):
        md = "Preamble before headings.\n\n# First Section\n\nContent."
        paths = [s[0] for s in split_by_headings(md)]
        assert [] in paths
        assert ["First Section"] in paths

    def test_nested_h1_h2_builds_correct_path(self):
        md = "# Methods\n\nOverview.\n\n## Patients\n\nCriteria."
        paths = [s[0] for s in split_by_headings(md)]
        assert ["Methods"] in paths
        assert ["Methods", "Patients"] in paths

    def test_h3_under_h2_under_h1_three_level_path(self):
        md = "# A\n\nA body.\n\n## B\n\nB body.\n\n### C\n\nC body."
        paths = [s[0] for s in split_by_headings(md)]
        assert ["A", "B", "C"] in paths

    def test_heading_stack_resets_on_same_level(self):
        md = "# Section A\n\nBody A.\n\n## Sub A1\n\nSub A1.\n\n# Section B\n\nBody B."
        paths = [s[0] for s in split_by_headings(md)]
        # Section B should NOT inherit Sub A1
        assert ["Section B"] in paths
        assert ["Section B", "Sub A1"] not in paths

    def test_body_of_last_section_included(self):
        md = "# Last\n\nFinal content here."
        sections = split_by_headings(md)
        body = next(body for path, body in sections if path == ["Last"])
        assert "Final content" in body

    def test_two_consecutive_headings_empty_body_excluded(self):
        # Heading A has no body — Heading B has a body.
        md = "# Heading A\n\n# Heading B\n\nContent B."
        paths = [s[0] for s in split_by_headings(md)]
        assert ["Heading A"] not in paths
        assert ["Heading B"] in paths

    def test_multiple_h2_siblings_each_have_own_section(self):
        md = "# Parent\n\nParent body.\n\n## Child One\n\nOne.\n\n## Child Two\n\nTwo."
        paths = [s[0] for s in split_by_headings(md)]
        assert ["Parent", "Child One"] in paths
        assert ["Parent", "Child Two"] in paths

    def test_no_heading_markdown_doesnt_raise(self):
        md = "Some **bold** and _italic_ text."
        sections = split_by_headings(md)
        assert len(sections) == 1

    def test_empty_markdown_returns_one_section_with_empty_body(self):
        # No headings path: returns [([], full_text)]; for empty string body is ''.
        sections = split_by_headings("")
        assert len(sections) == 1
        assert sections[0][0] == []
        assert sections[0][1] == ""


# ── _merge_short_sections ─────────────────────────────────────────────────────

class TestMergeShortSections:
    def test_empty_input_returns_empty(self):
        assert _merge_short_sections([]) == []

    def test_single_long_section_unchanged(self):
        sections = [(["A"], _long())]
        merged = _merge_short_sections(sections)
        assert len(merged) == 1
        assert merged[0][0] == ["A"]

    def test_two_long_sections_unchanged(self):
        sections = [(["A"], _long()), (["B"], _long())]
        merged = _merge_short_sections(sections)
        assert len(merged) == 2
        assert [s[0] for s in merged] == [["A"], ["B"]]

    def test_short_before_long_merged_into_single_section(self):
        short_body = _short()
        sections = [(["Short"], short_body), (["Next"], _long())]
        merged = _merge_short_sections(sections)
        assert len(merged) == 1
        # Canonical path is the first (short) section's path
        assert merged[0][0] == ["Short"]
        # Both bodies present in merged output
        assert short_body.strip() in merged[0][1]

    def test_trailing_short_section_not_lost(self):
        long_body = _long()
        short_body = _short()
        sections = [(["A"], long_body), (["B"], short_body)]
        merged = _merge_short_sections(sections)
        combined_text = " ".join(body for _, body in merged)
        assert short_body.strip() in combined_text

    def test_single_short_section_appears_in_output(self):
        # Nothing to merge into — still flushed at the end
        sections = [(["Tiny"], _short())]
        merged = _merge_short_sections(sections)
        assert len(merged) == 1
        assert _short().strip() in merged[0][1]

    def test_fewer_sections_after_merging_short_ones(self):
        sections = [
            (["S1"], _short()),
            (["S2"], _short()),
            (["S3"], _long()),
        ]
        merged = _merge_short_sections(sections)
        assert len(merged) < len(sections)

    def test_long_section_path_preserved(self):
        long_body = _long()
        sections = [(["Methods", "Stats"], long_body)]
        merged = _merge_short_sections(sections)
        assert merged[0][0] == ["Methods", "Stats"]

    def test_multiple_long_short_alternating(self):
        sections = [
            (["L1"], _long()),
            (["S1"], _short()),
            (["L2"], _long()),
            (["S2"], _short()),
        ]
        merged = _merge_short_sections(sections)
        # All content should be present
        combined = " ".join(b for _, b in merged)
        assert _long().strip() in combined
