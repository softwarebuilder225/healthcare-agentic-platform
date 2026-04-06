"""
stage_doc_filler.py

Stage 4 — Template Filling.

Downloads the DOCX template from S3, parses it into a structured JSON,
calls the LLM in parallel once per Heading-1 section (patching body text),
applies all patches to the live python-docx Document, then uploads the
result back to S3.

Key design principle: section matching is fully dynamic.
The semantic classifier receives the actual section names and descriptions
from the ``RenderedDocument`` — there is no hardcoded mapping between
document headings and section types.

PATCH FORMAT (what the per-section LLM returns):
  [
    {"id": "p_0017", "text": "New paragraph text"},
    {"id": "p_0018", "text": "Line1\nLine2", "bold": true},
    {"id": "tbl_0005_r1c2_p0", "text": "Updated cell content"}
  ]

Public API
----------
fill_document_template(document, trial_id, s3_template_key) -> str (S3 output key)
"""
from __future__ import annotations

import copy
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Dict, List, Optional, Union

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import RGBColor
from docx.table import Table
from docx.text.paragraph import Paragraph as DocxParagraph

from common.media.storage import DataStoreBucketStorage, MediaBucketS3Storage
from common.media.s3_paths import get_s3_paths
from common.utils.config_settings import get_settings
from common.utils.utils_llm import LLMClient, ModelProvider
from my_trials.generate.new_doc.doc_models import RenderedDocument
from my_trials.generate.new_doc.doc_header_footer_filler import fill_header_footer

logger = logging.getLogger(__name__)

HEADING_STYLES = {"Heading 1", "Heading 2", "Heading 3", "Heading 4", "Heading 5"}
TOC_STYLE_PREFIXES = ("TOC ", "Contents ", "toc ", "Table of Contents")

ALIGN_MAP = {
    "center":  WD_ALIGN_PARAGRAPH.CENTER,
    "right":   WD_ALIGN_PARAGRAPH.RIGHT,
    "left":    WD_ALIGN_PARAGRAPH.LEFT,
    "justify": WD_ALIGN_PARAGRAPH.JUSTIFY,
}
ALIGN_LABELS = {v: k for k, v in ALIGN_MAP.items()}


# ============================================================================
# Document structure extraction helpers
# ============================================================================

def pt_or_none(val):
    try:
        return round(val.pt, 2) if val is not None else None
    except Exception:
        return None


def rgb_hex(color):
    try:
        if color and color.type is not None:
            rgb = color.rgb
            return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"
    except Exception:
        pass
    return None


def get_run_props(run):
    return {k: v for k, v in {
        "text":        run.text,
        "bold":        run.bold,
        "italic":      run.italic,
        "underline":   run.underline,
        "strike":      run.font.strike,
        "small_caps":  run.font.small_caps,
        "all_caps":    run.font.all_caps,
        "superscript": run.font.superscript,
        "subscript":   run.font.subscript,
        "font":        run.font.name,
        "size_pt":     pt_or_none(run.font.size),
        "color":       rgb_hex(run.font.color),
        "highlight":   str(run.font.highlight_color) if run.font.highlight_color is not None else None,
    }.items() if v is not None}


def get_para_props(p, uid=None):
    pf = p.paragraph_format
    num_id, ilvl = None, None
    pPr = p._element.find(qn("w:pPr"))
    if pPr is not None:
        numPr = pPr.find(qn("w:numPr"))
        if numPr is not None:
            n = numPr.find(qn("w:numId"))
            l = numPr.find(qn("w:ilvl"))
            num_id = n.get(qn("w:val")) if n is not None else None
            ilvl   = l.get(qn("w:val")) if l is not None else None

    props = {}
    if uid is not None:
        props["id"] = uid
    props["style"] = p.style.name
    props["align"] = ALIGN_LABELS.get(p.alignment, "inherited")
    props.update({k: v for k, v in {
        "space_before_pt":      pt_or_none(pf.space_before),
        "space_after_pt":       pt_or_none(pf.space_after),
        "line_spacing":         pt_or_none(pf.line_spacing) if isinstance(pf.line_spacing, (int, float)) or pf.line_spacing is None else str(pf.line_spacing),
        "line_spacing_rule":    str(pf.line_spacing_rule) if pf.line_spacing_rule is not None else None,
        "indent_left_pt":       pt_or_none(pf.left_indent),
        "indent_right_pt":      pt_or_none(pf.right_indent),
        "indent_first_line_pt": pt_or_none(pf.first_line_indent),
        "keep_together":        pf.keep_together,
        "keep_with_next":       pf.keep_with_next,
        "page_break_before":    pf.page_break_before,
        "num_id":               num_id,
        "list_level":           ilvl,
        "runs":                 [get_run_props(r) for r in p.runs if r.text],
    }.items() if v is not None})
    return props


