"""
handler_validate.py

Core DTOs, DB helpers, and the document validation pipeline orchestrator.

Pipeline stages:
    Stage 1 — VALIDATION_PLANNING: Planner analyses documents + intent → ValidationPlan
    Stage 2 — CHECK_EXECUTION:     Parallel specialist checks via asyncio.gather()
    Stage 3 — SYNTHESIS:           Compile findings into ValidationReport

Public exports
--------------
RunValidationPipelineForm     — request form DTO
run_validation_pipeline(...)  → None  (background entry point)
"""
from __future__ import annotations

import asyncio
import logging
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from common.sqlalchemy_models.my_trials._agent.enum import (
    AgentJobStatus,
    AgentJobStepStage,
    AgentJobStepStatus,
    AgentJobType,
)
from common.sqlalchemy_models.my_trials._agent.generate import AgentJob, AgentJobStep
from common.sqlalchemy_models.my_trials._main.data_hub import MyTrialDataHub
from common.db.multi_db_session import get_multi_db_session

logger = logging.getLogger(__name__)


# ============================================================================
# Request form
# ============================================================================

class RunValidationPipelineForm(BaseModel):
    """Request form for the document validation pipeline."""
    deliverable_id: int = Field(..., description="Deliverable context for this validation")
    data_hub_ids: List[int] = Field(..., description="Data hub record IDs of documents to validate")
    user_intent: Optional[str] = Field(None, description="User's description of what to validate")
    job_id: Optional[int] = Field(None, description="Existing job ID to resume (None = start fresh)")
    connection_id: Optional[str] = Field("", description="WebSocket connection ID")
    user_id: int
    org_id: int


# ============================================================================
# DB helpers
# ============================================================================

async def _get_document_content(
    db: AsyncSession, data_hub_id: int
) -> tuple[str, str]:
    """Return (document_title, document_content) for a data hub record."""
    result = await db.execute(select(MyTrialDataHub).where(MyTrialDataHub.id == data_hub_id))
    record = result.scalar_one_or_none()
    if not record:
        raise ValueError(f"Data hub record {data_hub_id} not found")
    title = record.title or record.file_name or f"Document #{data_hub_id}"
    content = record.content or ""
    if not content:
        logger.warning("Data hub record %s has no extracted content", data_hub_id)
    return title, content


async def _init_or_resume_job(
    *,
    db: AsyncSession,
    deliverable_id: int,
    job_id: Optional[int],
) -> AgentJob:
    """Return the existing AgentJob (if job_id provided) or create a new PENDING one."""
    if job_id:
        result = await db.execute(select(AgentJob).where(AgentJob.id == job_id))
        job = result.scalar_one_or_none()
        if job:
            return job

    job = AgentJob(
        deliverable_id=deliverable_id,
        job_type=AgentJobType.VALIDATE_DOCUMENTS,
        status=AgentJobStatus.PENDING,
        started_at=datetime.now(timezone.utc),
    )
    db.add(job)
    await db.flush()
    return job


# ============================================================================
# Stage 1: Validation Planning
# ============================================================================

