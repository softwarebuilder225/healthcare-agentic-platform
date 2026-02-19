"""
doc_section_filler.py

PIPELINE OVERVIEW:
══════════════════
1. Load the pre-extracted document JSON  (enem_part_structure.json)
2. Split body into sections at every Heading 1 boundary
3. Send each section to the LLM in parallel — LLM returns only a patch list
4. Merge all patches into a single {id → changes} dict
5. Apply patches to the .docx and save

PATCH FORMAT (what the LLM returns per section):
  [
    {"id": "p_0017", "text": "New paragraph text"},
    {"id": "p_0018", "text": "Line1\nLine2", "bold": true},
    {"id": "tbl_0005_r1c2_p0", "text": "Updated cell content"}
  ]
  The LLM only returns items it wants to change — everything else is kept as-is.
"""

from io import BytesIO
import json
import copy
import logging
import re
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from docx import Document
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph as DocxParagraph
from docx.table import Table
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import RGBColor
from my_trials.generate.generate_protocol_template import ClinicalTrialProtocol

from common.utils.utils_litellm import LiteLLMClient, ModelProvider
from common.utils.config_settings import get_settings
from common.media.storage import S3MediaStorage, MediaUploadResult

logger = logging.getLogger(__name__)

# ── Config ────────────────────────────────────────────────────────────────────

HEADING_STYLES = {"Heading 1", "Heading 2", "Heading 3", "Heading 4", "Heading 5"}

ALIGN_MAP = {
    "center":  WD_ALIGN_PARAGRAPH.CENTER,
    "right":   WD_ALIGN_PARAGRAPH.RIGHT,
    "left":    WD_ALIGN_PARAGRAPH.LEFT,
    "justify": WD_ALIGN_PARAGRAPH.JUSTIFY,
}


ALIGN_LABELS = {v: k for k, v in ALIGN_MAP.items()}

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

    # id is always first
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

def create_doc_json(filepath, output_json: Path | None = None, source_label: str = ""):
    doc = Document(filepath)
    # ── Section / page layout ─────────────────────────────────────────────────
    sections_data = get_section_props(doc)

    # ── Headers & Footers ─────────────────────────────────────────────────────
    headers_footers = []
    hf_counter = 0
    for s in doc.sections:
        for loc, obj in [("header:default", s.header), ("header:first", s.first_page_header),
                        ("footer:default", s.footer),  ("footer:first",  s.first_page_footer)]:
            if obj:
                for p in obj.paragraphs:
                    if p.text.strip():
                        uid = f"hf_{hf_counter:04d}"
                        hf_counter += 1
                        headers_footers.append({"location": loc, **get_para_props(p, uid=uid)})

    # ── Body (paragraphs + tables in order) ──────────────────────────────────
    body = []
    body_counter = 0

    for child in doc.element.body:
        if child.tag == qn("w:p"):
            p = DocxParagraph(child, doc)
            if p.text.strip():
                uid = f"p_{body_counter:04d}"
                body_counter += 1
                body.append({"type": "paragraph", **get_para_props(p, uid=uid)})

        elif child.tag == qn("w:tbl"):
            table = Table(child, doc)
            tbl_uid   = f"tbl_{body_counter:04d}"
            body_counter += 1
            tbl_style = table.style.name if table.style else None
            rows_data = []
            for r_idx, row in enumerate(table.rows):
                row_height = pt_or_none(row.height) if row.height else None
                cells_data = []
                for c_idx, cell in enumerate(row.cells):
                    cell_info = {**get_cell_props(cell), "paragraphs": []}
                    for p in cell.paragraphs:
                        if p.text.strip():
                            uid = f"tbl_{body_counter-1:04d}_r{r_idx}c{c_idx}_p{len(cell_info['paragraphs'])}"
                            cell_info["paragraphs"].append(get_para_props(p, uid=uid))
                    cells_data.append(cell_info)
                rows_data.append({"height_pt": row_height, "cells": cells_data})
            body.append({"type": "table", "id": tbl_uid, "style": tbl_style,
                        "rows": len(table.rows), "cols": len(table.columns),
                        "data": rows_data})

    # ── Assemble & save ───────────────────────────────────────────────────────
    doc_structure = {
        "source_file": source_label or str(filepath),
        "sections":    sections_data,
        "headers_footers": headers_footers,
        "body":        body,
    }

    if output_json:
        with open(output_json, "w", encoding="utf-8") as f:
            json.dump(doc_structure, f, indent=2, ensure_ascii=False)
        logger.debug("Document structure saved to %s", output_json)
    logger.debug(
        "Document parsed — sections: %d, headers/footers: %d, body elements: %d "
        "(%d paragraphs, %d tables)",
        len(sections_data),
        len(headers_footers),
        len(body),
        sum(1 for x in body if x["type"] == "paragraph"),
        sum(1 for x in body if x["type"] == "table"),
    )
    return doc_structure