def get_cell_props(cell):
    props = {}
    tc = cell._tc
    shd = tc.find(".//" + qn("w:shd"))
    if shd is not None:
        fill = shd.get(qn("w:fill"))
        if fill and fill != "auto":
            props["background"] = f"#{fill.lower()}"
    vAlign = tc.find(".//" + qn("w:vAlign"))
    if vAlign is not None:
        props["vertical_align"] = vAlign.get(qn("w:val"))
    tcW = tc.find(".//" + qn("w:tcW"))
    if tcW is not None:
        props["width_twips"] = tcW.get(qn("w:w"))
    return props


def get_section_props(doc):
    sections = []
    for s in doc.sections:
        sections.append({
            "page_width_pt":      pt_or_none(s.page_width),
            "page_height_pt":     pt_or_none(s.page_height),
            "orientation":        str(s.orientation),
            "margin_top_pt":      pt_or_none(s.top_margin),
            "margin_bottom_pt":   pt_or_none(s.bottom_margin),
            "margin_left_pt":     pt_or_none(s.left_margin),
            "margin_right_pt":    pt_or_none(s.right_margin),
            "header_distance_pt": pt_or_none(s.header_distance),
            "footer_distance_pt": pt_or_none(s.footer_distance),
        })
    return sections


def create_doc_json(filepath, source_label: str = ""):
    doc = Document(filepath)
    sections_data = get_section_props(doc)
    headers_footers = []
    hf_counter = 0
    for s in doc.sections:
        for loc, obj in [("header:default", s.header), ("header:first", s.first_page_header),
                         ("footer:default", s.footer), ("footer:first", s.first_page_footer)]:
            if obj:
                for p in obj.paragraphs:
                    if p.text.strip():
                        uid = f"hf_{hf_counter:04d}"
                        hf_counter += 1
                        headers_footers.append({"location": loc, **get_para_props(p, uid=uid)})

    body = []
    body_counter = 0
    for child in doc.element.body:
        if child.tag == qn("w:p"):
            p = DocxParagraph(child, doc)
            uid = f"p_{body_counter:04d}"
            body_counter += 1
            body.append({"type": "paragraph", **get_para_props(p, uid=uid)})
        elif child.tag == qn("w:tbl"):
            table = Table(child, doc)
            tbl_uid = f"tbl_{body_counter:04d}"
            body_counter += 1
            tbl_style = table.style.name if table.style else None
            rows_data = []
            for r_idx, row in enumerate(table.rows):
                row_height = pt_or_none(row.height) if row.height else None
                cells_data = []
                for c_idx, cell in enumerate(row.cells):
                    cell_info = {**get_cell_props(cell), "paragraphs": []}
                    for p in cell.paragraphs:
                        uid = f"tbl_{body_counter - 1:04d}_r{r_idx}c{c_idx}_p{len(cell_info['paragraphs'])}"
                        cell_info["paragraphs"].append(get_para_props(p, uid=uid))
                    cells_data.append(cell_info)
                rows_data.append({"height_pt": row_height, "cells": cells_data})
            body.append({"type": "table", "id": tbl_uid, "style": tbl_style,
                         "rows": len(table.rows), "cols": len(table.columns),
                         "data": rows_data})

    doc_structure = {
        "source_file":    source_label or str(filepath),
        "sections":       sections_data,
        "headers_footers": headers_footers,
        "body":           body,
    }
    logger.debug(
        "Document parsed — sections: %d, headers/footers: %d, body elements: %d",
        len(sections_data), len(headers_footers), len(body),
    )
    return doc_structure


# ============================================================================
# Markdown inline → docx runs
# ============================================================================

