"""
stage_section_generator.py

Stage 2 — Parallel Section Generation.

Iterates the GenerationPlan, resolves the agent type for each section by
querying SectionAgentSettings in the database (rather than relying on a
hardcoded registry), then runs all section agents concurrently via
``asyncio.gather``.

Sections whose plan action is ``copy_from_db`` are taken from the approved DB
draft without calling an LLM.  Sections flagged ``skip`` are omitted.
Sections flagged ``flag_for_review`` are generated but all fields marked uncertain.

Returns ``Dict[str, DocumentSectionContent]`` keyed by section_name.
"""
from __future__ import annotations
import asyncio
import logging
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from common.db.multi_db_session import get_multi_db_session
from _agents._runtime.generate.generate_doc_agent import GenerateDocAgent, make_doc_section_deps
from _agents._runtime.generate.generation_planner import GenerationPlan, SectionStrategy
from common.sqlalchemy_models.my_trials._agent.enum import (
    AgentJobStepStage,
    AgentJobStepStatus,
)
from common.sqlalchemy_models.my_trials._agent.generate import AgentJobStep
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialSection
from my_trials.generate.new_doc.doc_models import DocumentSectionContent, SubSection, Para

if TYPE_CHECKING:
    from common.sqlalchemy_models.my_trials._agent.generate import AgentJob
    from my_trials._util.utils_knowledge_base import KnowledgeBaseService
    from my_trials._util.pipeline_event_writer import PipelineEventWriter
    from my_trials.generate.new_doc.handler_doc_generate import TrialInfo, SectionContext

logger = logging.getLogger(__name__)


# ============================================================================
# Public entry point
# ============================================================================

async def run_section_generation_stage(
    *,
    job: "AgentJob",
    trial_id: int,
    org_id: int,
    user_id: int,
    plan: GenerationPlan,
    trial_info: "TrialInfo",
    section_contexts: List["SectionContext"],
    db: AsyncSession,
    db_type: str = "portal",
    kb_service: "KnowledgeBaseService",
    event_writer: "PipelineEventWriter",
    connection_id: str = "",
    user_answers: Optional[Dict[str, Any]] = None,
    conversation_id: Optional[int] = None,
) -> Dict[str, DocumentSectionContent]:
    """
    Run all section agents concurrently and return a
    ``{section_name: DocumentSectionContent}`` mapping.

    Errors in individual section agents are caught per-section so a single
    failure does not abort the whole pipeline — the section is marked fully
    uncertain and generation continues.
    """
    # Build lookup: section_uq_id → SectionContext
    ctx_by_type: Dict[str, "SectionContext"] = {
        sc.section_uq_id: sc for sc in section_contexts if sc.section_uq_id
    }
    # Resolve agent_type from DB for each section_id we know about
    agent_type_by_section_id = await _resolve_agent_types(
        db=db,
        deliverable_id=trial_info.deliverable_id,
        section_ids=[sc.section_id for sc in section_contexts],
    )

    pending = []
    step_index = 2  # step 1 is planning
    for strategy in plan.section_strategies:
        if strategy.action == "skip":
            continue

        section_ctx = ctx_by_type.get(strategy.section_type)
        if section_ctx is None:
            logger.warning("No section context for type '%s' — skipping", strategy.section_type)
            continue

        agent_type = agent_type_by_section_id.get(section_ctx.section_id)
        if agent_type is None:
            logger.warning(
                "No agent_id configured for section_id=%d ('%s') — skipping",
                section_ctx.section_id, section_ctx.section_name,
            )
            continue

        pending.append((strategy, section_ctx, agent_type, step_index))
        step_index += 1

    # Shared mutable counter [done, total].
    # asyncio is single-threaded — no lock needed; only one coroutine runs between
    # two consecutive await points, so counter[0] += 1 is always atomic.
    # progress_pct maps section completion linearly across 20%–80%.
    counter = [0, len(pending)]

    tasks = [
        _run_one_section(
            job=job,
            trial_id=trial_id,
            org_id=org_id,
            user_id=user_id,
            strategy=strategy,
            section_ctx=section_ctx,
            agent_type=agent_type,
            trial_info=trial_info,
            db_type=db_type,
            kb_service=kb_service,
            event_writer=event_writer,
            connection_id=connection_id,
            step_index=idx,
            user_answers=user_answers,
            progress_counter=counter,
            conversation_id=conversation_id,
        )
        for strategy, section_ctx, agent_type, idx in pending
    ]

    results = await asyncio.gather(*tasks, return_exceptions=False)

    sections: Dict[str, DocumentSectionContent] = {}
    for item in results:
        if item is not None:
            section_name, section = item
            sections[section_name] = section

    return sections


# ============================================================================
# DB helper — resolve agent type per section
# ============================================================================

