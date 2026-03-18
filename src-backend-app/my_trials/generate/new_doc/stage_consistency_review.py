"""
stage_consistency_review.py

Stage 3 — Consistency Review (map-reduce).

Phase A (parallel): Extract compact "section commitments" JSON per section.
Phase B (single call): Consistency check over all commitments.
Phase C (targeted): LLM-identified adjacency pair deep-dives when severity=error found.

Unlike the previous implementation, section types are not hardcoded — the LLM
identifies which pairs of sections to compare based on their actual names and
content commitments, making this stage generic for any document type.

Inconsistent fields are appended to ``section.uncertain_fields`` so they
get yellow-highlighted in the final DOCX.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field
from pydantic_ai import Agent
from sqlalchemy.ext.asyncio import AsyncSession

from common.utils.util_ml import get_bedrock_model_config

from common.sqlalchemy_models.my_trials._agent.enum import (
    AgentJobStepStage,
    AgentJobStepStatus,
)
from common.sqlalchemy_models.my_trials._agent.generate import AgentJobStep
from common.utils.utils_websocket import websocket_manager, Message
from my_trials.generate.new_doc.doc_models import DocumentSectionContent

if TYPE_CHECKING:
    from common.sqlalchemy_models.my_trials._agent.generate import AgentJob

logger = logging.getLogger(__name__)


# ============================================================================
# Output models
# ============================================================================

class ConsistencyIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    section_a: str
    section_b: str
    field: str
    issue: str
    severity: str  # "warning" | "error"
    suggested_fix: str = ""


class ConsistencyReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issues: List[ConsistencyIssue] = Field(default_factory=list)
    overall_consistent: bool = True
    summary: str = ""


# ---------------------------------------------------------------------------
# Private pydantic-ai output models + agent helper
# ---------------------------------------------------------------------------

_HAIKU_MODEL_PATH = "bedrock:us.anthropic.claude-3-5-haiku-20241022-v1:0"


class _SectionCommitmentsOutput(BaseModel):
    """Accepts any JSON fields the LLM returns for section commitments."""
    model_config = ConfigDict(extra="allow")


class _AdjacencyPairsOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pairs: List[List[str]] = Field(default_factory=list)


class _DeepDiveOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    issues: List[ConsistencyIssue] = Field(default_factory=list)


def _haiku_agent(output_type):
    """Create a lightweight pydantic-ai Agent using Bedrock Haiku 3.5."""
    _, model = get_bedrock_model_config(_HAIKU_MODEL_PATH)
    return Agent(model=model, output_type=output_type, retries=1)


# ============================================================================
# Public entry point
# ============================================================================

async def run_consistency_review(
    *,
    job: "AgentJob",
    sections: Dict[str, DocumentSectionContent],
    db: AsyncSession,
    connection_id: str,
    deliverable_id: int,
    org_id: int,
    user_id: int,
) -> Dict[str, Any]:
    """
    Run the full map-reduce consistency review.

    Side-effects:
    - Creates ``AgentJobStep`` rows for each phase.
    - Broadcasts progress events.
    - Mutates ``section.uncertain_fields`` for inconsistent fields.

    Returns the (mutated) ``sections`` dict for use in the next pipeline stage.
    """
    await websocket_manager.send_to_user(
        org_id=org_id,
        user_id=user_id,
        message=Message(
            type="generation_stage_start",
            action="my_trials_deliverables_generate_doc",
            job_id=job.id,
            stage="consistency_review",
        ).to_dict(),
    )

    # ── Phase A: extract commitments per section (parallel) ──────────────────
    commit_tasks = [
        _extract_commitments(section_name=name, section=sec, db=db, job=job, deliverable_id=deliverable_id)
        for name, sec in sections.items()
    ]
    commitment_results: List[Optional[Dict[str, Any]]] = await asyncio.gather(
        *commit_tasks, return_exceptions=False
    )
    commitments = {r["section_name"]: r for r in commitment_results if r}

    # ── Phase B: global reduce ────────────────────────────────────────────────
    report = await _reduce_consistency_check(
        commitments=commitments,
        db=db,
        job=job,
        deliverable_id=deliverable_id,
        connection_id=connection_id,
    )

    # ── Phase C: adjacency deep-dives if errors found ─────────────────────────
    has_errors = any(i.severity == "error" for i in report.issues)
    if has_errors:
        # Ask the LLM which pairs to deep-dive, rather than hardcoding them
        pairs_to_check = await _identify_adjacency_pairs(
            commitments=commitments,
            issues=report.issues,
        )
        deep_dive_tasks = [
            _adjacency_deepdive(
                name_a=a, sec_a=sections[a],
                name_b=b, sec_b=sections[b],
                db=db, job=job, deliverable_id=deliverable_id,
                connection_id=connection_id,
            )
            for a, b in pairs_to_check
            if a in sections and b in sections
        ]
        extra_issues_lists = await asyncio.gather(*deep_dive_tasks, return_exceptions=False)
        for extras in extra_issues_lists:
            report.issues.extend(extras)

    # ── Propagate uncertain_fields ────────────────────────────────────────────
    for issue in report.issues:
        for name, sec in sections.items():
            if issue.section_a == name or issue.section_b == name:
                field = issue.field
                if field and field not in sec.uncertain_fields:
                    sec.uncertain_fields.append(field)

    report.overall_consistent = not any(i.severity == "error" for i in report.issues)

    await websocket_manager.send_to_user(
        org_id=org_id,
        user_id=user_id,
        message=Message(
            type="generation_stage_complete",
            action="my_trials_deliverables_generate_doc",
            job_id=job.id,
            stage="consistency_review",
            issues_count=len(report.issues),
            has_errors=has_errors,
        ).to_dict(),
    )
    return sections


# ============================================================================
# Phase A: commitment extraction
# ============================================================================

async def _extract_commitments(
    *,
    section_name: str,
    section: DocumentSectionContent,
    db: AsyncSession,
    job: "AgentJob",
    deliverable_id: int,
) -> Optional[Dict[str, Any]]:
    """Extract a compact commitment JSON for *section* via LLM."""
    try:
        section_json = json.dumps(section.model_dump(exclude={"uncertain_fields"}), default=str)

        prompt = f"""Extract key commitments from the '{section_name}' section as a compact JSON object.