def markdown_to_runs(text: str) -> list[dict]:
    TOKEN_RE = re.compile(
        r'(\*\*\*(.+?)\*\*\*|\*\*(.+?)\*\*|__(.+?)__|'
        r'\*(.+?)\*|_(.+?)_|([^*_]+))',
        re.DOTALL,
    )
    runs = []
    for m in TOKEN_RE.finditer(text):
        bold_italic = m.group(2)
        bold1, bold2 = m.group(3), m.group(4)
        italic1, italic2 = m.group(5), m.group(6)
        plain = m.group(7)
        if bold_italic:
            runs.append({"text": bold_italic, "bold": True,  "italic": True})
        elif bold1 or bold2:
            runs.append({"text": bold1 or bold2, "bold": True})
        elif italic1 or italic2:
            runs.append({"text": italic1 or italic2, "italic": True})
        elif plain:
            runs.append({"text": plain})
    return runs or [{"text": text}]


# ============================================================================
# LLM system prompt
# ============================================================================

SYSTEM_PROMPT = """\
You are an expert regulatory document writer. Your job is to thoroughly review
and fill in a section of a regulatory document.

You receive:
  - "global_context"  : document metadata — title, sponsor, version, date, etc.,
                        plus the generated section content most relevant to this heading.
  - "section_heading" : the Heading 1 title of the section you are reviewing.
  - "section_number"  : the numeric label of this section (e.g. "2.0").
  - "elements"        : every paragraph and table cell in this section, each with:
       "id"             — unique element identifier (never change this)
       "style"          — Word paragraph style
       "text"           — current text
       "section_number" — hierarchical position, e.g. "2.0", "2.0.1"

ANALYSIS — before writing patches, evaluate EVERY element:
  1. Is the text EMPTY or whitespace-only?                       → must fill
  2. Does the text contain [placeholder] or [token] patterns?    → must replace
  3. Is the text generic / obviously incomplete?                 → must improve
  4. Is the text factually inconsistent with global_context?     → must correct
  5. Is the text correctly worded for a formal document?         → fix if not
  6. Does the text belong to "Heading 1" style?                  → SKIP entirely
  7. Does the text belong to "Heading 2" or deeper style and contains a placeholder/is empty? → must fill

PATCH FORMAT — return a JSON array, one object per element to change:
  {
    "id"        : "<exact id from input>",
    "text"      : "<new text; use **bold**, *italic*, ***bold-italic***; \\n for line breaks>",
    "bold"      : true | false,
    "italic"    : true | false,
    "align"     : "left" | "center" | "right" | "justify",
    "color"     : "#rrggbb",
    "uncertain" : true
  }

  Set "uncertain": true when:
    - You used [TBD] because the value is missing from global_context.
    - The value is an inference or best-guess that a human reviewer should verify.
    - The text contains a placeholder you could not confidently replace.
  Omit "uncertain" (or set false) when the text is definitively known from global_context.

STRICT RULES:
  - NEVER patch any element whose style is exactly "Heading 1" — that is the section title.
  - Sub-headings (Heading 2, Heading 3, etc.) MAY be patched ONLY if their text is empty, contains a [placeholder], or is clearly incomplete.
  - NEVER patch any element whose style starts with "TOC" or "Contents" — these are auto-managed by Word's TOC field.
  - NEVER add or prepend section/subsection numbers (e.g. "7.0", "6.9") to element text.
  - NEVER alter ids — copy them verbatim.
  - If an element already has complete, formal text → omit it.
  - Title-page metadata → "align":"center".
  - Multi-line content → use \\n between items.
  - Do NOT invent data not present in global_context; use [TBD] for unknowns.
  - Return ONLY a valid JSON array. No markdown fences. No commentary.
"""

SURGICAL_REPLACE_SYSTEM_PROMPT = """\
You are a medical writing expert performing SURGICAL section replacement in an existing regulatory document.

You receive:
  - "global_context"  : approved reference content in "relevant_sections" for this section only.
  - "section_heading" : the Heading 1 title of the section.
  - "elements"        : every paragraph and table cell in this section, each with "id", "style", "text".

YOUR TASK: Replace the body paragraph text in this section with the content from relevant_sections.
Distribute the reference content naturally across the existing paragraph slots.

STRICT RULES:
  - NEVER patch elements whose style is exactly "Heading 1" — that is the section title.
  - NEVER change or add section/subsection numbers (e.g. "6.9", "8.0") — do NOT emit numbers as text.
  - NEVER add new structural elements, subsection headers, or bullet prefixes not in the reference.
  - NEVER change bold/italic/color/alignment — omit those keys from patches entirely.
  - ONLY patch body paragraph elements (Normal style or equivalent content styles).
  - If multiple paragraphs exist, spread content across them logically.
  - If reference content is longer than available paragraphs, consolidate into the last paragraph.
  - Return ONLY a valid JSON array of {"id": "...", "text": "..."} objects. No markdown. No commentary.
"""


