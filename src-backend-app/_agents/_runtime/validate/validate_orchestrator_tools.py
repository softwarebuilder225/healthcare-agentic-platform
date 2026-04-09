"""
Pipeline trigger tools for the validator_orchestrator.

Mirrors generate_orchestrator_tools.py — three tools that let the
validator orchestrator create validation jobs, check their status,
and submit user answers, all from within the chat conversation.

Each tool creates/reads an AgentJob and (for trigger/resume) spawns
the pipeline as a background asyncio task with its own short-lived
DB sessions.
"""
import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

from pydantic_ai import Agent, RunContext
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from common.sqlalchemy_models.my_trials._agent.enum import (
    AgentJobStatus,
    AgentJobStepStatus,
    AgentJobType,
)
from common.sqlalchemy_models.my_trials._agent.generate import AgentJob
from common.sqlalchemy_models.my_trials._main.data_hub import MyTrialDataHub
from common.sqlalchemy_models.my_trials._main.my_trial import MyTrialDeliverable
from common.db.multi_db_session import get_multi_db_session

logger = logging.getLogger(__name__)

_ACTIVE_STATUSES = {
    AgentJobStatus.PENDING,
    AgentJobStatus.PLANNING,
    AgentJobStatus.IN_PROGRESS,
    AgentJobStatus.REVIEWING,
    AgentJobStatus.AWAITING_USER,
}