# ── Markdown inline → docx runs ───────────────────────────────────────────────

def markdown_to_runs(text: str) -> list[dict]:
    """
    Parse inline markdown in *text* into a list of run dicts:
      {"text": str, "bold": bool, "italic": bool}

    Supported:
      ***text***        → bold + italic
      **text**          → bold
      __text__          → bold
      *text* or _text_  → italic
      plain text        → no formatting
    """
    TOKEN_RE = re.compile(
        r'(\*\*\*(.+?)\*\*\*'      # ***bold+italic***
        r'|\*\*(.+?)\*\*'          # **bold**
        r'|__(.+?)__'              # __bold__
        r'|\*(.+?)\*'              # *italic*
        r'|_(.+?)_'                # _italic_
        r'|([^*_]+)'               # plain text
        r')',
        re.DOTALL,
    )
    runs = []
    for m in TOKEN_RE.finditer(text):
        bold_italic = m.group(2)
        bold1       = m.group(3)
        bold2       = m.group(4)
        italic1     = m.group(5)
        italic2     = m.group(6)
        plain       = m.group(7)

        if bold_italic:
            runs.append({"text": bold_italic, "bold": True,  "italic": True})
        elif bold1 or bold2:
            runs.append({"text": bold1 or bold2, "bold": True,  "italic": False})
        elif italic1 or italic2:
            runs.append({"text": italic1 or italic2, "bold": False, "italic": True})
        elif plain:
            runs.append({"text": plain, "bold": False, "italic": False})
    return runs or [{"text": text, "bold": False, "italic": False}]

# ── Protocol context sent as global context to every LLM call ────────────────



SYSTEM_PROMPT = """\
You are an expert clinical trial protocol writer. Your job is to thoroughly review
and fill in a section of a clinical trial protocol document.

You receive:
  - "global_context"  : protocol metadata — study title, sponsor, objectives,
                        inclusion criteria, PI, protocol number, version, date, etc.
  - "section_heading" : the Heading 1 title of the section you are reviewing
  - "section_number"  : the numeric label of this section (e.g. "2.0")
  - "elements"        : every paragraph and table cell in this section, each with:
       "id"             — unique element identifier (never change this)
       "style"          — Word paragraph style (e.g. "Heading 1", "Normal", "List Paragraph")
       "text"           — current text (may be empty, a placeholder, or partially filled)
       "section_number" — hierarchical position, e.g. "2.0", "2.0.1", "2.0.1.1"

ANALYSIS — before writing patches, mentally evaluate EVERY element:
  1. Is the text EMPTY or whitespace-only?                        → must fill
  2. Does the text contain [placeholder] or [token] patterns?     → must replace
  3. Is the text generic / lorem-ipsum / obviously incomplete?    → must improve
  4. Is the text factually inconsistent with the global_context?  → must correct
  5. Is the text correctly worded for a formal clinical protocol? → fix if not
  6. Does the text belong to a Heading style?                     → SKIP entirely

Only after this analysis, produce your patches.

PATCH FORMAT — return a JSON array, one object per element to change:
  {
    "id"    : "<exact id from input>",
    "text"  : "<new text; use **bold**, *italic*, ***bold-italic*** for inline formatting; use literal \\n for line breaks>"
    "bold"   : true | false,
    "italic" : true | false,
    "align"  : "left" | "center" | "right" | "justify",
    "color"  : "#rrggbb"
  }

STRICT RULES:
  - NEVER patch any element whose style starts with "Heading" — skip all headings.
  - NEVER alter ids — copy them verbatim.
  - If an element already has correct, complete, formal protocol text → omit it.
  - Title-page metadata (protocol number, version, date, sponsor, PI) → "align":"center".
  - Multi-line content (numbered lists, criteria) → use \\n between each item.
  - Do NOT invent data not present in global_context; if truly unknown use a
    clearly marked placeholder like [TBD] rather than leaving the field empty.
  - Return ONLY a valid JSON array. No markdown fences. No commentary outside the JSON.

SECTION NUMBERING:
  Each element carries a "section_number" field showing its position in the document
  hierarchy, e.g.:
    "2.0"         → content directly under Heading 1 (section 2)
    "2.0.1"       → content under the 1st Heading 2 of section 2
    "2.0.1.1"     → content under the 1st Heading 3 within 2.0.1
  Use these numbers to understand the document structure and ensure content is
  consistent and coherent within each subsection.
"""