async def _resolve_agent_types(
    *,
    db: AsyncSession,
    deliverable_id: int,
    section_ids: List[int],
) -> Dict[int, str]:
    """
    Read section_uq_id from MyTrialSection for the given section IDs.
    Returns ``{section_id: section_uq_id}`` — section_uq_id doubles as the specialist tool_id.
    """
    if not section_ids:
        return {}

    result = await db.execute(
        select(MyTrialSection.id, MyTrialSection.section_uq_id)
        .where(
            and_(
                MyTrialSection.deliverable_id == deliverable_id,
                MyTrialSection.id.in_(section_ids),
                MyTrialSection.section_uq_id.isnot(None),
            )
        )
    )
    return {row.id: row.section_uq_id for row in result.fetchall()}


# ============================================================================
# Per-section runner
# ============================================================================

async def _run_one_section(
    *,
    job: "AgentJob",
    trial_id: int,
    org_id: int,
    user_id: int,
    strategy: SectionStrategy,
    section_ctx: "SectionContext",
    agent_type: str,
    trial_info: "TrialInfo",
    db_type: str,
    kb_service: "KnowledgeBaseService",
    event_writer: "PipelineEventWriter",
    connection_id: str = "",
    step_index: int,
    user_answers: Optional[Dict[str, Any]] = None,
    progress_counter: Optional[List[int]] = None,
    conversation_id: Optional[int] = None,
) -> Optional[tuple[str, DocumentSectionContent]]:
    """Execute one section agent run, persist the step, broadcast events.

    Each concurrent call opens its own AsyncSession to avoid the
    "Session is already flushing" error that occurs when multiple coroutines
    share a single session inside asyncio.gather.
    """
    section_name = section_ctx.section_name

    await event_writer.emit(
        event_type="generation_stage_start",
        content=f"Generating section: {section_name}",
        stage="section_generation",
        section_name=section_name,
    )

    # Each concurrent task uses its own session to avoid "Session is already
    # flushing" errors that occur when multiple coroutines share one session.
    async with get_multi_db_session(db_type) as db:
        step = AgentJobStep(
            job_id=job.id,
            stage=AgentJobStepStage.SECTION_GENERATE,
            step_name=f"section_{section_ctx.section_id}",
            step_index=step_index,
            status=AgentJobStepStatus.IN_PROGRESS,
            started_at=datetime.now(timezone.utc),
            input_data={
                "section_id": section_ctx.section_id,
                "section_name": section_name,
                "agent_type": agent_type,
                "action": strategy.action,
            },
        )
        db.add(step)
        await db.commit()  # flush + commit: release FK KEY SHARE lock on agent_jobs before the long LLM call

        section: Optional[DocumentSectionContent] = None

        try:
            # ── copy_from_db path ──────────────────────────────────────────────
            if strategy.action == "copy_from_db":
                import re as _re
                content = section_ctx.content or ""
                parts = _re.split(r"(?m)^#{1,3}\s+.+\n?", content)
                headings = _re.findall(r"(?m)^#{1,3}\s+(.+)", content)

                subsections: list[SubSection] = []
                if parts[0].strip():
                    subsections.append(SubSection(paragraphs=[Para(content=parts[0].strip())]))
                for title, body in zip(headings, parts[1:]):
                    body_text = body.strip()
                    subsections.append(SubSection(
                        title=title.strip(),
                        paragraphs=[Para(content=body_text)] if body_text else [],
                    ))
                if not subsections and content:
                    subsections = [SubSection(paragraphs=[Para(content=content)])]

                section = DocumentSectionContent(
                    section_title=section_name,
                    section_name=section_name,
                    subsections=subsections,
                )
                step.status = AgentJobStepStatus.COMPLETED
                step.output_data = section.model_dump()
                step.completed_at = datetime.now(timezone.utc)
                await db.flush()
                await event_writer.emit(
                    event_type="generation_stage_complete",
                    content=f"Section '{section_name}' copied from approved draft",
                    stage="section_generation",
                    section_name=section_name,
                    uncertain_fields=[],
                    confidence=1.0,
                )
                await _emit_section_progress(progress_counter, event_writer)
                return section_name, section

            uncertain_all = strategy.action == "flag_for_review"

            # ── LLM generation path ────────────────────────────────────────────
            agent = GenerateDocAgent(agent_type=agent_type)

            deps = await make_doc_section_deps(
                db_session=db,
                deliverable_id=trial_info.deliverable_id,
                trial_id=trial_id,
                org_id=org_id,
                user_id=user_id,
                job_id=job.id,
                step_id=step.id,
                kb_service=kb_service,
                connection_id=connection_id,
                agent_type=agent_type,
                section_id=section_ctx.section_id,
                section_context=_build_section_context(trial_info, section_ctx, strategy, user_answers=user_answers),
                conversation_id=conversation_id,
            )

            prompt = _build_section_prompt(trial_info, section_ctx, strategy, user_answers=user_answers)
            section, thinking_steps = await agent.run(deps, prompt)

            if uncertain_all:
                section.uncertain_fields = [
                    f for f in section.model_fields
                    if f not in ("section_title", "section_name", "uncertain_fields")
                ]

            step.status = AgentJobStepStatus.COMPLETED
            step.thinking_steps = thinking_steps
            step.output_data = section.model_dump()
            step.completed_at = datetime.now(timezone.utc)
            await db.flush()

        except Exception as exc:
            logger.error("Section generation failed for '%s': %s", section_name, exc, exc_info=True)
            step.status = AgentJobStepStatus.FAILED
            step.error_message = str(exc)
            step.completed_at = datetime.now(timezone.utc)
            try:
                await db.flush()
            except Exception:
                pass

            # Stub section with all fields uncertain, so pipeline continues
            section = DocumentSectionContent(
                section_title=section_name,
                section_name=section_name,
                uncertain_fields=["subsections"],
            )
            await event_writer.emit(
                event_type="generation_stage_complete",
                content=f"Section '{section_name}' failed: {str(exc)[:100]}",
                stage="section_generation",
                section_name=section_name,
                uncertain_fields=section.uncertain_fields,
                confidence=0.0,
                error=str(exc)[:200],
            )
            await _emit_section_progress(progress_counter, event_writer)
            return section_name, section

        await event_writer.emit(
            event_type="generation_stage_complete",
            content=f"Section '{section_name}' generated",
            stage="section_generation",
            section_name=section_name,
            uncertain_fields=section.uncertain_fields if section else [],
            confidence=strategy.estimated_confidence,
        )
        await _emit_section_progress(progress_counter, event_writer)
        return section_name, section