# ============================================================================
# Section-context building (dynamic — uses RenderedDocument sections)
# ============================================================================

def _semantic_classify_batch(
    headings: List[str],
    document: RenderedDocument,
    llm_client: LLMClient,
) -> Dict[str, List[str]]:
    """
    Single LLM call: for each template heading, return the section names from
    ``document.sections`` whose content is most relevant.

    Returns ``{heading -> [section_name, ...]}``.
    """
    if not headings:
        return {}

    # Build a catalogue of available sections from the generated content
    section_catalogue = json.dumps(
        {
            s.section_name: getattr(s, "section_title", None) or s.section_name
            for s in document.sections
        },
        indent=2,
    )
    headings_json = json.dumps(headings, indent=2)

    prompt = f"""\
You are classifying document section headings.

Available generated sections (section_name -> section title):
{section_catalogue}

For each heading below, return zero or more section_names from the catalogue
whose generated content is relevant for filling that template heading.
Return ONLY a JSON object mapping each heading string to an array of section_names.
No commentary, no markdown fences.

Headings to classify:
{headings_json}
"""
    raw = llm_client.generate_response(prompt)
    raw = re.sub(r"^```json\s*", "", raw)
    raw = re.sub(r"^```\s*", "", raw)
    raw = re.sub(r"\s*```\s*$", "", raw)
    result: Dict[str, List[str]] = json.loads(raw)
    for h in headings:
        result.setdefault(h, [])
    return result


def precompute_section_mappings(
    sections: List[dict],
    document: RenderedDocument,
    llm_client: LLMClient,
) -> Dict[str, List[str]]:
    """
    Semantic classifier for all document section headings in the template.

    Returns ``{heading -> [section_name, ...]}`` for ALL sections.
    """
    headings = [sec["heading"] for sec in sections if sec["heading"] != "__preamble__"]
    logger.info(
        "classifier: semantic LLM classification for %d heading(s): %s",
        len(headings), headings,
    )
    mapping = _semantic_classify_batch(headings, document, llm_client)
    mapping["__preamble__"] = []   # preamble = title page / metadata only, never content
    for heading, names in mapping.items():
        if names:
            logger.debug("classifier: '%s' → %s", heading[:50], names)
    return mapping


def build_section_context(
    document: RenderedDocument,
    heading: str,
    precomputed_section_names: Optional[List[str]] = None,
) -> dict:
    """
    Build the context dict sent to the LLM for a single template section.

    ``metadata``          — always present (title, sponsor, PI, version, …)
    ``relevant_sections`` — only the generated section objects topically
                            related to *heading*, serialised via model_dump().
    """
    metadata: dict = {
        "document_title":         document.document_title,
        "document_number":        document.document_number,
        "document_version":       document.document_version,
        "document_date":          document.document_date,
        "sponsor":                document.sponsor,
        "principal_investigator": document.principal_investigator,
        "medical_monitor":        document.medical_monitor,
        "ind_number":             document.ind_number,
    }
    metadata = {k: v for k, v in metadata.items() if v is not None}

    matched_names = precomputed_section_names or []
    relevant: dict = {}
    for name in matched_names:
        sec = document.get_section(name)
        if sec is not None:
            relevant[name] = sec.model_dump(exclude_none=True)

    context: dict = {"metadata": metadata}
    if relevant:
        context["relevant_sections"] = relevant
    return context


# ============================================================================
# Document splitting + flattening
# ============================================================================

def _extract_leading_number(text: str) -> Optional[str]:
    m = re.match(r"^(\d+(?:\.\d+)*)", text.strip())
    return m.group(1) if m else None