Include only fields present in the section. Common fields to look for:
- population, primary_endpoints, key_timepoints, inclusion_summary, statistical_claims, intervention_summary

Return ONLY a JSON object.

Section JSON:
{section_json[:4000]}
"""
        result = await _haiku_agent(_SectionCommitmentsOutput).run(
            prompt, model_settings={"max_tokens": 400}
        )
        commitments = result.output.model_dump()
        commitments["section_name"] = section_name
        return commitments
    except Exception as exc:
        logger.warning("Commitment extraction failed for '%s': %s", section_name, exc)
        return {"section_name": section_name}


# ============================================================================
# Phase B: global reduce
# ============================================================================

async def _reduce_consistency_check(
    *,
    commitments: Dict[str, Any],
    db: AsyncSession,
    job: "AgentJob",
    deliverable_id: int,
    connection_id: str,
) -> ConsistencyReport:
    """Run a single consistency-check LLM call over all section commitments."""
    step = AgentJobStep(
        job_id=job.id,
        stage=AgentJobStepStage.CONSISTENCY_REVIEW,
        step_name="global_consistency_reduce",
        step_index=20,
        status=AgentJobStepStatus.IN_PROGRESS,
        started_at=datetime.now(timezone.utc),
        input_data={"sections_checked": list(commitments.keys())},
    )
    db.add(step)
    await db.commit()  # flush + commit: release FK KEY SHARE lock on agent_jobs before the LLM call

    try:
        commitments_text = json.dumps(commitments, indent=2)

        prompt = f"""Review the following section commitments from a regulatory document and identify
any internal inconsistencies. Return ONLY a JSON object with key "issues":
[{{"section_a": "...", "section_b": "...", "field": "...", "issue": "...",
   "severity": "warning|error", "suggested_fix": "..."}}]