async def _run_planning_stage(
    *,
    job: AgentJob,
    trial_id: int,
    deliverable_id: int,
    documents: Dict[int, tuple[str, str]],
    user_intent: Optional[str],
    db: AsyncSession,
    kb_service,
    event_writer,
    connection_id: str,
    user_id: int,
    org_id: int,
    user_answers: Optional[Dict[str, Any]] = None,
):
    """Run the validation planner and return a ValidationPlan."""
    from _agents._runtime.validate.validation_planner import (
        ValidatorPlannerAgent,
        make_validation_planner_deps,
    )
    from my_trials.validate.validation_models import ValidationPlan

    await event_writer.emit(
        event_type="validation_stage_start",
        content="Validation planning started",
        stage="validation_planning",
    )

    # Create step row
    step = AgentJobStep(
        job_id=job.id,
        stage=AgentJobStepStage.VALIDATION_PLANNING,
        step_name="validation_planning",
        step_index=1,
        status=AgentJobStepStatus.IN_PROGRESS,
        started_at=datetime.now(timezone.utc),
        input_data={
            "data_hub_ids": list(documents.keys()),
            "document_count": len(documents),
        },
    )
    db.add(step)
    await db.commit()

    try:
        prompt = _build_planning_prompt(documents, user_intent, user_answers)

        deps = await make_validation_planner_deps(
            db_session=db,
            deliverable_id=deliverable_id,
            trial_id=trial_id,
            org_id=org_id,
            user_id=user_id,
            job_id=job.id,
            step_id=step.id,
            kb_service=kb_service,
            connection_id=connection_id,
            event_writer=event_writer,
        )

        planner = ValidatorPlannerAgent()
        plan, thinking_steps = await planner.run(deps, prompt)

        step.status = AgentJobStepStatus.COMPLETED
        step.thinking_steps = thinking_steps
        step.output_data = plan.model_dump()
        step.completed_at = datetime.now(timezone.utc)
        # Commit (not flush) so the step completion persists even if a
        # later pipeline stage fails and triggers a rollback.
        await db.commit()

    except Exception as exc:
        try:
            await db.rollback()
            step.status = AgentJobStepStatus.FAILED
            step.error_message = str(exc)
            step.completed_at = datetime.now(timezone.utc)
            await db.commit()
        except Exception as step_exc:
            logger.error("Failed to mark planning step as FAILED: %s", step_exc, exc_info=True)
        raise

    await event_writer.emit(
        event_type="validation_stage_complete",
        content=f"Planning complete — {len(plan.validation_tasks)} check(s) planned",
        stage="validation_planning",
        tasks_count=len(plan.validation_tasks),
        questions_count=len(plan.questions_for_user),
    )

    return plan


def _build_planning_prompt(
    documents: Dict[int, tuple[str, str]],
    user_intent: Optional[str],
    user_answers: Optional[Dict[str, Any]] = None,
) -> str:
    """Build the prompt for the validation planner."""
    doc_summaries = []
    for dh_id, (title, content) in documents.items():
        preview = content[:2000] if content else "(no content extracted)"
        doc_summaries.append(
            f"### Document: {title} (data_hub_id: {dh_id})\n"
            f"Content length: {len(content)} chars\n"
            f"Preview:\n{preview}\n"
        )

    docs_block = "\n".join(doc_summaries)

    intent_block = ""
    if user_intent:
        intent_block = f"\n## User Intent\n{user_intent}\n"

    answers_block = ""
    if user_answers:
        qa_lines = "\n".join(f"  Q{idx}: {answer}" for idx, answer in user_answers.items())
        answers_block = (
            f"\n\n## User-Provided Answers\n"
            f"The user has already answered the following questions raised during planning.\n"
            f"Use these answers to inform the ValidationPlan — do NOT repeat them as questions_for_user.\n"
            f"{qa_lines}"
        )

    return f"""Analyse the following documents and produce a ValidationPlan.

## Documents Provided
{docs_block}
{intent_block}{answers_block}

## Task
Based on the documents and the user's intent (if provided), produce a ValidationPlan with:
1. A list of validation_tasks — which checks to run, on which documents, in what order
2. Any critical questions_for_user — only if you genuinely cannot proceed without answers
3. An overall_approach summary
4. Any planning_notes

Use the data_hub_ids shown above as target_data_hub_ids in each task.
Default to proceeding — only raise questions if truly blocked.
"""


# ============================================================================
# Stage 2: Check Execution (parallel)
# ============================================================================