def split_by_heading1(body: List[dict]) -> List[dict]:
    # Diagnostic: surface what heading styles this template actually uses
    all_para_styles = {item.get("style") for item in body if item.get("type") == "paragraph" and item.get("style")}
    heading_like = sorted(s for s in all_para_styles if "heading" in s.lower())
    if heading_like:
        logger.info("template heading styles found: %s", heading_like)
    else:
        logger.warning("no heading paragraph styles found in template — section splitting may produce a single large __preamble__")

    sections = []
    current = {"heading": "__preamble__", "heading_id": None, "section_number": "0.0", "elements": []}
    h1_counter = 0

    for item in body:
        is_h1 = (item.get("type") == "paragraph" and item.get("style") == "Heading 1")
        if is_h1:
            if current["elements"]:
                sections.append(current)
            heading_text = "".join(r.get("text", "") for r in item.get("runs", [])).strip()
            h1_counter += 1
            extracted = _extract_leading_number(heading_text)
            section_number = extracted if extracted else f"{h1_counter}.0"
            current = {
                "heading":        heading_text,
                "heading_id":     item.get("id"),
                "section_number": section_number,
                "elements":       [item],
            }
        else:
            current["elements"].append(item)

    if current["elements"]:
        sections.append(current)

    for sec in sections:
        if len(sec["elements"]) > 80:
            logger.warning(
                "section '%s' has %d elements — possible missed heading boundaries",
                sec["heading"][:60], len(sec["elements"]),
            )

    return sections


def flatten_elements(section: dict, section_number: str = "") -> List[dict]:
    sub = [0, 0, 0, 0]
    current_num = section_number
    HEADING_LEVEL = {"Heading 2": 0, "Heading 3": 1, "Heading 4": 2, "Heading 5": 3}

    def _advance(level: int) -> str:
        sub[level] += 1
        for deeper in range(level + 1, 4):
            sub[deeper] = 0
        parts = [section_number] + [str(sub[i]) for i in range(level + 1)]
        return ".".join(parts)

    def _is_toc_style(style: str) -> bool:
        if not style:
            return False
        return any(style.startswith(prefix) for prefix in TOC_STYLE_PREFIXES)

    flat = []
    for item in section["elements"]:
        if item["type"] == "paragraph":
            style = item.get("style", "")
            runs_text = "".join(r.get("text", "") for r in item.get("runs", []))
            if style in HEADING_LEVEL:
                current_num = _advance(HEADING_LEVEL[style])
            if _is_toc_style(style):
                continue  # Never expose TOC entries to the LLM
            flat.append({"id": item["id"], "style": style, "text": runs_text, "section_number": current_num})
        elif item["type"] == "table":
            for row in item.get("data", []):
                for cell in row.get("cells", []):
                    for p in cell.get("paragraphs", []):
                        p_style = p.get("style", "")
                        if _is_toc_style(p_style):
                            continue  # Skip TOC table cells too
                        runs_text = "".join(r.get("text", "") for r in p.get("runs", []))
                        flat.append({"id": p["id"], "style": p_style, "text": runs_text, "section_number": current_num})
    return flat

def _split_by_heading2(section: dict) -> List[dict]:
    """
    Split a single H1 section into sub-sections at each Heading 2 boundary.

    If H2s are found the original H1 section is REPLACED by its chunks —
    the caller must NOT also submit the original section.
    Returns the original section as a single-item list if no H2s are found.
    """
    sub_sections: List[dict] = []
    current: dict = {
        "heading":        section["heading"],
        "heading_id":     section["heading_id"],
        "section_number": section["section_number"],
        "elements":       [],
    }

    for item in section["elements"]:
        is_h2 = item.get("type") == "paragraph" and item.get("style") == "Heading 2"
        if is_h2:
            if current["elements"]:
                sub_sections.append(current)
            h2_text = "".join(r.get("text", "") for r in item.get("runs", [])).strip()
            extracted = _extract_leading_number(h2_text)
            current = {
                "heading":        h2_text or section["heading"],
                "heading_id":     item.get("id"),
                "section_number": extracted or section["section_number"],
                "elements":       [item],
            }
        else:
            current["elements"].append(item)

    if current["elements"]:
        sub_sections.append(current)

    # Only substitute if we actually found H2 boundaries — otherwise return original as-is
    return sub_sections if len(sub_sections) > 1 else [section]


# ============================================================================
# Per-section LLM call
# ============================================================================

