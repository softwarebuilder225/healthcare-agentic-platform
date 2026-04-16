"""
Stage 1 — Generation Planning.

Builds the prompt, runs the ``GenerateDocPlannerAgent``, persists the
``AgentJobStep`` row, and returns the ``GenerationPlan``.

Called by ``handler_doc_generate.run_new_doc_pipeline``.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from _agents._agent_config import AgentConfigManager
from _agents._runtime.generate.generation_planner import (
    GenerationPlan,
    MASTER_AGENT_TYPE,
    create_doc_gen_master_agent,
    make_planner_deps,
)
from _agents._runtime.generate.generate_doc_agent import GenerateDocAgent
from common.sqlalchemy_models.my_trials._agent.enum import AgentJobStepStage, AgentJobStepStatus
from common.sqlalchemy_models.my_trials._agent.generate import AgentJobStep
from common.utils.util_ml import build_model_settings

if TYPE_CHECKING:
    from common.sqlalchemy_models.my_trials._agent.generate import AgentJob
    from my_trials._util.pipeline_event_writer import PipelineEventWriter
    from my_trials._util.utils_knowledge_base import KnowledgeBaseService
    from my_trials.generate.new_doc.handler_doc_generate import (
        TrialInfo, SectionContext
    )

logger = logging.getLogger(__name__)

_STEP_NAME = "generation_planning"
_STEP_INDEX = 1


async def run_planning_stage(
    *,
    job: "AgentJob",
    trial_id: int,
    org_id: int,
    user_id: int,
    trial_info: "TrialInfo",
    section_contexts: List["SectionContext"],
    db: AsyncSession,
    kb_service: "KnowledgeBaseService",
    event_writer: "PipelineEventWriter",
    connection_id: str = "",
    user_answers: Optional[Dict[str, Any]] = None,
    conversation_id: Optional[int] = None,
) -> GenerationPlan:
    """
    Run the planning agent and return a ``GenerationPlan``.

    Side-effects:
    - Creates / updates an ``AgentJobStep`` row.
    - Broadcasts ``generation_stage_start`` / ``generation_stage_complete``.
    """
    await event_writer.emit(event_type="generation_stage_start", stage="planning")
    await event_writer.emit(event_type="generation_job_status", stage="planning", progress_pct=5)

    # ── Create step row ───────────────────────────────────────────────────────
    step = AgentJobStep(
        job_id=job.id,
        stage=AgentJobStepStage.PLANNING,
        step_name=_STEP_NAME,
        step_index=_STEP_INDEX,
        status=AgentJobStepStatus.IN_PROGRESS,
        started_at=datetime.now(timezone.utc),
        input_data={"protocol_id": trial_info.deliverable_id, "section_count": len(section_contexts)},
    )
    db.add(step)
    await db.commit()  # flush + commit: release FK KEY SHARE lock on agent_jobs before the LLM call

    try:
        # ── Build prompt ──────────────────────────────────────────────────────
        prompt = _build_planning_prompt(trial_info, section_contexts, user_answers=user_answers)

        # ── Load master config and build service deps ──────────────────────────
        config_manager = AgentConfigManager(db)
        master_config = await config_manager.get_agent_config(
            deliverable_id=trial_info.deliverable_id,
            agent_type=MASTER_AGENT_TYPE,
        )

        deps = await make_planner_deps(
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

        # ── Build master agent and run ─────────────────────────────────────────
        master = await create_doc_gen_master_agent(master_config, deps)
        result = await master.run(
            prompt,
            deps=deps,
            model_settings=build_model_settings(
                model_path=master_config.model_path,
                max_output_tokens=master_config.max_output_tokens,
                temperature=master_config.temperature,
                thinking_budget_tokens=master_config.thinking_budget_tokens,
                has_structured_output=True,
            ),
        )
        plan = result.output
        thinking_steps = GenerateDocAgent._extract_thinking(result)

        # ── Persist step ──────────────────────────────────────────────────────
        step.status = AgentJobStepStatus.COMPLETED
        step.thinking_steps = thinking_steps
        step.output_data = plan.model_dump()
        step.completed_at = datetime.now(timezone.utc)
        await db.flush()

    except Exception as exc:
        try:
            await db.rollback()
            step.status = AgentJobStepStatus.FAILED
            step.error_message = str(exc)
            step.completed_at = datetime.now(timezone.utc)
            await db.commit()
        except Exception as step_exc:
            logger.error(
                "Failed to mark planning step as FAILED: %s", step_exc, exc_info=True,
            )
        raise

    await event_writer.emit(
        event_type="generation_stage_complete",
        content=f"Planning complete — {len(plan.questions_for_user)} question(s), confidence {plan.overall_confidence:.0%}",
        stage="planning",
        questions_count=len(plan.questions_for_user),
        overall_confidence=plan.overall_confidence,
    )
    await event_writer.emit(event_type="generation_job_status", stage="planning", progress_pct=15)

    return plan


# ---------------------------------------------------------------------------
# Prompt construction
# ---------------------------------------------------------------------------

def _build_planning_prompt(
    trial_info: "TrialInfo",
    section_contexts: List["SectionContext"],
    user_answers: Optional[Dict[str, Any]] = None,
) -> str:
    section_inventory = "\n".join(
        f"  - {sc.section_uq_id}: '{sc.section_name}' (~{len(sc.content)} chars)"
        for sc in section_contexts
    )
    if not section_inventory:
        section_inventory = "  (no approved sections found in database)"

    user_answers_section = ""
    if user_answers:
        qa_lines = "\n".join(
            f"  Q{idx}: {answer}"
            for idx, answer in user_answers.items()
        )
        user_answers_section = f"\n\n## User-Provided Answers\nThe user has already answered the following questions raised during planning.\nUse these answers to inform the GenerationPlan strategies — do NOT repeat\nthese as questions_for_user.\n{qa_lines}"

    trial_info_lines = [f"- Trial ID     : {trial_info.trial_id}"]
    if trial_info.trial_title:
        trial_info_lines.append(f"- Title        : {trial_info.trial_title}")
    if trial_info.conditions:
        trial_info_lines.append(f"- Conditions   : {', '.join(trial_info.conditions)}")
    if trial_info.organization_name:
        trial_info_lines.append(f"- Sponsor      : {trial_info.organization_name}")
    trial_info_block = "\n".join(trial_info_lines)

    return f"""You are a medical-writing planning expert. Analyse the trial context and
the available approved section drafts, then produce a GenerationPlan that guides
the parallel section-generation agents.

## Trial Information
{trial_info_block}

## Trial Context
{trial_info.trial_info or 'No additional trial context provided.'}{user_answers_section}

## Approved Section Inventory
{section_inventory}

## Task
Produce a GenerationPlan with EXACTLY one SectionStrategy per section listed above — no more, no less.

IMPORTANT:
- Use the EXACT section_uq_id string shown above (e.g. full_protocol_study_design) as the section_type field
- Do NOT add sections that are not listed in the Approved Section Inventory above
- For each section:
  - Choose the appropriate action (generate_fresh / copy_from_db / skip / flag_for_review)
  - If action is generate_fresh, provide 2-4 targeted KB search_hints
  - Flag any critical missing information in questions_for_user
  - Estimate confidence (0-1) based on detail available in context
"""
