"""
doc_header_footer_filler.py

Fills header and footer floating textboxes in a Word template (.docx) using
protocol metadata. Professional Word templates (like enem.docx) store header/
footer content in mc:Choice floating textbox shapes — NOT in plain
section.header.paragraphs.  This module handles that correctly.

Workflow:
  1. serialize_header_footer(doc)    → dict of labelled slots with IDs/runs
  2. call_llm_for_header_footer(...) → patch instructions from LLM
  3. apply_hf_patches(doc, patches)  → patches applied directly to Document obj

Public API:
  fill_header_footer(doc, protocol, llm_client) -> None   (modifies doc in-place)
"""

import json
import logging
import re
from copy import deepcopy

from docx import Document
from docx.oxml.ns import qn
from lxml import etree

from my_trials.generate.new_doc.doc_models import RenderedDocument
from common.utils.utils_llm import LLMClient

logger = logging.getLogger(__name__)

# ── Namespace constants ───────────────────────────────────────────────────────

MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
W  = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


# ── LLM Prompt ────────────────────────────────────────────────────────────────

HF_SYSTEM_PROMPT = """\
You are filling in the header and footer of a regulatory document.

You will receive:
  - "protocol_metadata": key identifiers for this document (number, version, date,
    sponsor, document title, principal investigator, etc.)
  - "slots": every non-empty textbox paragraph in the header and footer, each with:
      "id"             — unique paragraph identifier (never change this)
      "part"           — "header" or "footer"
      "textbox_index"  — which floating textbox this paragraph belongs to
      "current_runs"   — the list of runs currently in the paragraph (text + formatting)

Your task:
  - Look at each slot's current text and determine what protocol metadata value
    should replace it (e.g. protocol number, version, date, study title, sponsor).
  - If the slot's content is already correct (unlikely on a blank template) — omit it.
  - If you cannot confidently identify the right value for a slot, omit it.

Return a JSON object with two keys, "header" and "footer", each containing an
array of patch objects for that part:
  {
    "header": [
      { "id": "hdr_tb0_p0", "runs": [ { "text": "DEL-156" } ] },
      ...
    ],
    "footer": [
      { "id": "ftr_tb1_p0", "runs": [ { "text": "Version 1.0 — Confidential" } ] },
      ...
    ]
  }

Rules:
  - "runs" must be a list; split over multiple run objects ONLY if you need to
    mix bold/plain text in the same paragraph (e.g. label bold, value plain).
  - Copy format keys from the matching current run where possible.
  - Return ONLY valid JSON. No markdown fences. No commentary outside the JSON.
  - Do NOT invent data not in protocol_metadata; use [TBD] for genuinely unknown values.
"""


# ── Serialise header/footer from a Document object ───────────────────────────

def _run_to_dict(run_el) -> dict | None:
    """Convert a w:r element to a run dict; returns None for empty runs."""
    t_el = run_el.find(qn("w:t"))
    if t_el is None or not t_el.text:
        return None
    props: dict = {"text": t_el.text}
    rpr = run_el.find(qn("w:rPr"))
    if rpr is not None:
        if rpr.find(qn("w:b"))       is not None: props["bold"]        = True
        if rpr.find(qn("w:i"))       is not None: props["italic"]      = True
        if rpr.find(qn("w:u"))       is not None: props["underline"]   = True
        sz = rpr.find(qn("w:sz"))
        if sz is not None:
            props["size_pt"] = int(sz.get(qn("w:val"), 0)) / 2
        va = rpr.find(qn("w:vertAlign"))
        if va is not None:
            val = va.get(qn("w:val"), "")
            if val == "superscript": props["superscript"] = True
            if val == "subscript":   props["subscript"]   = True
    return props


def _para_to_slot(para_el, para_id: str, part: str, textbox_index: int) -> dict | None:
    """
    Converts a w:p element to a slot dict. Returns None for empty paragraphs.
    """
    runs = [_run_to_dict(r) for r in para_el.findall(f".//{{{W}}}r")]
    runs = [r for r in runs if r is not None]
    if not runs:
        return None
    full_text = "".join(r.get("text", "") for r in runs).strip()
    if not full_text:
        return None
    return {
        "id":            para_id,
        "part":          part,
        "textbox_index": textbox_index,
        "current_runs":  runs,
        "current_text":  full_text,
    }