async def _run_check_execution_stage(
    *,
    job: AgentJob,
    trial_id: int,
    deliverable_id: int,
    plan,
    documents: Dict[int, tuple[str, str]],
    db: AsyncSession,
    event_writer,
    connection_id: str,
    user_id: int,
    org_id: int,
):
    """Run all planned validation checks in parallel, return list of ValidationCheckResult."""
    from _agents._runtime.validate.validation_check_agent import (
        ValidationCheckAgent,
        make_validation_check_deps,
    )
    from my_trials.validate.validation_models import ValidationCheckResult

    await event_writer.emit(
        event_type="validation_stage_start",
        content=f"Running {len(plan.validation_tasks)} validation check(s)",
        stage="check_execution",
        total_checks=len(plan.validation_tasks),
    )

    # Sort tasks by priority
    sorted_tasks = sorted(plan.validation_tasks, key=lambda t: t.priority)

    # Determine step_index offset from the max existing step for this job
    # to avoid collisions on resume (when earlier steps already exist).
    from sqlalchemy import func as sa_func
    max_step_result = await db.execute(
        select(sa_func.coalesce(sa_func.max(AgentJobStep.step_index), 0))
        .where(AgentJobStep.job_id == job.id)
    )
    step_index_offset = max_step_result.scalar() + 1

    async def _run_single_check(task, step_index: int) -> Optional[ValidationCheckResult]:
        """Run a single validation check and persist the step."""
        from common.db.multi_db_session import get_multi_db_session

        async with get_multi_db_session("portal") as check_db:
            step = AgentJobStep(
                job_id=job.id,
                stage=AgentJobStepStage.CHECK_EXECUTION,
                step_name=f"check_{task.check_type}",
                step_index=step_index,
                status=AgentJobStepStatus.IN_PROGRESS,
                started_at=datetime.now(timezone.utc),
                input_data={
                    "check_type": task.check_type,
                    "agent_type": task.agent_type,
                    "target_data_hub_ids": task.target_data_hub_ids,
                    "focus_sections": task.focus_sections,
                },
            )
            check_db.add(step)
            await check_db.commit()

            try:
                # Assemble document content for this check
                doc_contents = []
                for dh_id in task.target_data_hub_ids:
                    if dh_id in documents:
                        title, content = documents[dh_id]
                        doc_contents.append(f"## {title}\n\n{content}")
                    else:
                        doc_contents.append(f"## Document {dh_id}\n\n(content not available)")

                combined_content = "\n\n---\n\n".join(doc_contents)

                # Build check prompt
                focus_note = ""
                if task.focus_sections:
                    focus_note = f"\n\nFocus on these sections only: {', '.join(task.focus_sections)}"

                check_prompt = (
                    f"Perform a {task.check_type} validation check on the following document(s).\n\n"
                    f"Rationale for this check: {task.rationale}\n"
                    f"{focus_note}\n\n"
                    f"## Document Content\n\n{combined_content}"
                )

                # Build fresh KB service for this check's own session
                from my_trials._util.utils_knowledge_base import KnowledgeBaseService
                check_kb = KnowledgeBaseService(check_db, deliverable_id=deliverable_id)

                deps = await make_validation_check_deps(
                    db_session=check_db,
                    deliverable_id=deliverable_id,
                    trial_id=trial_id,
                    org_id=org_id,
                    user_id=user_id,
                    job_id=job.id,
                    step_id=step.id,
                    kb_service=check_kb,
                    connection_id=connection_id,
                    agent_type=task.agent_type,
                    event_writer=event_writer,
                    document_content=combined_content,
                )

                agent = ValidationCheckAgent(agent_type=task.agent_type)
                check_result, thinking_steps = await agent.run(deps, check_prompt)

                step.status = AgentJobStepStatus.COMPLETED
                step.thinking_steps = thinking_steps
                step.output_data = check_result.model_dump()
                step.completed_at = datetime.now(timezone.utc)
                await check_db.commit()

                await event_writer.emit(
                    event_type="validation_check_complete",
                    content=f"Check '{task.check_type}' complete — {len(check_result.findings)} finding(s)",
                    check_type=task.check_type,
                    findings_count=len(check_result.findings),
                )

                return check_result

            except Exception as exc:
                logger.error(
                    "Validation check %s failed: %s", task.check_type, exc, exc_info=True
                )
                try:
                    await check_db.rollback()
                    step.status = AgentJobStepStatus.FAILED
                    step.error_message = str(exc)
                    step.completed_at = datetime.now(timezone.utc)
                    await check_db.commit()
                except Exception as step_exc:
                    logger.error("Failed to mark check step as FAILED: %s", step_exc, exc_info=True)
                return None

    # Run all checks in parallel
    results = await asyncio.gather(
        *[
            _run_single_check(task, step_index_offset + idx)
            for idx, task in enumerate(sorted_tasks)
        ],
        return_exceptions=False,
    )

    await event_writer.emit(
        event_type="validation_stage_complete",
        content=f"All checks complete — {sum(1 for r in results if r is not None)} succeeded",
        stage="check_execution",
        completed_checks=sum(1 for r in results if r is not None),
    )

    return [r for r in results if r is not None]