# ── Protocol context helpers ─────────────────────────────────────────────────

# Maps protocol section field names to keyword sets (all lowercase).
# A document-section heading that contains ANY of the keywords gets that
# protocol section included in its context payload.
_PROTOCOL_SECTION_KEYWORDS: list[tuple[frozenset[str], str]] = [
    (frozenset({"objective",  "endpoint"}),                              "section_objectives_endpoints"),
    (frozenset({"design",     "rationale", "overview", "synopsis"}),     "section_study_design"),
    (frozenset({"eligib",     "inclusion",  "exclusion",
                "population", "criteria",  "screen", "demographic"}),   "section_eligibility_criteria"),
    (frozenset({"intervention", "treatment", "drug",   "dose",
                "dosing",     "concomitant", "blinding", "randomiz",
                "supply",     "formulation", "administration"}),        "section_study_intervention"),
    (frozenset({"schedule",   "activities", "calendar", "visit",
                "assessment", "procedure"}),                             "section_schedule_activities"),
    (frozenset({"statistic",  "sample size", "analysis", "power",
                "hypothesis", "estimand"}),                              "section_statistical"),
]

# Human-readable descriptions used in the semantic classifier prompt.
_SECTION_DESCRIPTIONS: dict[str, str] = {
    "section_objectives_endpoints":  "Study objectives (primary, secondary, exploratory) and their corresponding endpoints.",
    "section_study_design":          "Overall study design, scientific rationale, dose justification, end-of-study definition.",
    "section_eligibility_criteria":  "Inclusion and exclusion criteria, study population, screen failures, recruitment strategies.",
    "section_study_intervention":    "Investigational product description, dosing, administration, storage, blinding, randomisation, concomitant medications.",
    "section_schedule_activities":   "Schedule of activities table, visit windows, assessments and procedures.",
    "section_statistical":           "Statistical hypotheses, sample size, analysis populations, primary/secondary analyses, interim analyses.",
}


def _classify_protocol_sections(heading: str) -> list[str]:
    """
    Phase 1 — fast keyword-based classifier (no LLM, zero latency).
    Returns a list of ClinicalTrialProtocol field names whose content is
    relevant for the given document-section heading.
    Returns an empty list when nothing matches (triggers semantic fallback).
    """
    h = heading.lower()
    matched = [
        field
        for keywords, field in _PROTOCOL_SECTION_KEYWORDS
        if any(kw in h for kw in keywords)
    ]
    return matched


def _semantic_classify_batch(headings: list[str], llm_client: LiteLLMClient) -> dict[str, list[str]]:
    """
    Phase 2 — single cheap LLM call for all headings that the keyword
    classifier could not match.

    Returns { heading -> [field_name, ...] }.  Sections that truly have no
    relevant protocol content (e.g. 'References', 'Statement of Compliance')
    should map to an empty list.
    """
    if not headings:
        return {}

    section_catalogue = json.dumps(_SECTION_DESCRIPTIONS, indent=2)
    headings_json     = json.dumps(headings, indent=2)

    prompt = f"""\
You are classifying clinical-trial document section headings.

Available protocol-data sections (field_name -> description):
{section_catalogue}

For each heading below, return zero or more field_names from the catalogue
that contain data useful for filling in that document section.
Return ONLY a JSON object mapping each heading string to an array of field_names.
No commentary, no markdown fences.

Headings to classify:
{headings_json}
"""
    raw = llm_client.generate_response(prompt, max_tokens=512, temperature=0.0)
    raw = re.sub(r"^```json\s*", "", raw)
    raw = re.sub(r"^```\s*",     "", raw)
    raw = re.sub(r"\s*```\s*$",  "", raw)
    result: dict[str, list[str]] = json.loads(raw)
    # Ensure every heading has an entry (default empty)
    for h in headings:
        result.setdefault(h, [])
    return result