def serialize_header_footer(doc: Document) -> dict:
    """
    Reads ALL sections' headers and footers from *doc* and returns a
    JSON-serialisable dict with all non-empty textbox paragraph slots.

    Structure:
        {
          "header": [ { id, part, textbox_index, current_runs, current_text }, ... ],
          "footer": [ ... ]
        }

    Sections that share the same underlying XML element (link-to-previous) are
    deduplicated so each physical header/footer XML is only serialised once.
    IDs are prefixed with the section index: e.g. "s0_hdr_tb0_p0".

    Uses mc:Choice elements so each floating textbox is only read once
    (mc:Fallback duplicates are skipped automatically).
    """
    result: dict = {"header": [], "footer": []}
    seen_elements: set = set()  # track element object-ids to skip linked-to-prev duplicates

    for sec_idx, section in enumerate(doc.sections):
        for part_name in ("header", "footer"):
            part_el = getattr(section, part_name)._element
            el_oid  = id(part_el)
            if el_oid in seen_elements:
                continue
            seen_elements.add(el_oid)

            short   = "hdr" if part_name == "header" else "ftr"
            prefix  = f"s{sec_idx}_{short}"
            choices = part_el.findall(f".//{{{MC}}}Choice")

            if choices:
                # Template uses mc:Choice floating textboxes (e.g. enem.docx)
                for tb_idx, choice in enumerate(choices):
                    p_count = 0
                    for para_el in choice.findall(f".//{{{W}}}p"):
                        para_id = f"{prefix}_tb{tb_idx}_p{p_count}"
                        slot = _para_to_slot(para_el, para_id, part_name, tb_idx)
                        if slot:
                            result[part_name].append(slot)
                            p_count += 1
            else:
                # Fallback: plain section paragraphs (simpler templates)
                for p_idx, para in enumerate(getattr(section, part_name).paragraphs):
                    para_id = f"{prefix}_p{p_idx}"
                    slot = _para_to_slot(para._element, para_id, part_name, -1)
                    if slot:
                        result[part_name].append(slot)

    return result


# ── LLM call ──────────────────────────────────────────────────────────────────

