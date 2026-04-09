"""
Pipeline trigger tools for the generate_document_orchestrator.

These tools are registered directly on the orchestrator agent (not via DB
config) because they need access to user_id, org_id, and DB sessions that
the specialist tool pattern doesn't provide.

Each tool creates an AgentJob, spawns the pipeline as a background asyncio
task (with its own DB sessions), and returns a status message. The tools
are invocable from within the orchestrator's pydantic-ai run.
"""
import asyncio
import logging
from datetime import datetime, timezone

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

# Job statuses considered "active" — a job in these states is still running or paused.
_ACTIVE_STATUSES = {
    AgentJobStatus.PENDING,
    AgentJobStatus.PLANNING,
    AgentJobStatus.IN_PROGRESS,
    AgentJobStatus.REVIEWING,
    AgentJobStatus.AWAITING_USER,
}


def register_generate_tools(agent: Agent) -> None:
    """
    Register document-generation pipeline tools on an orchestrator agent.

    Called from create_orchestrator_with_config() when agent_type is
    'generate_document_orchestrator'.
    """
    from _agents._orchestrator import OrchestratorDeps

    @agent.tool
    async def trigger_new_document_generation(
        ctx: RunContext[OrchestratorDeps],
        data_hub_id: int,
    ) -> str:
        """
        Start a new document generation pipeline from a template.

        The user must have attached a template document from the Data Hub.
        Pass the data_hub_id of the template file. The pipeline will:
        1. Plan which sections to generate
        2. Generate each section in parallel
        3. Run cross-section consistency review
        4. Patch the template DOCX with generated content

        Returns a status message with the job_id. Use check_generation_status
        to monitor progress.
        """
        db = ctx.deps.db_session
        deliverable_id = ctx.deps.deliverable_id
        user_id = ctx.deps.user_id
        org_id = ctx.deps.org_id

        if not user_id or not org_id:
            return "Error: user_id and org_id are required to trigger generation."

        try:
            # Validate data hub record
            dh_result = await db.execute(
                select(MyTrialDataHub).where(MyTrialDataHub.id == data_hub_id)
            )
            dh_record = dh_result.scalar_one_or_none()
            if not dh_record:
                return f"Error: Data hub record {data_hub_id} not found."

            # Resolve trial_id from deliverable
            deliv_result = await db.execute(
                select(MyTrialDeliverable).where(MyTrialDeliverable.id == deliverable_id)
            )
            deliverable = deliv_result.scalar_one_or_none()
            if not deliverable:
                return f"Error: Deliverable {deliverable_id} not found."

            if dh_record.trial_id != deliverable.trial_id:
                return "Error: The selected file does not belong to this trial."

            template_s3_key: str = dh_record.s3_url

            # Cancel any active new-doc jobs for this deliverable
            active_result = await db.execute(
                select(AgentJob).where(
                    AgentJob.deliverable_id == deliverable_id,
                    AgentJob.job_type == AgentJobType.GENERATE_NEW_DOC,
                    AgentJob.status.in_(_ACTIVE_STATUSES),
                )
            )
            for active_job in active_result.scalars().all():
                active_job.status = AgentJobStatus.CANCELLED
                active_job.completed_at = datetime.now(timezone.utc)

            # Create the job (linked to this conversation for Redis event persistence)
            conversation_id = ctx.deps.conversation_id
            job = AgentJob(
                deliverable_id=deliverable_id,
                job_type=AgentJobType.GENERATE_NEW_DOC,
                status=AgentJobStatus.PENDING,
                conversation_id=conversation_id,
                result={"data_hub_id": data_hub_id, "template_s3_key": template_s3_key},
                started_at=datetime.now(timezone.utc),
            )
            db.add(job)
            await db.flush()
            job_id = job.id
            await db.commit()

            # Save job reference to scratchpad
            if ctx.deps.scratchpad:
                await ctx.deps.scratchpad.set(
                    'generation_job_id', job_id, written_by=ctx.deps.config.agent_type,
                )
                await ctx.deps.scratchpad.set(
                    'generation_job_type', 'new_document', written_by=ctx.deps.config.agent_type,
                )

            # Spawn pipeline as background task with its own DB sessions
            asyncio.create_task(_run_pipeline_bg(
                pipeline='new_doc',
                deliverable_id=deliverable_id,
                job_id=job_id,
                user_id=user_id,
                org_id=org_id,
                conversation_id=conversation_id,
            ))

            return (
                f"New document generation started (job #{job_id}). "
                f"The pipeline is now running in the background. "
                f"Use check_generation_status to monitor progress."
            )
        except Exception as exc:
            logger.error("trigger_new_document_generation failed: %s", exc, exc_info=True)
            return f"Error starting generation: {exc}"

    @agent.tool
    async def trigger_existing_document_update(
        ctx: RunContext[OrchestratorDeps],
        data_hub_id: int,
    ) -> str:
        """
        Start an existing document update pipeline.

        The user must have attached the existing document from the Data Hub.
        Pass the data_hub_id of the document to update. The pipeline will:
        1. Compare the document against approved section drafts
        2. Propose targeted replacements (always pauses for user confirmation)
        3. Apply confirmed replacements
        4. Run conflict detection and selective patching

        Returns a status message with the job_id. The pipeline will pause
        to ask the user to confirm/reject proposed replacements.
        """
        db = ctx.deps.db_session
        deliverable_id = ctx.deps.deliverable_id
        user_id = ctx.deps.user_id
        org_id = ctx.deps.org_id

        if not user_id or not org_id:
            return "Error: user_id and org_id are required to trigger generation."

        try:
            # Validate data hub record
            dh_result = await db.execute(
                select(MyTrialDataHub).where(MyTrialDataHub.id == data_hub_id)
            )
            dh_record = dh_result.scalar_one_or_none()
            if not dh_record:
                return f"Error: Data hub record {data_hub_id} not found."

            # Resolve trial_id from deliverable
            deliv_result = await db.execute(
                select(MyTrialDeliverable).where(MyTrialDeliverable.id == deliverable_id)
            )
            deliverable = deliv_result.scalar_one_or_none()
            if not deliverable:
                return f"Error: Deliverable {deliverable_id} not found."

            if dh_record.trial_id != deliverable.trial_id:
                return "Error: The selected file does not belong to this trial."

            uploaded_s3_key: str = dh_record.s3_url

            # Cancel any active existing-doc jobs for this deliverable
            active_result = await db.execute(
                select(AgentJob).where(
                    AgentJob.deliverable_id == deliverable_id,
                    AgentJob.job_type == AgentJobType.PATCH_EXISTING_DOC,
                    AgentJob.status.in_(_ACTIVE_STATUSES),
                )
            )
            for active_job in active_result.scalars().all():
                active_job.status = AgentJobStatus.CANCELLED
                active_job.completed_at = datetime.now(timezone.utc)

            # Create the job (linked to this conversation for Redis event persistence)
            conversation_id = ctx.deps.conversation_id
            job = AgentJob(
                deliverable_id=deliverable_id,
                job_type=AgentJobType.PATCH_EXISTING_DOC,
                status=AgentJobStatus.PENDING,
                conversation_id=conversation_id,
                result={"uploaded_s3_key": uploaded_s3_key, "data_hub_id": data_hub_id},
                started_at=datetime.now(timezone.utc),
            )
            db.add(job)
            await db.flush()
            job_id = job.id
            await db.commit()

            # Save job reference to scratchpad
            if ctx.deps.scratchpad:
                await ctx.deps.scratchpad.set(
                    'generation_job_id', job_id, written_by=ctx.deps.config.agent_type,
                )
                await ctx.deps.scratchpad.set(
                    'generation_job_type', 'existing_document', written_by=ctx.deps.config.agent_type,
                )

            # Spawn pipeline as background task with its own DB sessions
            asyncio.create_task(_run_pipeline_bg(
                pipeline='existing_doc',
                deliverable_id=deliverable_id,
                uploaded_s3_key=uploaded_s3_key,
                job_id=job_id,
                user_id=user_id,
                org_id=org_id,
                data_hub_id=data_hub_id,
                conversation_id=conversation_id,
            ))

            return (
                f"Existing document update started (job #{job_id}). "
                f"The pipeline will analyse your document and propose replacements. "
                f"It will pause to ask for your confirmation before making changes."
            )
        except Exception as exc:
            logger.error("trigger_existing_document_update failed: %s", exc, exc_info=True)
            return f"Error starting existing document update: {exc}"

    @agent.tool
    async def check_generation_status(
        ctx: RunContext[OrchestratorDeps],
        job_id: int,
    ) -> str:
        """
        Check the status of a document generation job.

        Returns the current status, stage, progress, and any questions
        that need user input. Also includes the download link if the
        job is complete.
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

            # Build a human-readable status report
            parts = [f"**Job #{job_id}** — Status: **{status.upper()}**"]

            if job.current_stage:
                parts.append(f"Current stage: {job.current_stage.value}")

            # Step summary
            completed_steps = sum(1 for s in steps if s.status == AgentJobStepStatus.COMPLETED)
            total_steps = len(steps)
            if total_steps > 0:
                parts.append(f"Progress: {completed_steps}/{total_steps} steps completed")

            # Status-specific details
            if job.status == AgentJobStatus.AWAITING_USER:
                if job.job_type == AgentJobType.GENERATE_NEW_DOC:
                    # New-doc: questions_for_user is in plan
                    questions = plan.get("questions_for_user", [])
                    if questions:
                        parts.append("\n**Questions requiring your input:**")
                        for i, q in enumerate(questions):
                            parts.append(f"  {i + 1}. {q}")
                        parts.append(
                            "\nPlease answer these questions so I can resume the pipeline. "
                            "Provide answers as a numbered list matching the questions above."
                        )

                elif job.job_type == AgentJobType.PATCH_EXISTING_DOC:
                    # Existing-doc: proposed_replacements is in plan
                    replacements = plan.get("proposed_replacements", [])
                    if replacements:
                        parts.append("\n**Proposed section replacements requiring your confirmation:**")
                        for r in replacements:
                            section_type = r.get("section_type", "unknown")
                            action = r.get("proposed_action", "replace")
                            reason = r.get("diff_reason", "")
                            severity = r.get("conflict_severity", "none")
                            parts.append(
                                f"  - **{section_type}** — Action: {action}, "
                                f"Severity: {severity}"
                            )
                            if reason:
                                parts.append(f"    Reason: {reason}")
                        parts.append(
                            "\nFor each section, tell me whether to **confirm** (replace) or "
                            "**reject** (keep existing). The answers must be keyed by section_type "
                            f"(e.g. {{\"{replacements[0].get('section_type', 'section_name')}\": \"confirm\"}})."
                        )
                    else:
                        # Fallback: show questions_for_user if present
                        questions = plan.get("questions_for_user", [])
                        if questions:
                            parts.append("\n**Questions requiring your input:**")
                            for i, q in enumerate(questions):
                                parts.append(f"  {i + 1}. {q}")

            elif job.status == AgentJobStatus.COMPLETED:
                output_s3_key = job_result.get("output_s3_key")
                if output_s3_key:
                    from common.utils.config_settings import get_settings
                    settings = get_settings()
                    file_url = settings.s3_key_to_medialibrary_url(output_s3_key)
                    parts.append(f"\nDocument is ready for download: {file_url}")
                else:
                    parts.append("\nGeneration completed (no output file — likely no replacements were confirmed).")

            elif job.status == AgentJobStatus.FAILED:
                error = job_result.get("error", "Unknown error")
                parts.append(f"\nError: {error}")

            # List step details for completed/failed steps
            for step in steps:
                step_status = step.status.value if step.status else "unknown"
                uncertain = (step.output_data or {}).get("uncertain_fields", [])
                step_desc = f"  - {step.step_name}: {step_status}"
                if uncertain:
                    step_desc += f" (uncertain: {', '.join(uncertain)})"
                if step.error_message:
                    step_desc += f" — {step.error_message[:100]}"
                parts.append(step_desc)

            return "\n".join(parts)
        except Exception as exc:
            logger.error("check_generation_status failed: %s", exc, exc_info=True)
            return f"Error checking status: {exc}"

    @agent.tool
    async def submit_generation_answers(
        ctx: RunContext[OrchestratorDeps],
        job_id: int,
        answers: dict,
    ) -> str:
        """
        Submit user answers to a generation job that is paused in AWAITING_USER status.

        For new-doc jobs: answers should be keyed by string index ("0", "1", ...)
        with free-text answer values.

        For existing-doc jobs: answers should be keyed by section_type
        (e.g. "full_protocol_objectives_endpoints") with values "confirm" or "reject".
        The section_type keys come from the proposed_replacements in the plan —
        use check_generation_status to see them.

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

            # Capture values from job BEFORE any commit — avoids stale
            # reads if expire_on_commit is True.
            deliverable_id = job.deliverable_id
            conversation_id = job.conversation_id
            uploaded_s3_key = (job.result or {}).get("uploaded_s3_key", "")
            data_hub_id_val = (job.result or {}).get("data_hub_id")

            # For both job types, mark IN_PROGRESS immediately so
            # check_generation_status shows the transition right away.
            #
            # For new-doc: resume_with_answers will re-write user_answers +
            #   status in its own session, but the status is already correct.
            # For existing-doc: the pipeline reads user_answers from job.result
            #   on resume, so we write answers here.
            if job.job_type == AgentJobType.GENERATE_NEW_DOC:
                job.status = AgentJobStatus.IN_PROGRESS
                await db.commit()

                asyncio.create_task(_run_pipeline_bg(
                    job_id=job_id,
                    user_id=user_id,
                    org_id=org_id,
                    pipeline='resume_new_doc',
                    answers=answers,
                    conversation_id=conversation_id,
                ))

            elif job.job_type == AgentJobType.PATCH_EXISTING_DOC:
                job.result = {**(job.result or {}), "user_answers": answers}
                job.status = AgentJobStatus.IN_PROGRESS
                await db.commit()

                asyncio.create_task(_run_pipeline_bg(
                    job_id=job_id,
                    deliverable_id=deliverable_id,
                    uploaded_s3_key=uploaded_s3_key,
                    user_id=user_id,
                    org_id=org_id,
                    data_hub_id=data_hub_id_val,
                    pipeline='existing_doc',
                    conversation_id=conversation_id,
                ))
            else:
                return f"Unknown job type: {job.job_type}"

            return (
                f"Answers submitted for job #{job_id}. "
                f"The pipeline is resuming. Use check_generation_status to monitor progress."
            )
        except Exception as exc:
            logger.error("submit_generation_answers failed: %s", exc, exc_info=True)
            return f"Error submitting answers: {exc}"

    logger.info("Registered 4 generate orchestrator tools")