def precompute_section_mappings(sections: list[dict], llm_client: LiteLLMClient) -> dict[str, list[str]]:
    """
    Hybrid two-phase classifier for all document section headings.

    Phase 1 — keyword match (free, instant) for every heading.
    Phase 2 — single batched LLM call only for headings that got no keyword
               match.  This catches semantically clear but keyword-sparse
               headings such as 'Study Population', 'Investigational Product',
               'Pharmacokinetics', etc.

    Returns { heading -> [field_name, ...] } for ALL sections.
    """
    mapping: dict[str, list[str]] = {}
    unmatched: list[str] = []

    for sec in sections:
        heading = sec["heading"]
        fields  = _classify_protocol_sections(heading)
        mapping[heading] = fields
        if not fields:
            unmatched.append(heading)

    if unmatched:
        logger.info(
            "classifier: %d heading(s) unmatched by keywords — semantic LLM fallback: %s",
            len(unmatched), unmatched,
        )
        semantic = _semantic_classify_batch(unmatched, llm_client)
        for heading, fields in semantic.items():
            mapping[heading] = fields
            if fields:
                logger.debug("classifier: '%s' → %s (semantic)", heading[:50], fields)
    return mapping


def build_section_context(
    protocol: "ClinicalTrialProtocol",
    heading: str,
    precomputed_fields: list[str] | None = None,
) -> dict:
    """
    Builds the context dict sent to the LLM for a single document section.

    ``metadata``          — always present; carries protocol-level identifiers
                            (title, sponsor, PI, protocol number/version/date).
    ``relevant_sections`` — only the protocol section objects that are
                            topically related to *heading*, serialised to plain
                            dicts via Pydantic's model_dump().  Everything else
                            is omitted to keep the prompt lean.

    ``precomputed_fields`` — if supplied (from precompute_section_mappings),
                             these field names are used directly, skipping any
                             further classification.  Pass None to fall back to
                             keyword-only matching (useful in unit tests).
    """
    metadata: dict = {
        "protocol_number":        protocol.protocol_number,
        "protocol_version":       protocol.protocol_version,
        "protocol_date":          str(protocol.protocol_date),
        "study_title":            protocol.study_title,
        "sponsor":                protocol.sponsor,
        "principal_investigator": protocol.principal_investigator,
        "medical_monitor":        protocol.medical_monitor,
        "biostatistician":        protocol.biostatistician,
        "ind_number":             protocol.ind_number,
    }
    metadata = {k: v for k, v in metadata.items() if v is not None}

    matched_fields = (
        precomputed_fields
        if precomputed_fields is not None
        else _classify_protocol_sections(heading)
    )
    relevant: dict = {}
    for field in matched_fields:
        section_obj = getattr(protocol, field, None)
        if section_obj is not None:
            relevant[field] = section_obj.model_dump(exclude_none=True)

    context: dict = {"metadata": metadata}
    if relevant:
        context["relevant_sections"] = relevant
    return context


# ── Step 1: Split body into sections at Heading 1 boundaries ─────────────────

def _extract_leading_number(text: str) -> str | None:
    """Return the leading numeric token from a heading text, e.g. '2.0' from '2.0 Study Design'."""
    m = re.match(r"^(\d+(?:\.\d+)*)", text.strip())
    return m.group(1) if m else None


def split_by_heading1(body: list) -> list[dict]:
    """
    Returns a list of section dicts:
      {
        "heading":        str,   # Heading 1 text (or "__preamble__" before first H1)
        "heading_id":     str,   # id of the H1 paragraph
        "section_number": str,   # e.g. "1.0", "2.0" — extracted from heading or sequential
        "elements":       [...]  # all body items in this section (including the H1)
      }
    """
    sections = []
    current = {"heading": "__preamble__", "heading_id": None, "section_number": "0.0", "elements": []}
    h1_counter = 0

    for item in body:
        is_h1 = (
            item.get("type") == "paragraph"
            and item.get("style") == "Heading 1"
        )
        if is_h1:
            if current["elements"]:
                sections.append(current)
            heading_text = ""
            for run in item.get("runs", []):
                heading_text += run.get("text", "")
            heading_text = heading_text.strip()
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
    return sections