def call_llm_for_header_footer(
    doc: Document,
    document: RenderedDocument,
    llm_client: LLMClient,
) -> dict:
    """
    Serialises the header/footer slots, calls the LLM with document metadata,
    and returns a patch dict:
        { "header": [ { "id": ..., "runs": [...] } ], "footer": [...] }
    """
    slots = serialize_header_footer(doc)
    total_slots = len(slots["header"]) + len(slots["footer"])
    logger.info("hf_filler: found %d header slots, %d footer slots",
                len(slots["header"]), len(slots["footer"]))

    if total_slots == 0:
        logger.info("hf_filler: no header/footer textbox slots found — skipping LLM call")
        return {"header": [], "footer": []}

    metadata = {
        "document_number":        document.document_number,
        "document_version":       document.document_version,
        "document_date":          document.document_date,
        "document_title":         document.document_title,
        "sponsor":                document.sponsor,
        "principal_investigator": document.principal_investigator,
        "medical_monitor":        document.medical_monitor,
        "ind_number":             document.ind_number,
    }
    metadata = {k: v for k, v in metadata.items() if v is not None}

    prompt = json.dumps({
        "protocol_metadata": metadata,
        "slots":             slots["header"] + slots["footer"],
    }, indent=2)
    logger.info("hf_filler: sending %d slots to LLM (~%d tokens)",
                total_slots, len(prompt) // 4)

    raw = llm_client.generate_response(
        prompt,
        system_prompt=HF_SYSTEM_PROMPT,
        temperature=0.0,
    )

    # Strip optional markdown fences
    raw = re.sub(r"^```json\s*", "", raw.strip())
    raw = re.sub(r"^```\s*",     "", raw)
    raw = re.sub(r"\s*```\s*$",  "", raw)

    patches = json.loads(raw)
    h_count = len(patches.get("header", []))
    f_count = len(patches.get("footer", []))
    logger.info("hf_filler: received %d header patches, %d footer patches", h_count, f_count)
    return patches


# ── Apply patches to Document in-place ───────────────────────────────────────

def _apply_run_patch(run_el, run_patch: dict) -> None:
    """Overwrite text on an existing w:r element, preserving its rPr formatting."""
    t_el = run_el.find(qn("w:t"))
    if t_el is not None:
        t_el.text = run_patch.get("text", t_el.text or "")
        if t_el.text and (t_el.text[0] == " " or t_el.text[-1] == " "):
            t_el.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")


def apply_hf_patches(doc: Document, patches: dict) -> None:
    """
    Apply header/footer patches directly to *doc* (in-place).

    patches format:
        {
          "header": [ { "id": "s0_hdr_tb0_p0", "runs": [ {"text": "DEL-156"} ] } ],
          "footer": [ { "id": "s0_ftr_tb1_p0", "runs": [ {"text": "Version 1.0"} ] } ]
        }
    """
    # Build id → (part_el, choices, tb_idx, para_pos) by re-walking all sections,
    # same deduplication logic as serialize_header_footer.
    id_map: dict = {}
    seen_elements: set = set()

    for sec_idx, section in enumerate(doc.sections):
        for part_name in ("header", "footer"):
            part_el = getattr(section, part_name)._element
            el_oid  = id(part_el)
            if el_oid in seen_elements:
                continue
            seen_elements.add(el_oid)

            short   = "hdr" if part_name == "header" else "ftr"
            prefix  = f"s{sec_idx}_{short}"
            choices = part_el.findall(f".//{{{MC}}}Choice")

            if choices:
                for tb_idx, choice in enumerate(choices):
                    p_count = 0
                    for para_el in choice.findall(f".//{{{W}}}p"):
                        runs_text = "".join(
                            (t.text or "")
                            for r in para_el.findall(f".//{{{W}}}r")
                            for t in r.findall(qn("w:t"))
                        ).strip()
                        if runs_text:
                            para_id = f"{prefix}_tb{tb_idx}_p{p_count}"
                            id_map[para_id] = (part_el, choices, tb_idx, p_count)
                            p_count += 1
            else:
                for p_idx, para in enumerate(getattr(section, part_name).paragraphs):
                    if para.text.strip():
                        para_id = f"{prefix}_p{p_idx}"
                        id_map[para_id] = (part_el, [], -1, p_idx)

    for part_name, part_patches in patches.items():
        if not part_patches:
            continue

        for patch in part_patches:
            pid = patch.get("id")
            if not pid or pid not in id_map:
                logger.warning("hf_filler: patch id '%s' not found — skipping", pid)
                continue

            part_el, choices, tb_idx, para_pos = id_map[pid]

            # Resolve target paragraph element
            if choices:
                try:
                    choice = choices[tb_idx]
                except IndexError:
                    logger.warning("hf_filler: textbox index %d out of range — skipping '%s'", tb_idx, pid)
                    continue
                non_empty_paras = []
                for para_el in choice.findall(f".//{{{W}}}p"):
                    runs_text = "".join(
                        (t.text or "")
                        for r in para_el.findall(f".//{{{W}}}r")
                        for t in r.findall(qn("w:t"))
                    ).strip()
                    if runs_text:
                        non_empty_paras.append(para_el)
            else:
                # Resolve via part_el directly for plain-paragraph templates
                non_empty_paras = [
                    p for p in part_el.findall(f".//{{{W}}}p")
                    if "".join(
                        (t.text or "")
                        for r in p.findall(f".//{{{W}}}r")
                        for t in r.findall(qn("w:t"))
                    ).strip()
                ]

            if para_pos >= len(non_empty_paras):
                logger.warning("hf_filler: paragraph pos %d not found for '%s' — skipping", para_pos, pid)
                continue

            target_para = non_empty_paras[para_pos]
            patch_runs  = patch.get("runs", [])
            existing_runs = target_para.findall(qn("w:r"))

            # Patch runs positionally; add/remove as needed
            for i, run_patch in enumerate(patch_runs):
                if i < len(existing_runs):
                    _apply_run_patch(existing_runs[i], run_patch)
                else:
                    # Clone last run as template to inherit formatting
                    template = deepcopy(existing_runs[-1]) if existing_runs else etree.SubElement(target_para, qn("w:r"))
                    t_el = template.find(qn("w:t"))
                    if t_el is None:
                        t_el = etree.SubElement(template, qn("w:t"))
                    t_el.text = run_patch.get("text", "")
                    if t_el.text and (t_el.text[0] == " " or t_el.text[-1] == " "):
                        t_el.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                    target_para.append(template)

            # Remove surplus runs if patch has fewer runs than original
            for surplus in existing_runs[len(patch_runs):]:
                target_para.remove(surplus)

            logger.debug("hf_filler: patched '%s' → %s",
                         pid, [r.get("text", "") for r in patch_runs])


# ── Public entry point ────────────────────────────────────────────────────────

def fill_header_footer(
    doc: Document,
    document: RenderedDocument,
    llm_client: LLMClient,
) -> None:
    """
    Main entry point — modifies *doc* in-place.

    1. Serialises header/footer textbox slots from *doc*.
    2. Calls the LLM with protocol metadata to generate patches.
    3. Applies patches back to *doc*.

    The caller is responsible for saving the document afterwards.
    If no textbox slots are found (e.g. template has no header/footer),
    the function logs a warning and returns silently.
    """
    logger.info("hf_filler: starting header/footer fill")
    try:
        patches = call_llm_for_header_footer(doc, document, llm_client)
        apply_hf_patches(doc, patches)
        logger.info("hf_filler: header/footer fill complete")
    except Exception as exc:
        logger.error("hf_filler: failed — %s", exc, exc_info=True)
        raise
