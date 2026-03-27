"""
Conflict detector for the existing-doc pipeline.

For each confirmed replacement, compares the existing DOCX section text against
the new (DB draft) content and flags semantic deltas that should receive yellow
highlights in the output document.

Returns a mapping  { section_type_str: List[str] }  of uncertain fields.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Dict, List

from pydantic import BaseModel, ConfigDict, Field
from pydantic_ai import Agent

from common.utils.util_ml import get_bedrock_model_config

logger = logging.getLogger(__name__)

_HAIKU_MODEL_PATH = "bedrock:us.anthropic.claude-3-5-haiku-20241022-v1:0"


class _ChangedConcepts(BaseModel):
    model_config = ConfigDict(extra="forbid")
    changed_concepts: List[str] = Field(default_factory=list)


def _haiku_agent(output_type):
    """Create a lightweight pydantic-ai Agent using Bedrock Haiku 3.5."""
    _, model = get_bedrock_model_config(_HAIKU_MODEL_PATH)
    return Agent(model=model, output_type=output_type, retries=1)


async def detect_conflicts(
    confirmed_replacements: List[dict],
    existing_text_by_section: Dict[str, str],
    new_text_by_section: Dict[str, str],
) -> Dict[str, List[str]]:
    """
    For each confirmed replacement, run a lightweight semantic diff and return
    a dict of ``{section_type: [field_or_concept, ...]}``.

    The caller appends the returned field names to ``section.uncertain_fields``
    so ``stage_doc_filler`` applies yellow highlights.

    Args:
        confirmed_replacements: list of ProposedReplacement dicts (already confirmed).
        existing_text_by_section: {section_type: extracted text from uploaded doc}.
        new_text_by_section: {section_type: approved DB draft text}.
    """
    tasks = [
        _diff_one_section(
            section_type=r["section_type"],
            existing=existing_text_by_section.get(r["section_type"], ""),
            new=new_text_by_section.get(r["section_type"], ""),
            conflict_severity=r.get("conflict_severity", "none"),
        )
        for r in confirmed_replacements
        if r.get("proposed_action") in ("replace", "merge", "flag_conflict")
    ]
    results = await asyncio.gather(*tasks, return_exceptions=False)

    return {section_type: fields for section_type, fields in results if fields}


async def _diff_one_section(
    section_type: str,
    existing: str,
    new: str,
    conflict_severity: str,
) -> tuple[str, List[str]]:
    """
    Call a fast LLM to identify semantic deltas between existing and new text.
    Returns ``(section_type, [uncertain_field_names])``.
    """
    if not existing or not new:
        return section_type, []

    # For minor/no conflicts, skip expensive LLM call
    if conflict_severity == "none":
        return section_type, []

    try:
        # NOTE: why do we need to import those here while we don't use? Any specific reason?
        # from common.utils.utils_llm import LLMClient, ModelProvider

        prompt = f"""Compare the EXISTING and NEW versions of the '{section_type}' section.
List concepts or data points that are present in EXISTING but changed or absent in NEW.
Return JSON: {{"changed_concepts": ["concept1", "concept2"]}}

EXISTING (from uploaded document):
{existing[:2000]}

NEW (from database draft):
{new[:2000]}
"""
        result = await _haiku_agent(_ChangedConcepts).run(
            prompt, model_settings={"max_tokens": 400}
        )
        return section_type, result.output.changed_concepts
    except Exception as exc:
        logger.warning("Conflict detection failed for %s: %s", section_type, exc)
        return section_type, []