def flatten_elements(section: dict, section_number: str = "") -> list[dict]:
    """
    Flattens a section's elements into a simple list of {id, style, text, section_number}
    entries for the LLM prompt — tables are broken into their cell paragraphs.

    section_number is the H1-level number (e.g. "2.0").  Sub-heading counters are
    tracked here so each element carries an accurate section_number showing where
    it sits in the hierarchy ("2.0", "2.0.1", "2.0.1.1", …).
    """
    # sub-counters for Heading 2, 3, 4, 5
    sub = [0, 0, 0, 0]
    current_num = section_number  # will update as headings are encountered

    HEADING_LEVEL = {
        "Heading 2": 0,
        "Heading 3": 1,
        "Heading 4": 2,
        "Heading 5": 3,
    }

    def _advance(level: int) -> str:
        """Advance counter at *level* (0=H2, 1=H3, …), reset deeper levels."""
        sub[level] += 1
        for deeper in range(level + 1, 4):
            sub[deeper] = 0
        parts = [section_number] + [str(sub[i]) for i in range(level + 1)]
        return ".".join(parts)

    flat = []
    for item in section["elements"]:
        if item["type"] == "paragraph":
            style = item.get("style", "")
            runs_text = "".join(r.get("text", "") for r in item.get("runs", []))
            if style in HEADING_LEVEL:
                current_num = _advance(HEADING_LEVEL[style])
            flat.append({
                "id":             item["id"],
                "style":          style,
                "text":           runs_text,
                "section_number": current_num,
            })
        elif item["type"] == "table":
            for row in item.get("data", []):
                for cell in row.get("cells", []):
                    for p in cell.get("paragraphs", []):
                        runs_text = "".join(r.get("text", "") for r in p.get("runs", []))
                        flat.append({
                            "id":             p["id"],
                            "style":          p.get("style"),
                            "text":           runs_text,
                            "section_number": current_num,
                        })
    return flat


# ── Step 2: Call LLM for one section ─────────────────────────────────────────

def call_llm_for_section(
    section: dict,
    protocol: ClinicalTrialProtocol,
    precomputed_fields: list[str] | None = None,
    llm_client: LiteLLMClient = None,
) -> tuple[str, list[dict]]:
    """
    Returns (section_heading, patches_list) so the caller always knows
    which section produced which patches — important for per-section debug logs.

    Context sent to the LLM is built dynamically:
      - ``metadata``           : always included (title, sponsor, PI, …)
      - ``relevant_sections``  : protocol section(s) whose data is relevant to
                                 this heading.  Resolved via ``precomputed_fields``
                                 (from the hybrid keyword + semantic classifier
                                 run before the parallel workers start), or falls
                                 back to keyword-only matching for standalone calls.
    """
    section_number = section.get("section_number", "")
    flat = flatten_elements(section, section_number=section_number)
    heading = section["heading"]

    # Build a lean context using pre-resolved fields (or keyword fallback)
    section_context = build_section_context(protocol, heading,
                                            precomputed_fields=precomputed_fields)
    matched = list(section_context.get("relevant_sections", {}).keys())
    source  = "precomputed" if precomputed_fields is not None else "keyword"
    logger.debug(
        "section '%s': context [%s]: %s",
        heading[:50], source, matched or ["(metadata only)"],
    )

    prompt = json.dumps({
        "global_context":   section_context,
        "section_heading":  heading,
        "section_number":   section_number,
        "elements":         flat,
    }, indent=2)

    logger.info(
        "section '%s': sending %d elements (~%d tokens) | context keys: %s",
        heading[:50], len(flat), len(prompt) // 4, list(section_context.keys()),
    )

    raw = llm_client.generate_response(prompt, system_prompt=SYSTEM_PROMPT, max_tokens=4096, temperature=0.0)

    # Strip markdown fences if present
    raw = re.sub(r"^```json\s*", "", raw)
    raw = re.sub(r"^```\s*",     "", raw)
    raw = re.sub(r"\s*```\s*$",  "", raw)

    # Find outermost JSON array
    start = raw.find("[")
    end   = raw.rfind("]")
    if start != -1 and end != -1:
        raw = raw[start:end+1]

    patches = json.loads(raw)
    logger.info("section '%s': received %d patches", heading[:50], len(patches))
    return heading, patches


# ── Step 3: Parallel LLM calls across all sections ───────────────────────────