# ============================================================================
# Stage 3: Synthesis
# ============================================================================

def _synthesize_report(
    check_results,
    documents: Dict[int, tuple[str, str]],
) -> dict:
    """Compile all check results into a ValidationReport dict."""
    from my_trials.validate.validation_models import ValidationReport, ValidationFinding

    # Collect all findings, deduplicate by content similarity
    all_findings: List[ValidationFinding] = []
    seen_fingerprints: set = set()

    for cr in check_results:
        for finding in cr.findings:
            # Simple dedup: finding text + section
            fingerprint = f"{finding.check_type}:{finding.section}:{finding.finding[:100]}"
            if fingerprint not in seen_fingerprints:
                seen_fingerprints.add(fingerprint)
                all_findings.append(finding)

    # Sort by severity
    severity_order = {"critical": 0, "major": 1, "minor": 2, "informational": 3}
    all_findings.sort(key=lambda f: severity_order.get(f.severity, 99))

    # Re-number findings sequentially
    severity_prefixes = {"critical": "C", "major": "M", "minor": "m", "informational": "I"}
    counters: Dict[str, int] = {}
    for finding in all_findings:
        prefix = severity_prefixes.get(finding.severity, "X")
        counters[prefix] = counters.get(prefix, 0) + 1
        finding.finding_id = f"{prefix}-{counters[prefix]}"

    # Count by severity
    severity_counts = Counter(f.severity for f in all_findings)

    # Determine overall assessment
    critical_count = severity_counts.get("critical", 0)
    major_count = severity_counts.get("major", 0)
    if critical_count > 0:
        overall = "Major gaps — not submission-ready"
    elif major_count > 3:
        overall = "Needs revision"
    elif major_count > 0:
        overall = "Needs revision"
    else:
        overall = "Ready for submission"

    doc_titles = [title for title, _ in documents.values()]

    report = ValidationReport(
        documents_validated=doc_titles,
        total_findings=len(all_findings),
        critical_count=critical_count,
        major_count=major_count,
        minor_count=severity_counts.get("minor", 0),
        informational_count=severity_counts.get("informational", 0),
        overall_assessment=overall,
        findings=all_findings,
        synthesis_notes=f"Validated {len(doc_titles)} document(s) across {len(check_results)} check(s). "
                        f"Deduplicated {sum(len(cr.findings) for cr in check_results) - len(all_findings)} "
                        f"overlapping finding(s).",
    )
    return report.model_dump()


# ============================================================================
# Main pipeline entry point
# ============================================================================