def register_validate_tools(agent: Agent) -> None:
    """
    Register document-validation pipeline tools on the validator orchestrator.

    Called from create_orchestrator_with_config() when agent_type is
    'validator_orchestrator'.
    """
    from _agents._orchestrator import OrchestratorDeps

    @agent.tool
    async def trigger_validation(
        ctx: RunContext[OrchestratorDeps],
        data_hub_ids: list[int],
        user_intent: str = "",
    ) -> str:
        """
        Start a document validation pipeline.

        The user must have attached documents from the Data Hub.
        Pass the data_hub_ids of the documents to validate and an optional
        user_intent describing what to focus on.

        The pipeline will:
        1. Plan which validation checks to run
        2. Execute checks in parallel (structural, content, regulatory, consistency)
        3. Synthesise a findings report

        Returns a status message with the job_id.
        """
        db = ctx.deps.db_session
        deliverable_id = ctx.deps.deliverable_id
        user_id = ctx.deps.user_id
        org_id = ctx.deps.org_id

        if not user_id or not org_id:
            return "Error: user_id and org_id are required to trigger validation."

        try:
            # Validate data hub records
            deliv_result = await db.execute(
                select(MyTrialDeliverable).where(MyTrialDeliverable.id == deliverable_id)
            )
            deliverable = deliv_result.scalar_one_or_none()
            if not deliverable:
                return f"Error: Deliverable {deliverable_id} not found."

            for dh_id in data_hub_ids:
                dh_result = await db.execute(
                    select(MyTrialDataHub).where(MyTrialDataHub.id == dh_id)
                )
                dh_record = dh_result.scalar_one_or_none()
                if not dh_record:
                    return f"Error: Data hub record {dh_id} not found."
                if dh_record.trial_id != deliverable.trial_id:
                    return f"Error: Data hub record {dh_id} does not belong to this trial."

            # Cancel any active validation jobs
            active_result = await db.execute(
                select(AgentJob).where(
                    AgentJob.deliverable_id == deliverable_id,
                    AgentJob.job_type == AgentJobType.VALIDATE_DOCUMENTS,
                    AgentJob.status.in_(_ACTIVE_STATUSES),
                )
            )
            for active_job in active_result.scalars().all():
                active_job.status = AgentJobStatus.CANCELLED
                active_job.completed_at = datetime.now(timezone.utc)

            # Create the job
            conversation_id = ctx.deps.conversation_id
            job = AgentJob(
                deliverable_id=deliverable_id,
                job_type=AgentJobType.VALIDATE_DOCUMENTS,
                status=AgentJobStatus.PENDING,
                conversation_id=conversation_id,
                result={
                    "data_hub_ids": data_hub_ids,
                    "user_intent": user_intent or None,
                },
                started_at=datetime.now(timezone.utc),
            )
            db.add(job)
            await db.flush()
            job_id = job.id
            await db.commit()

            # Save job reference to scratchpad
            if ctx.deps.scratchpad:
                await ctx.deps.scratchpad.set(
                    'validation_job_id', job_id, written_by=ctx.deps.config.agent_type,
                )

            # Spawn pipeline as background task
            asyncio.create_task(_run_validation_bg(
                deliverable_id=deliverable_id,
                data_hub_ids=data_hub_ids,
                user_intent=user_intent or None,
                job_id=job_id,
                user_id=user_id,
                org_id=org_id,
                conversation_id=conversation_id,
            ))

            return (
                f"Document validation started (job #{job_id}). "
                f"Validating {len(data_hub_ids)} document(s). "
                f"Use check_validation_status to monitor progress."
            )
        except Exception as exc:
            logger.error("trigger_validation failed: %s", exc, exc_info=True)
            return f"Error starting validation: {exc}"

    @agent.tool
    async def check_validation_status(
        ctx: RunContext[OrchestratorDeps],
        job_id: int,
    ) -> str:
        """
        Check the status of a document validation job.

        Returns the current status, progress, findings summary if complete,
        and any questions that need user input.
        """
        db = ctx.deps.db_session

        try:
            result = await db.execute(
                select(AgentJob)
                .options(selectinload(AgentJob.steps))
                .where(AgentJob.id == job_id)
            )
            job = result.scalar_one_or_none()
            if not job:
                return f"Error: Job {job_id} not found."

            status = job.status.value if job.status else "unknown"
            job_result = job.result or {}
            plan = job.plan or {}
            steps = sorted(job.steps or [], key=lambda s: s.step_index)

            parts = [f"**Validation Job #{job_id}** — Status: **{status.upper()}**"]

            if job.current_stage:
                parts.append(f"Current stage: {job.current_stage.value}")

            completed_steps = sum(1 for s in steps if s.status == AgentJobStepStatus.COMPLETED)
            total_steps = len(steps)
            if total_steps > 0:
                parts.append(f"Progress: {completed_steps}/{total_steps} steps completed")

            if job.status == AgentJobStatus.AWAITING_USER:
                questions = plan.get("questions_for_user", [])
                if questions:
                    parts.append("\n**Questions requiring your input:**")
                    for i, q in enumerate(questions):
                        parts.append(f"  {i + 1}. {q}")
                    parts.append(
                        "\nPlease answer these questions so I can resume the validation."
                    )

            elif job.status == AgentJobStatus.COMPLETED:
                # Show findings summary
                total = job_result.get("total_findings", 0)
                critical = job_result.get("critical_count", 0)
                major = job_result.get("major_count", 0)
                minor = job_result.get("minor_count", 0)
                info = job_result.get("informational_count", 0)
                assessment = job_result.get("overall_assessment", "")
                parts.append(f"\n**Findings:** {total} total — {critical} Critical, {major} Major, {minor} Minor, {info} Informational")
                if assessment:
                    parts.append(f"**Assessment:** {assessment}")

            elif job.status == AgentJobStatus.FAILED:
                error = job_result.get("error", "Unknown error")
                parts.append(f"\nError: {error}")

            for step in steps:
                step_status = step.status.value if step.status else "unknown"
                step_desc = f"  - {step.step_name}: {step_status}"
                if step.error_message:
                    step_desc += f" — {step.error_message[:100]}"
                parts.append(step_desc)

            return "\n".join(parts)
        except Exception as exc:
            logger.error("check_validation_status failed: %s", exc, exc_info=True)
            return f"Error checking status: {exc}"

    @agent.tool
    async def submit_validation_answers(
        ctx: RunContext[OrchestratorDeps],
        job_id: int,
        answers: dict,
    ) -> str:
        """
        Submit user answers to a validation job paused in AWAITING_USER status.

        Answers should be keyed by string index ("0", "1", ...) with
        free-text answer values matching the questions from the plan.

        The pipeline will resume automatically after answers are submitted.
        """
        user_id = ctx.deps.user_id
        org_id = ctx.deps.org_id

        if not user_id or not org_id:
            return "Error: user_id and org_id are required."

        try:
            db = ctx.deps.db_session
            result = await db.execute(
                select(AgentJob).where(AgentJob.id == job_id)
            )
            job = result.scalar_one_or_none()
            if not job:
                return f"Error: Job {job_id} not found."

            if job.status != AgentJobStatus.AWAITING_USER:
                return f"Job {job_id} is not waiting for input (current status: {job.status.value})."

            # Capture values before commit
            deliverable_id = job.deliverable_id
            conversation_id = job.conversation_id
            data_hub_ids = (job.result or {}).get("data_hub_ids", [])
            user_intent = (job.result or {}).get("user_intent")

            # Persist answers and update status
            job.result = {**(job.result or {}), "user_answers": answers}
            job.status = AgentJobStatus.IN_PROGRESS
            await db.commit()

            # Resume pipeline
            asyncio.create_task(_run_validation_bg(
                deliverable_id=deliverable_id,
                data_hub_ids=data_hub_ids,
                user_intent=user_intent,
                job_id=job_id,
                user_id=user_id,
                org_id=org_id,
                conversation_id=conversation_id,
            ))

            return (
                f"Answers submitted for validation job #{job_id}. "
                f"The pipeline is resuming. Use check_validation_status to monitor progress."
            )
        except Exception as exc:
            logger.error("submit_validation_answers failed: %s", exc, exc_info=True)
            return f"Error submitting answers: {exc}"

    logger.info("Registered 3 validate orchestrator tools")


# ============================================================================
# Background task (opens its own short-lived DB session)
# ============================================================================

async def _run_validation_bg(
    *,
    deliverable_id: int,
    data_hub_ids: list[int],
    user_intent: str | None,
    job_id: int,
    user_id: int,
    org_id: int,
    conversation_id: int | None = None,
) -> None:
    """Background task: opens a fresh DB session and runs the validation pipeline."""
    from my_trials.validate.handler_validate import run_validation_pipeline
    try:
        async with get_multi_db_session("portal") as db:
            await run_validation_pipeline(
                deliverable_id=deliverable_id,
                data_hub_ids=data_hub_ids,
                user_intent=user_intent,
                job_id=job_id,
                db=db,
                connection_id="",
                user_id=user_id,
                org_id=org_id,
                conversation_id=conversation_id,
            )
    except Exception as exc:
        logger.error("_run_validation_bg failed for job %d: %s", job_id, exc, exc_info=True)