def get_all_patches(
    sections: list[dict],
    protocol: ClinicalTrialProtocol,
    llm_client: LiteLLMClient = None,
) -> dict:
    """
    Runs one LLM call per section in parallel.
    Returns a flat dict: { element_id -> patch_dict }

    - Runs a hybrid keyword + semantic classifier ONCE upfront so every
      parallel worker already knows which protocol sections to include in its
      context — no extra per-section latency.
    - Uses a threading.Lock so concurrent futures never corrupt all_patches.
    - Detects and logs id collisions (same id patched by two different sections).
    """
    import threading
    all_patches: dict = {}
    id_origin: dict = {}          # tracks which section first claimed each id
    lock = threading.Lock()

    # ── Pre-compute context-section mappings (keyword + semantic fallback) ──
    logger.info("classifier: running hybrid section classifier")
    section_mappings = precompute_section_mappings(sections, llm_client)   # {heading -> [fields]}

    with ThreadPoolExecutor(max_workers=6) as executor:
        futures = {
            executor.submit(
                call_llm_for_section,
                sec,
                protocol,
                section_mappings.get(sec["heading"]),   # pre-resolved fields
                llm_client,
            ): sec["heading"]
            for sec in sections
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
                            logger.warning(
                                "id '%s' patched by both '%s' and '%s' — keeping later",
                                pid, id_origin[pid], heading,
                            )
                        all_patches[pid] = patch
                        id_origin[pid] = heading

            except Exception as exc:
                logger.error("section '%s' failed: %s", heading, exc, exc_info=True)

    return all_patches


# ── Step 4: Apply patches to the .docx ───────────────────────────────────────

def set_para_text(para, text: str, bold=None, italic=None,
                  align: str = None, color: str = None,
                  runs: list = None):
    """
    Clear runs and set new text with optional formatting.
    If *runs* is provided (list of {text, bold?, italic?} dicts) those are
    written directly. Otherwise *text* is parsed for inline markdown
    (**bold**, *italic*, ***bold+italic***) and converted to runs.
    """
    for run in para.runs:
        run._element.getparent().remove(run._element)

    run_specs = runs if runs else markdown_to_runs(text)
    for spec in run_specs:
        r = para.add_run(spec["text"])
        r.bold   = spec.get("bold",   bold)
        r.italic = spec.get("italic", italic)
        if color and color.startswith("#") and len(color) == 7:
            rv, gv, bv = int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)
            r.font.color.rgb = RGBColor(rv, gv, bv)
    if align and align in ALIGN_MAP:
        para.alignment = ALIGN_MAP[align]


def clone_after(ref_para, text: str, bold=None, italic=None,
                align: str = None, color: str = None,
                runs: list = None):
    """Insert a new paragraph immediately after ref_para (for \\n expansion)."""
    new_elem = copy.deepcopy(ref_para._element)
    ref_para._element.addnext(new_elem)
    new_para = DocxParagraph(new_elem, ref_para._parent)
    for run in new_para.runs:
        run._element.getparent().remove(run._element)

    run_specs = runs if runs else markdown_to_runs(text)
    for spec in run_specs:
        r = new_para.add_run(spec["text"])
        r.bold   = spec.get("bold",   bold)
        r.italic = spec.get("italic", italic)
        if color and color.startswith("#") and len(color) == 7:
            rv, gv, bv = int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)
            r.font.color.rgb = RGBColor(rv, gv, bv)

    if align and align in ALIGN_MAP:
        new_para.alignment = ALIGN_MAP[align]
    return new_para


def build_id_to_para_map(doc) -> dict:
    """
    Walks the live document XML and builds a map:
      { element_id (str) -> docx Paragraph object }

    IDs are assigned in the same deterministic counter order used during
    read_structure(), so they match the JSON IDs exactly.
    """
    id_map = {}
    body_counter = 0

    for child in doc.element.body:
        if child.tag == qn("w:p"):
            p = DocxParagraph(child, doc)
            if p.text.strip():
                uid = f"p_{body_counter:04d}"
                id_map[uid] = p
                body_counter += 1

        elif child.tag == qn("w:tbl"):
            table = Table(child, doc)
            tbl_idx = body_counter
            body_counter += 1
            for r_idx, row in enumerate(table.rows):
                for c_idx, cell in enumerate(row.cells):
                    p_counter = 0
                    for p in cell.paragraphs:
                        if p.text.strip():
                            uid = f"tbl_{tbl_idx:04d}_r{r_idx}c{c_idx}_p{p_counter}"
                            id_map[uid] = p
                            p_counter += 1

    return id_map