# ============================================================================
# Progress helper
# ============================================================================

async def _emit_section_progress(
    counter: Optional[List[int]],
    event_writer: "PipelineEventWriter",
) -> None:
    """Increment the shared section counter and broadcast the new progress_pct.

    Maps section completion linearly across the 20%–80% pipeline budget:
        progress_pct = 20 + int(done / total * 60)

    No-op when counter is None or total is 0 (guards against division by zero
    and the edge case where all sections were skipped before tasks were built).
    """
    if not counter or counter[1] == 0:
        return
    counter[0] += 1
    progress_pct = 20 + int(counter[0] / counter[1] * 60)
    await event_writer.emit(
        event_type="generation_job_status",
        stage="section_generation",
        progress_pct=progress_pct,
    )


# ============================================================================
# Prompt builders
# ============================================================================

def _build_section_context(
    trial_info: "TrialInfo",
    section_ctx: "SectionContext",
    strategy: SectionStrategy,
    user_answers: Optional[Dict[str, Any]] = None,
) -> str:
    parts = [f"Section: {section_ctx.section_name}"]
    if trial_info.trial_title:
        parts.insert(0, f"Trial: {trial_info.trial_title}")
    if trial_info.conditions:
        parts.insert(1 if trial_info.trial_title else 0, f"Conditions: {', '.join(trial_info.conditions)}")
    if section_ctx.content:
        parts.append(f"\nApproved draft:\n{section_ctx.content[:3000]}")
    if strategy.search_hints:
        parts.append(f"\nSuggested KB searches: {', '.join(strategy.search_hints)}")
    if user_answers:
        qa_lines = "\n".join(f"  Q{idx}: {answer}" for idx, answer in user_answers.items())
        parts.append(f"\nUser-provided context:\n{qa_lines}")
    return "\n".join(parts)


def _build_section_prompt(
    trial_info: "TrialInfo",
    section_ctx: "SectionContext",
    strategy: SectionStrategy,
    user_answers: Optional[Dict[str, Any]] = None,
) -> str:
    section_name = section_ctx.section_name
    db_content = section_ctx.content or "(none — generate from trial context only)"

    hints = ""
    if strategy.search_hints:
        hint_list = "\n".join(f"  - {h}" for h in strategy.search_hints)
        hints = f"\n\nRecommended knowledge-base searches:\n{hint_list}"

    rationale = f"\nPlanning rationale: {strategy.rationale}" if strategy.rationale else ""

    user_answers_section = ""
    if user_answers:
        qa_lines = "\n".join(f"  Q{idx}: {answer}" for idx, answer in user_answers.items())
        user_answers_section = f"\n\n## User-Provided Context\nThe following answers were supplied by the user to fill gaps identified during planning.\nUse them as authoritative inputs when generating this section.\n{qa_lines}"

    ctx_lines = []
    if trial_info.trial_title:
        ctx_lines.append(f"- Title      : {trial_info.trial_title}")
    if trial_info.conditions:
        ctx_lines.append(f"- Conditions : {', '.join(trial_info.conditions)}")
    trial_ctx_block = "\n".join(ctx_lines)

    return f"""Generate the '{section_name}' section for a regulatory document.

## Trial Context
{trial_ctx_block}

## Background
{trial_info.trial_info or 'No additional context.'}{user_answers_section}

## Approved Draft from Database
{db_content}
{rationale}{hints}

## Instructions
1. Set ``section_name`` to exactly: "{section_name}"
2. Populate ``subsections`` with all relevant sub-topics for this section.
3. Use search_knowledge_base to find relevant regulatory guidance and precedents.
4. Use validate_section_quality before finalising.
5. List any fields you are uncertain about in ``uncertain_fields``.
6. Do NOT invent clinical data — if information is missing, note it in uncertain_fields.
"""