def call_llm_for_section(
    section: dict,
    document: RenderedDocument,
    precomputed_section_names: Optional[List[str]] = None,
    llm_client: LLMClient = None,
    system_prompt_override: Optional[str] = None,
) -> tuple[str, List[dict]]:
    """
    Returns ``(section_heading, patches_list)``.
    Context is built from RenderedDocument sections matched to this heading.
    """
    section_number = section.get("section_number", "")
    flat = flatten_elements(section, section_number=section_number)
    heading = section["heading"]

    section_context = build_section_context(document, heading, precomputed_section_names)
    matched = list(section_context.get("relevant_sections", {}).keys())
    logger.debug("section '%s': relevant sections: %s", heading[:50], matched or ["(metadata only)"])

    prompt = json.dumps({
        "global_context":  section_context,
        "section_heading": heading,
        "section_number":  section_number,
        "elements":        flat,
    }, indent=2)

    logger.info(
        "section '%s': sending %d elements (~%d tokens) | relevant: %s",
        heading[:50], len(flat), len(prompt) // 4, matched or ["(metadata only)"],
    )

    raw = llm_client.generate_response(prompt, system_prompt=system_prompt_override or SYSTEM_PROMPT)
    raw = re.sub(r"^```json\s*", "", raw, flags=re.MULTILINE)
    raw = re.sub(r"^```\s*", "", raw, flags=re.MULTILINE)
    raw = re.sub(r"\s*```\s*$", "", raw, flags=re.MULTILINE)

    start, end = raw.find("["), raw.rfind("]")
    if start != -1 and end != -1:
        raw = raw[start:end + 1]
    else:
        logger.error(
            "section '%s': LLM response contains no JSON array — raw response: %r",
            heading[:50], raw[:500],
        )
        return heading, []

    patches = json.loads(raw)
    logger.info("section '%s': received %d patches", heading[:50], len(patches))
    return heading, patches


# ============================================================================
# Parallel LLM calls
# ============================================================================

def get_all_patches(
    sections: List[dict],
    document: RenderedDocument,
    llm_client: LLMClient = None,
    skip_metadata_only_sections: bool = False,
    system_prompt_override: Optional[str] = None,
) -> dict:
    """
    Runs one LLM call per template section in parallel.
    Returns ``{element_id -> patch_dict}``.

    Pre-computes the section → generated content mapping in a single batched
    call so each parallel worker has context ready.

    When *skip_metadata_only_sections* is ``True``, any section that the
    classifier maps to no content sections (i.e. would be "(metadata only)")
    is skipped entirely — no LLM call, no patches.  Use this for surgical
    existing-doc replacement so only confirmed content sections are touched.
    """
    import threading
    all_patches: dict = {}
    id_origin: dict = {}
    lock = threading.Lock()

    logger.info("classifier: running semantic section classifier")
    section_mappings = precompute_section_mappings(sections, document, llm_client)

    sections_to_process = sections
    if skip_metadata_only_sections:
        sections_to_process = [s for s in sections if section_mappings.get(s["heading"])]
        skipped = len(sections) - len(sections_to_process)
        if skipped:
            logger.info("skip_metadata_only_sections=True: skipping %d section(s) with no matched content", skipped)

    # Expand each H1 section into H2 sub-sections for smaller LLM payloads.
    # Sub-sections inherit the parent H1's classifier mapping.
    # The original H1 section is replaced — never sent alongside its chunks.
    expanded: List[tuple[dict, List[str]]] = []
    for sec in sections_to_process:
        h1_mapped = section_mappings.get(sec["heading"], [])
        for sub in _split_by_heading2(sec):
            expanded.append((sub, h1_mapped))
    logger.info("parallel LLM calls: %d job(s) across %d section(s)", len(expanded), len(sections_to_process))

    with ThreadPoolExecutor(max_workers=6) as executor:
        futures = {
            executor.submit(
                call_llm_for_section,
                sub,
                document,
                h1_mapped,
                llm_client,
                system_prompt_override,
            ): sub["heading"]
            for sub, h1_mapped in expanded
        }
        for future in as_completed(futures):
            heading = futures[future]
            try:
                heading, patches = future.result()
                with lock:
                    for patch in patches:
                        pid = patch.get("id")
                        if not pid:
                            continue
                        if pid in id_origin:
                            logger.warning("id '%s' patched by both '%s' and '%s' — keeping later",
                                           pid, id_origin[pid], heading)
                        all_patches[pid] = patch
                        id_origin[pid] = heading
            except Exception as exc:
                logger.error("section '%s' failed: %s", heading, exc, exc_info=True)

    return all_patches


# ============================================================================
# Patch application helpers
# ============================================================================

def _inject_yellow_highlight(run) -> None:
    rPr = run._element.find(qn("w:rPr"))
    if rPr is None:
        rPr = OxmlElement("w:rPr")
        run._element.insert(0, rPr)
    hl = OxmlElement("w:highlight")
    hl.set(qn("w:val"), "yellow")
    rPr.append(hl)