def apply_patches(doc, patches: dict):
    """
    patches: { id -> {text, bold?, italic?, align?, color?} }
    """
    id_map = build_id_to_para_map(doc)
    log = []   # [{id, status, text_preview}]
    applied = 0
    skipped = 0

    for pid, patch in patches.items():
        para = id_map.get(pid)
        if para is None:
            logger.warning("patch id '%s' not found in document map — skipping", pid)
            log.append({"id": pid, "status": "SKIPPED_NOT_IN_DOC",
                        "patch_text": patch.get("text", "")[:80]})
            skipped += 1
            continue

        text      = patch.get("text", para.text)
        bold      = patch.get("bold")
        italic    = patch.get("italic")
        align     = patch.get("align")
        color     = patch.get("color")
        runs_spec = patch.get("runs")   # explicit runs array overrides markdown parsing
        lines     = text.split("\n") if "\n" in text else [text]

        # For single-line content, explicit runs apply to the whole paragraph.
        # For multi-line (\n-split), runs_spec is ignored per-line — each line
        # is individually parsed for inline markdown.
        set_para_text(para, lines[0], bold=bold, italic=italic, align=align,
                      color=color, runs=runs_spec if len(lines) == 1 else None)
        cursor = para
        for extra in lines[1:]:
            cursor = clone_after(cursor, extra, bold=bold, italic=italic,
                                 align=align, color=color)
        log.append({"id": pid, "status": "APPLIED",
                    "text_preview": text[:80]})
        applied += 1

    # IDs in the doc that received NO patch
    not_patched = [pid for pid in id_map if pid not in patches]
    for pid in not_patched:
        log.append({"id": pid, "status": "UNCHANGED"})

    logger.info(
        "patches applied: %d applied, %d skipped (id not in doc), %d unchanged",
        applied, skipped, len(not_patched),
    )


# ── Main ──────────────────────────────────────────────────────────────────────

def protocol_section_filler(protocol:ClinicalTrialProtocol, trial_id: int, s3_prefix: str) -> BytesIO:
    # ── Config ────────────────────────────────────────────────────────────────
    model     = ModelProvider.BEDROCK_CLAUDE_SONNET_4_6

    # ── Download template from S3 ─────────────────────────────────────────────
    sc = S3MediaStorage()
    sc.bucket = get_settings().MEDIALIBRARY_BUCKET
    template_key = s3_prefix + "enem_part.docx"
    logger.info("downloading template — bucket=%s key=%s", sc.bucket, template_key)
    document_bytes = sc.download(template_key)
    if document_bytes is None:
        raise RuntimeError(f"Failed to download template from S3: {template_key} (bucket={sc.bucket})")
    logger.info("template downloaded: %d bytes", len(document_bytes))
    template_stream = BytesIO(document_bytes)
    llm_client = LiteLLMClient(model_name=model.value)
    logger.info("doc_section_filler starting — model=%s", model.value)

    # Load document structure from the downloaded template
    logger.info("[1/4] loading document structure")
    structure = create_doc_json(template_stream, source_label=template_key)
    logger.info("document structure loaded: %d body elements", len(structure["body"]))

    # Split into sections
    logger.info("[2/4] splitting by Heading 1")
    sections = split_by_heading1(structure["body"])
    for i, s in enumerate(sections):
        elem_count = len(flatten_elements(s, section_number=s.get("section_number", "")))
        logger.debug(
            "section %02d [%s]: '%s' (%d elements)",
            i + 1, s.get("section_number", ""), s["heading"][:50], elem_count,
        )

    # Parallel LLM calls — per-section
    logger.info("[3/4] calling LLM for each section (parallel)")
    all_patches = get_all_patches(sections, protocol, llm_client=llm_client)
    logger.info("total unique patches collected: %d", len(all_patches))

    # Apply patches to docx
    logger.info("[4/4] applying patches to document")
    template_stream.seek(0)
    doc = Document(template_stream)
    apply_patches(doc, all_patches)

    # Return filled document as BytesIO
    doc_bytes = BytesIO()
    doc.save(doc_bytes)
    doc_bytes.seek(0)

    logger.info("doc_section_filler complete")
    return doc_bytes


if __name__ == "__main__":
    protocol_section_filler(None, 13, "protocol-documents/13/")