Use actual section names from the commitments (not generic labels).
Common issues to check:
- Population defined differently across sections
- Primary endpoints not powered in statistical section
- Inclusion/exclusion criteria incompatible with objectives
- Schedule timepoints don't match intervention duration
- Statistical assumptions don't match design section

Commitments:
{commitments_text}
"""
        result = await _haiku_agent(ConsistencyReport).run(
            prompt, model_settings={"max_tokens": 1200}
        )
        report = result.output

        step.status = AgentJobStepStatus.COMPLETED
        step.output_data = report.model_dump()
        step.completed_at = datetime.now(timezone.utc)
        await db.flush()
        return report

    except Exception as exc:
        logger.error("Global consistency reduce failed: %s", exc, exc_info=True)
        step.status = AgentJobStepStatus.FAILED
        step.error_message = str(exc)
        step.completed_at = datetime.now(timezone.utc)
        await db.flush()
        return ConsistencyReport(summary=f"Review failed: {exc}")


# ============================================================================
# Phase C helpers
# ============================================================================

async def _identify_adjacency_pairs(
    *,
    commitments: Dict[str, Any],
    issues: List[ConsistencyIssue],
) -> List[tuple[str, str]]:
    """
    Ask the LLM which section pairs should receive targeted deep-dive reviews,
    based on the available section names and detected issues.

    Returns a deduplicated list of ``(section_name_a, section_name_b)`` tuples.
    Falls back to deriving pairs directly from the error issues if LLM fails.
    """
    error_pairs: List[tuple[str, str]] = [
        (i.section_a, i.section_b) for i in issues if i.severity == "error"
    ]
    if not error_pairs:
        return []

    try:
        section_names = list(commitments.keys())
        issues_text = json.dumps([i.model_dump() for i in issues if i.severity == "error"], indent=2)

        prompt = f"""Given these error-severity inconsistency issues between sections of a regulatory document,
identify the most important section PAIRS to deep-dive for targeted consistency checks.
Return at most 3 pairs as JSON: {{"pairs": [["Section A", "Section B"], ...]}}
Use exact section names from the list provided.

Available sections: {json.dumps(section_names)}
Issues found:
{issues_text}
"""
        result = await _haiku_agent(_AdjacencyPairsOutput).run(
            prompt, model_settings={"max_tokens": 200}
        )
        pairs = [(p[0], p[1]) for p in result.output.pairs if len(p) == 2]
        # Deduplicate, keeping order
        seen: set = set()
        result = []
        for pair in pairs:
            key = tuple(sorted(pair))
            if key not in seen:
                seen.add(key)
                result.append(pair)
        return result
    except Exception as exc:
        logger.warning("Adjacency pair identification failed: %s — falling back to error pairs", exc)
        # Fall back: derive unique pairs from error issues
        seen = set()
        result = []
        for a, b in error_pairs:
            key = tuple(sorted([a, b]))
            if key not in seen:
                seen.add(key)
                result.append((a, b))
        return result


async def _adjacency_deepdive(
    *,
    name_a: str,
    sec_a: DocumentSectionContent,
    name_b: str,
    sec_b: DocumentSectionContent,
    db: AsyncSession,
    job: "AgentJob",
    deliverable_id: int,
    connection_id: str,
) -> List[ConsistencyIssue]:
    """Run a focused consistency check between two named sections."""
    try:
        a_json = json.dumps(sec_a.model_dump(exclude={"uncertain_fields"}), default=str)[:2000]
        b_json = json.dumps(sec_b.model_dump(exclude={"uncertain_fields"}), default=str)[:2000]

        prompt = f"""Perform a focused consistency review between '{name_a}' and '{name_b}'.
Identify specific fields that conflict. Return JSON: {{"issues": [...]}}

Section '{name_a}':
{a_json}

Section '{name_b}':
{b_json}
"""
        result = await _haiku_agent(_DeepDiveOutput).run(
            prompt, model_settings={"max_tokens": 600}
        )
        return result.output.issues
    except Exception as exc:
        logger.warning("Adjacency deep-dive failed ('%s'↔'%s'): %s", name_a, name_b, exc)
        return []
