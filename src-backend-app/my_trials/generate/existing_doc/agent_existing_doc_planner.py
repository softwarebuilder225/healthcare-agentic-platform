"""
Stage 1 (existing-doc) — Diff planning agent.

Extracts text from the uploaded DOCX, compares each section against the
approved DB drafts, and produces an ``ExistingDocPlan`` with proposed
replacements.

The plan *always* sets ``questions_for_user`` so the orchestrator pauses
the job for user confirmation before any patching begins.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from io import BytesIO
from typing import List, Optional, TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncSession

from _agents._runtime.generate.generate_existing_doc_agent import (
    ExistingDocPlan,
    GenerateExistingDocAgent,
    make_existing_doc_planner_deps,
)
from common.sqlalchemy_models.my_trials._agent.enum import AgentJobStepStage, AgentJobStepStatus
from common.sqlalchemy_models.my_trials._agent.generate import AgentJobStep

if TYPE_CHECKING:
    from common.sqlalchemy_models.my_trials._agent.generate import AgentJob
    from my_trials._util.utils_knowledge_base import KnowledgeBaseService
    from my_trials.generate.new_doc.handler_doc_generate import (
        TrialInfo,
        SectionContext,
    )

logger = logging.getLogger(__name__)

_STEP_NAME = "existing_doc_planning"
_STEP_INDEX = 1


async def run_existing_doc_planning_stage(
    *,
    job: "AgentJob",
    trial_id: int,
    org_id: int,
    user_id: int,
    trial_info: "TrialInfo",
    section_contexts: List["SectionContext"],
    uploaded_s3_key: str,
    db: AsyncSession,
    kb_service: "KnowledgeBaseService",
    event_writer,
    connection_id: str = "",
    conversation_id: Optional[int] = None,
) -> ExistingDocPlan:
    """
    Extract uploaded-doc section text, compare with DB drafts, produce plan.

    Side-effects:
    - Creates an ``AgentJobStep`` row.
    - Broadcasts stage events.
    """
    await event_writer.emit(
        event_type="generation_stage_start",
        content="Existing document planning started",
        stage="planning",
    )
    await event_writer.emit(event_type="generation_job_status", stage="planning", progress_pct=5)

    step = AgentJobStep(
        job_id=job.id,
        stage=AgentJobStepStage.PLANNING,
        step_name=_STEP_NAME,
        step_index=_STEP_INDEX,
        status=AgentJobStepStatus.IN_PROGRESS,
        started_at=datetime.now(timezone.utc),
        input_data={"uploaded_s3_key": uploaded_s3_key},
    )
    db.add(step)
    await db.commit()  # flush + commit: release FK KEY SHARE lock on agent_jobs before the LLM call

    try:
        # ── Download and extract text from the uploaded DOCX ─────────────────
        doc_text = await _extract_docx_text(uploaded_s3_key)

        # ── Build comparison prompt ───────────────────────────────────────────
        prompt = _build_existing_doc_prompt(trial_info, section_contexts, doc_text)

        # ── Run the planning agent ────────────────────────────────────────────────
        deps = await make_existing_doc_planner_deps(
            db_session=db,
            deliverable_id=trial_info.deliverable_id,
            trial_id=trial_id,
            org_id=org_id,
            user_id=user_id,
            job_id=job.id,
            step_id=step.id,
            kb_service=kb_service,
            connection_id=connection_id,
            conversation_id=conversation_id,
        )

        planner = GenerateExistingDocAgent()
        plan, thinking_steps = await planner.run(deps, prompt)

        # ── Persist step ──────────────────────────────────────────────────────
        step.status = AgentJobStepStatus.COMPLETED
        step.thinking_steps = thinking_steps
        step.output_data = plan.model_dump()
        step.completed_at = datetime.now(timezone.utc)
        await db.flush()

    except Exception as exc:
        step.status = AgentJobStepStatus.FAILED
        step.error_message = str(exc)
        step.completed_at = datetime.now(timezone.utc)
        await db.flush()
        raise

    await event_writer.emit(
        event_type="generation_stage_complete",
        content=f"Planning complete — {len(plan.proposed_replacements)} replacement(s) proposed",
        stage="planning",
        replacements_proposed=len(plan.proposed_replacements),
        questions_count=len(plan.questions_for_user),
    )
    await event_writer.emit(event_type="generation_job_status", stage="planning", progress_pct=20)
    return plan


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _extract_docx_text(s3_key: str) -> str:
    """Download the uploaded DOCX from S3 and extract plain text."""
    try:
        from common.media.storage import MediaBucketS3Storage
        from docx import Document

        def _download_and_extract() -> str:
            sc = MediaBucketS3Storage()
            doc_bytes = sc.download(s3_key)
            if not doc_bytes:
                raise RuntimeError(f"Failed to download uploaded doc: {s3_key}")
            doc = Document(BytesIO(doc_bytes))
            paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
            return "\n".join(paragraphs)

        return await asyncio.get_event_loop().run_in_executor(None, _download_and_extract)
    except Exception as exc:
        logger.error("DOCX text extraction failed for %s: %s", s3_key, exc)
        return "(failed to extract document text)"


def _summarise_section_content(content: str) -> str:
    """
    Produce a compact but complete summary of a section's content for the
    planning prompt.  When the content contains ## sub-headings (e.g. a
    general_information block with Dosing, Medication, Safety, …) each
    sub-heading is listed with a short excerpt so the planner sees every
    topic, not just the first 800 characters.
    """
    import re
    headings = re.findall(r"(?m)^#{1,3}\s+(.+)", content)
    if not headings:
        return content[:800]

    parts = re.split(r"(?m)^#{1,3}\s+.+\n?", content)
    bodies = parts[1:] if len(parts) > 1 else []

    lines = []
    for title, body in zip(headings, bodies):
        excerpt = body.strip()[:150].replace("\n", " ")
        lines.append(f"  - **{title}**: {excerpt}…" if excerpt else f"  - **{title}**")
    return "\n".join(lines)


def _build_existing_doc_prompt(
    trial_info: "TrialInfo",
    section_contexts: List["SectionContext"],
    uploaded_doc_text: str,
) -> str:
    db_summaries = "\n".join(
        f"\n### {sc.section_name} ({sc.section_type.value})\n{_summarise_section_content(sc.content) if sc.content else '(empty)'}"
        for sc in section_contexts
    ) or "(no approved sections found in database)"

    valid_section_types = ", ".join(
        f"`{sc.section_type.value}`" for sc in section_contexts
    ) or "(none)"

    return f"""You are a medical-writing expert performing a surgical document review.

## Trial Information
- Title    : {trial_info.trial_title or 'Not specified'}

## Uploaded Document (extracted text)
{uploaded_doc_text[:8000]}

## Approved Database Drafts
Each entry is listed as: Section Name (section_type_value)
Use the exact `section_type` value shown in parentheses when filling ProposedReplacement.section_type.

Valid section_type values for this document: {valid_section_types}

{db_summaries}

## Task
Compare each section in the uploaded document against the approved database drafts.
Produce an ExistingDocPlan with:

1. One ProposedReplacement per section:
   - section_type: MUST be one of the valid values listed above — never use uploaded-doc heading text
   - section_title: heading as it appears in the uploaded document
   - proposed_action: replace / keep / merge / flag_conflict
   - existing_summary: 2-3 sentence summary of uploaded content
   - new_summary: 2-3 sentence summary of DB draft
   - diff_reason: why they differ
   - conflict_severity: none / minor / major

2. questions_for_user: list every proposed replacement as a confirmation question
   (e.g., "Replace Section X with the approved draft? Reason: [diff_reason]")
   This list MUST be non-empty — the user must confirm before any patching.

Be conservative: flag_conflict if the existing text contains data not in the DB draft.
"""