async def run_validation_pipeline(
    *,
    deliverable_id: int,
    data_hub_ids: List[int],
    user_intent: Optional[str] = None,
    job_id: Optional[int] = None,
    db: Optional[AsyncSession] = None,
    connection_id: str = "",
    user_id: int,
    org_id: int,
    conversation_id: Optional[int] = None,
) -> None:
    """
    Orchestrate the document validation pipeline.

    Stage 1 — Validation planning (ValidatorPlannerAgent)
    Stage 2 — Parallel check execution (ValidationCheckAgent × N)
    Stage 3 — Synthesis (compile findings into ValidationReport)

    The pipeline pauses at Stage 1 when the planner raises questions_for_user
    and no answers are stored yet. The PATCH route persists user answers and
    re-invokes this function with the same job_id to resume from Stage 2
    (the stored plan is reused, skipping Stage 1).
    """
    from my_trials._util.utils_knowledge_base import KnowledgeBaseService
    from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable

    job: Optional[AgentJob] = None
    _job_id: Optional[int] = None
    event_writer: Optional[PipelineEventWriter] = None

    try:
        # ── Stage 0: data fetch + job init (short session) ──────────────
        async with get_multi_db_session("portal") as db:
            del_result = await db.execute(
                select(MyTrialDeliverable).where(MyTrialDeliverable.id == deliverable_id)
            )
            deliverable = del_result.scalar_one_or_none()
            if not deliverable:
                raise ValueError(f"Deliverable {deliverable_id} not found")
            trial_id = int(deliverable.trial_id)

            documents: Dict[int, tuple[str, str]] = {}
            for dh_id in data_hub_ids:
                title, content = await _get_document_content(db, dh_id)
                documents[dh_id] = (title, content)

            job = await _init_or_resume_job(db=db, deliverable_id=deliverable_id, job_id=job_id)
            await db.commit()
            _job_id = job.id
            user_answers = (job.result or {}).get("user_answers")
            _job_plan = job.plan if isinstance(job.plan, dict) else {}

        from my_trials._util.pipeline_event_writer import PipelineEventWriter
        event_writer = PipelineEventWriter(
            org_id=org_id, user_id=user_id, job_id=_job_id,
            action="my_trials_deliverables_validate",
            conversation_id=conversation_id,
        )
        await event_writer.emit(
            event_type="validation_started",
            content=f"Validation pipeline started — {len(documents)} document(s)",
            deliverable_id=deliverable_id,
            document_count=len(documents),
        )

        # ── Stage 1: validation planning (short session) ────────────────
        from my_trials.validate.validation_models import ValidationPlan

        if user_answers and _job_plan:
            plan = ValidationPlan(**_job_plan)
            logger.info("Resuming job %d with stored plan (%d tasks)", _job_id, len(plan.validation_tasks))
        else:
            async with get_multi_db_session("portal") as db:
                job = await db.get(AgentJob, _job_id)
                job.status = AgentJobStatus.PLANNING
                job.current_stage = AgentJobStepStage.VALIDATION_PLANNING
                await db.commit()

                kb_service = KnowledgeBaseService(db, deliverable_id=deliverable_id)
                plan = await _run_planning_stage(
                    job=job,
                    trial_id=trial_id,
                    deliverable_id=deliverable_id,
                    documents=documents,
                    user_intent=user_intent,
                    db=db,
                    kb_service=kb_service,
                    event_writer=event_writer,
                    connection_id=connection_id,
                    user_id=user_id,
                    org_id=org_id,
                    user_answers=user_answers,
                )

                if plan.questions_for_user and not user_answers:
                    job.status = AgentJobStatus.AWAITING_USER
                    job.plan = plan.model_dump()
                    await db.commit()
                    await event_writer.emit(
                        event_type="awaiting_user",
                        content="Waiting for your input on validation questions",
                        questions=plan.questions_for_user,
                    )
                    return

        # ── Stage 2: check execution (short session for orchestration;
        #    each check opens its own session) ───────────────────────────
        async with get_multi_db_session("portal") as db:
            job = await db.get(AgentJob, _job_id)
            job.status = AgentJobStatus.IN_PROGRESS
            job.current_stage = AgentJobStepStage.CHECK_EXECUTION
            job.total_steps = len(plan.validation_tasks)
            await db.commit()

            check_results = await _run_check_execution_stage(
                job=job,
                trial_id=trial_id,
                deliverable_id=deliverable_id,
                plan=plan,
                documents=documents,
                db=db,
                event_writer=event_writer,
                connection_id=connection_id,
                user_id=user_id,
                org_id=org_id,
            )

        if not check_results:
            raise RuntimeError(
                "All validation checks failed — no results to synthesize. "
                "Check individual step errors for details."
            )

        # ── Stage 3: synthesis + done (short session) ───────────────────
        async with get_multi_db_session("portal") as db:
            job = await db.get(AgentJob, _job_id)
            job.status = AgentJobStatus.REVIEWING
            job.current_stage = AgentJobStepStage.SYNTHESIS
            await db.commit()

            from sqlalchemy import func as sa_func
            _max_result = await db.execute(
                select(sa_func.coalesce(sa_func.max(AgentJobStep.step_index), 0))
                .where(AgentJobStep.job_id == _job_id)
            )
            synthesis_step_index = _max_result.scalar() + 1

            synthesis_step = AgentJobStep(
                job_id=_job_id,
                stage=AgentJobStepStage.SYNTHESIS,
                step_name="synthesis",
                step_index=synthesis_step_index,
                status=AgentJobStepStatus.IN_PROGRESS,
                started_at=datetime.now(timezone.utc),
                input_data={"completed_checks": len(check_results)},
            )
            db.add(synthesis_step)
            await db.commit()

            report_data = _synthesize_report(check_results, documents)

            synthesis_step.status = AgentJobStepStatus.COMPLETED
            synthesis_step.output_data = {"total_findings": report_data.get("total_findings", 0)}
            synthesis_step.completed_at = datetime.now(timezone.utc)
            await db.commit()

            job.status = AgentJobStatus.COMPLETED
            job.completed_at = datetime.now(timezone.utc)
            job.completed_steps = len(check_results)
            job.result = {**(job.result or {}), "report": report_data}
            job.plan = plan.model_dump()
            await db.commit()

        await event_writer.emit(
            event_type="validation_complete",
            content=f"Validation complete — {report_data.get('total_findings', 0)} findings ({report_data.get('critical_count', 0)} critical)",
            deliverable_id=deliverable_id,
            total_findings=report_data.get("total_findings", 0),
            critical_count=report_data.get("critical_count", 0),
            major_count=report_data.get("major_count", 0),
            overall_assessment=report_data.get("overall_assessment", ""),
        )
        await event_writer.clear_buffer()

        if conversation_id:
            from my_trials._util.utils_conversation_summary import trigger_background_summarization
            trigger_background_summarization(deliverable_id, conversation_id, section_id=None)

    except Exception as exc:
        logger.error(
            "Validation pipeline failed for deliverable %s: %s",
            deliverable_id, exc, exc_info=True,
        )
        if _job_id is not None:
            try:
                async with get_multi_db_session("portal") as db:
                    job = await db.get(AgentJob, _job_id)
                    if job:
                        job.status = AgentJobStatus.FAILED
                        job.completed_at = datetime.now(timezone.utc)
                        job.result = {**(job.result or {}), "error": str(exc)}
                        await db.commit()
            except Exception as recovery_exc:
                logger.error(
                    "Failed to mark job %s as FAILED: %s",
                    _job_id, recovery_exc, exc_info=True,
                )
        try:
            if not event_writer:
                from my_trials._util.pipeline_event_writer import PipelineEventWriter
                event_writer = PipelineEventWriter(
                    org_id=org_id, user_id=user_id,
                    job_id=_job_id or 0,
                    action="my_trials_deliverables_validate",
                    conversation_id=conversation_id,
                )
            await event_writer.emit(
                event_type="validation_error",
                error=str(exc),
            )
            await event_writer.clear_buffer()
        except Exception:
            pass
        raise