def set_para_text(para, text: str, bold=None, italic=None,
                  align: str = None, color: str = None,
                  runs: list = None, highlight: bool = False):
    # Capture original run-level font before clearing so new runs preserve it
    orig_font_name = orig_font_size = None
    if para.runs:
        _r0 = para.runs[0]
        orig_font_name = _r0.font.name
        orig_font_size = _r0.font.size

    for run in para.runs:
        run._element.getparent().remove(run._element)
    run_specs = runs if runs else markdown_to_runs(text)
    for spec in run_specs:
        r = para.add_run(spec["text"])
        r.bold = spec.get("bold", bold)
        r.italic = spec.get("italic", italic)
        if orig_font_name:
            r.font.name = orig_font_name
        if orig_font_size:
            r.font.size = orig_font_size
        if color and color.startswith("#") and len(color) == 7:
            rv, gv, bv = int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)
            r.font.color.rgb = RGBColor(rv, gv, bv)
        if highlight:
            _inject_yellow_highlight(r)
    if align and align in ALIGN_MAP:
        para.alignment = ALIGN_MAP[align]


def clone_after(ref_para, text: str, bold=None, italic=None,
                align: str = None, color: str = None,
                runs: list = None, highlight: bool = False):
    # Capture original font from source paragraph before cloning
    orig_font_name = orig_font_size = None
    if ref_para.runs:
        _r0 = ref_para.runs[0]
        orig_font_name = _r0.font.name
        orig_font_size = _r0.font.size

    new_elem = copy.deepcopy(ref_para._element)
    ref_para._element.addnext(new_elem)
    new_para = DocxParagraph(new_elem, ref_para._parent)
    for run in new_para.runs:
        run._element.getparent().remove(run._element)
    run_specs = runs if runs else markdown_to_runs(text)
    for spec in run_specs:
        r = new_para.add_run(spec["text"])
        r.bold = spec.get("bold", bold)
        r.italic = spec.get("italic", italic)
        if orig_font_name:
            r.font.name = orig_font_name
        if orig_font_size:
            r.font.size = orig_font_size
        if color and color.startswith("#") and len(color) == 7:
            rv, gv, bv = int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)
            r.font.color.rgb = RGBColor(rv, gv, bv)
        if highlight:
            _inject_yellow_highlight(r)
    if align and align in ALIGN_MAP:
        new_para.alignment = ALIGN_MAP[align]
    return new_para


def build_id_to_para_map(doc) -> dict:
    id_map = {}
    body_counter = 0
    for child in doc.element.body:
        if child.tag == qn("w:p"):
            p = DocxParagraph(child, doc)
            uid = f"p_{body_counter:04d}"
            id_map[uid] = p
            body_counter += 1
        elif child.tag == qn("w:tbl"):
            table = Table(child, doc)
            tbl_idx = body_counter
            body_counter += 1
            for r_idx, row in enumerate(table.rows):
                for c_idx, cell in enumerate(row.cells):
                    for p_counter, p in enumerate(cell.paragraphs):
                        uid = f"tbl_{tbl_idx:04d}_r{r_idx}c{c_idx}_p{p_counter}"
                        id_map[uid] = p
    return id_map


def apply_patches(doc, patches: dict):
    id_map = build_id_to_para_map(doc)
    applied = skipped = 0
    for pid, patch in patches.items():
        para = id_map.get(pid)
        if para is None:
            logger.warning("patch id '%s' not found in document map — skipping", pid)
            skipped += 1
            continue

        # Guard: never modify TOC entries (they are auto-managed by Word's TOC field)
        para_style = para.style.name if para.style else ""
        if any(para_style.startswith(prefix) for prefix in TOC_STYLE_PREFIXES):
            logger.debug("skipping TOC element '%s' (style=%s)", pid, para_style)
            skipped += 1
            continue

        text      = patch.get("text", para.text)
        # Never override bold/italic on heading paragraphs — those are set by the style
        is_heading = para_style in HEADING_STYLES
        bold      = None if is_heading else patch.get("bold")
        italic    = None if is_heading else patch.get("italic")
        align     = patch.get("align")
        color     = patch.get("color")
        highlight = patch.get("uncertain", False)
        runs_spec = patch.get("runs")
        lines     = text.split("\n") if "\n" in text else [text]

        set_para_text(para, lines[0], bold=bold, italic=italic, align=align,
                      color=color, runs=runs_spec if len(lines) == 1 else None,
                      highlight=highlight)
        cursor = para
        for extra in lines[1:]:
            cursor = clone_after(cursor, extra, bold=bold, italic=italic,
                                 align=align, color=color, highlight=highlight)
        applied += 1

    logger.info("patches applied: %d applied, %d skipped (id not in doc)", applied, skipped)