# ============================================================================
# Background task dispatcher (each invocation opens its own DB sessions)
# ============================================================================

async def _run_pipeline_bg(
    *,
    pipeline: str,
    job_id: int,
    user_id: int,
    org_id: int,
    deliverable_id: int = 0,
    uploaded_s3_key: str = "",
    data_hub_id: int | None = None,
    answers: dict | None = None,
    conversation_id: int | None = None,
) -> None:
    """
    Unified background task for all generation pipelines.

    ``pipeline`` selects the entry point:
      - ``"new_doc"``: fresh new-document generation
      - ``"existing_doc"``: fresh or resumed existing-document update
      - ``"resume_new_doc"``: resume a paused new-doc job with user answers

    ``conversation_id`` is threaded through to the pipeline handler so it
    can instantiate a ``PipelineEventWriter`` that dual-writes events to
    the Redis conversation cache (for browser-refresh persistence).
    """
    try:
        async with get_multi_db_session("website") as db_m, get_multi_db_session("portal") as db_t:
            if pipeline == "new_doc":
                from my_trials.generate.new_doc.handler_doc_generate import run_new_doc_pipeline
                await run_new_doc_pipeline(
                    deliverable_id=deliverable_id,
                    job_id=job_id,
                    db_m=db_m,
                    db_t=db_t,
                    connection_id="",
                    user_id=user_id,
                    org_id=org_id,
                    conversation_id=conversation_id,
                )

            elif pipeline == "existing_doc":
                from my_trials.generate.existing_doc.handler_existing_doc_generate import run_existing_doc_pipeline
                await run_existing_doc_pipeline(
                    deliverable_id=deliverable_id,
                    uploaded_s3_key=uploaded_s3_key,
                    job_id=job_id,
                    db_m=db_m,
                    db_t=db_t,
                    connection_id="",
                    user_id=user_id,
                    org_id=org_id,
                    data_hub_id=data_hub_id,
                    conversation_id=conversation_id,
                )

            elif pipeline == "resume_new_doc":
                from my_trials.generate.new_doc.handler_doc_generate import resume_with_answers
                await resume_with_answers(
                    job_id=job_id,
                    answers=answers or {},
                    db_m=db_m,
                    db_t=db_t,
                    user_id=user_id,
                    org_id=org_id,
                    connection_id="",
                    conversation_id=conversation_id,
                )

            else:
                logger.error("_run_pipeline_bg: unknown pipeline %r for job %d", pipeline, job_id)

    except Exception as exc:
        logger.error("_run_pipeline_bg(%s) failed for job %d: %s", pipeline, job_id, exc, exc_info=True)