# ============================================================================
# Public entry point
# ============================================================================

def fill_document_template(
    document: RenderedDocument,
    trial_id: int,
    s3_template_key: Union[str, bytes],
    deliverable_id: int = 0,
    module_id: int = 0,
    skip_metadata_only_sections: bool = False,
    system_prompt_override: Optional[str] = None,
) -> str:
    """
    Main entry point.

    Downloads the DOCX template from S3 (when *s3_template_key* is a ``str``),
    or uses the supplied bytes directly as the template (when it is ``bytes``,
    e.g. produced by ``build_fallback_template()``).  Patches it
    section-by-section using the generated content in ``document``, and
    uploads the result to S3 (MEDIALIBRARY_BUCKET).

    Set *skip_metadata_only_sections* to ``True`` for surgical existing-doc
    replacement — sections with no matched content are left completely intact.

    Output key: ``authenticated/my_trials/{trial_id}/modules/{module_id}/deliverables/{deliverable_id}/generated-documents/{trial_id}_document_{timestamp}.docx``

    Returns the S3 key of the filled output document.
    """
    model = ModelProvider.BEDROCK_CLAUDE_SONNET_4_6

    sc = MediaBucketS3Storage()

    if isinstance(s3_template_key, bytes):
        # Programmatic fallback — template was built in-memory, no S3 download needed.
        logger.info("using in-memory fallback template (%d bytes)", len(s3_template_key))
        document_bytes = s3_template_key
        source_label = "fallback_template"
        template_prefix = f"protocol-documents/{trial_id}"
    else:
        logger.info("downloading template — bucket=%s key=%s", sc.bucket, s3_template_key)
        document_bytes = sc.download(s3_template_key)
        if document_bytes is None:
            raise RuntimeError(
                f"Failed to download template from S3: {s3_template_key} (bucket={sc.bucket})"
            )
        logger.info("template downloaded: %d bytes", len(document_bytes))
        source_label = s3_template_key
        template_prefix = s3_template_key.rsplit("/", 1)[0] if "/" in s3_template_key else ""

    template_stream = BytesIO(document_bytes)

    llm_client = LLMClient(model_name=model.value)
    logger.info("stage_doc_filler starting — model=%s", model.value)

    logger.info("[1/4] loading document structure")
    structure = create_doc_json(template_stream, source_label=source_label)
    logger.info("document structure loaded: %d body elements", len(structure["body"]))

    logger.info("[2/4] splitting by Heading 1")
    sections = split_by_heading1(structure["body"])

    logger.info("[3/4] calling LLM for each section (parallel)")
    all_patches = get_all_patches(sections, document, llm_client=llm_client,
                                  skip_metadata_only_sections=skip_metadata_only_sections,
                                  system_prompt_override=system_prompt_override)
    logger.info("total unique patches collected: %d", len(all_patches))

    logger.info("[4/5] applying patches to document")
    template_stream.seek(0)
    doc = Document(template_stream)
    apply_patches(doc, all_patches)

    logger.info("[5/5] filling header/footer")
    fill_header_footer(doc, document, llm_client)

    # Tell Word to refresh all fields (including TOC) the next time the document is opened
    update_fields = OxmlElement("w:updateFields")
    update_fields.set(qn("w:val"), "true")
    doc.settings.element.append(update_fields)

    doc_bytes = BytesIO()
    doc.save(doc_bytes)
    doc_bytes.seek(0)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{trial_id}_document_{timestamp}.docx"
    output_key = get_s3_paths(
        "trial_generated_doc",
        trial_id=trial_id,
        module_id=module_id,
        deliverable_id=deliverable_id,
        filename=filename,
    ).key

    uploaded = MediaBucketS3Storage().upload(
        doc_bytes.getvalue(),
        output_key,
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    if not uploaded:
        raise RuntimeError(
            f"Failed to upload generated document to S3: {output_key} (bucket={get_settings().MEDIALIBRARY_BUCKET})"
        )

    logger.info("stage_doc_filler complete — output key: %s (bucket: %s)", output_key, get_settings().MEDIALIBRARY_BUCKET)
    return output_key
