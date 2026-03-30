"""
WebSocket handler for document generation actions.

Actions handled:
  my_trials_deliverables_generate_doc          — start / resume new-doc pipeline
  my_trials_deliverables_generate_existing_doc — start / resume existing-doc pipeline
  my_trials_deliverables_generate_answer       — submit user answers to a paused job

Each handler receives a fully-validated Form (Pydantic) and two async DB sessions,
then dispatches to the orchestrator in a FastAPI BackgroundTask-equivalent pattern:
the call is *awaited directly* so callers can fire it with asyncio.create_task().
"""
import logging
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import contains_eager

from common.sqlalchemy_models.my_trials._agent.generate import AgentJob, AgentJobStep
from common.sqlalchemy_models.my_trials._agent.enum import (
    AgentJobStatus, AgentJobType, AgentJobStepStage, AgentJobStepStatus,
)
from common.utils.config_settings import get_settings
from common.utils.utils_websocket import websocket_manager, Message
from my_trials.generate.new_doc.handler_doc_generate import resume_with_answers
from my_trials.generate.existing_doc.handler_existing_doc_generate import run_existing_doc_pipeline

logger = logging.getLogger(__name__)


# ============================================================================
# FORM MODELS
# ============================================================================

class GenerateNewDocForm(BaseModel):
    action: str
    deliverable_id: int = Field(..., description="Target deliverable")
    job_id: int = Field(..., description="Job ID to replay")

    model_config = ConfigDict(extra="ignore")


class GenerateExistingDocForm(BaseModel):
    action: str
    deliverable_id: int = Field(..., description="Target deliverable")
    job_id: int = Field(..., description="Job ID to replay")

    model_config = ConfigDict(extra="ignore")


class GenerateAnswerForm(BaseModel):
    action: str
    job_id: int = Field(..., description="Job ID to answer")
    answers: dict = Field(..., description="User answers keyed by question index or section_type")

    model_config = ConfigDict(extra="ignore")


class GenerateExistingDocAnswerForm(BaseModel):
    action: str
    job_id: int = Field(..., description="Existing-doc job ID to answer")
    answers: dict = Field(..., description="User answers keyed by section_type: 'confirm' or 'reject'")

    model_config = ConfigDict(extra="ignore")


# ============================================================================
# HANDLERS
# ============================================================================

async def handler_generate_new_doc(
    form: GenerateNewDocForm,
    db_m,
    db_t,
    connection_id: str,
    user_id: int,
    org_id: Optional[int],
):
    """
    Replay past pipeline events to reconnecting clients.

    The pipeline is always started via the REST API (POST /new/start/...).
    This handler exists solely for state restoration: when the frontend
    reconnects after a page refresh it sends this action to catch up on
    events it missed.  We read the current job + steps from the DB, build
    the full ordered message list, then send all messages sequentially to
    guarantee delivery order.
    """
    try:
        settings = get_settings()

        result = await db_t.execute(
            select(AgentJob)
            .outerjoin(AgentJobStep, AgentJobStep.job_id == AgentJob.id)
            .options(contains_eager(AgentJob.steps))
            .where(
                AgentJob.id == form.job_id,
                AgentJob.deliverable_id == form.deliverable_id,
                AgentJob.job_type == AgentJobType.GENERATE_NEW_DOC,
            )
        )
        job: Optional[AgentJob] = result.unique().scalar_one_or_none()

        if not job:
            logger.warning(
                "handler_generate_new_doc: job %s not found for deliverable %s",
                form.job_id, form.deliverable_id,
            )
            await websocket_manager.send_to_user(org_id=org_id, user_id=user_id, message=Message(
                type="error",
                action="my_trials_deliverables_generate_doc",
                message=f"Job {form.job_id} not found.",
            ).to_dict())
            return

        action = "my_trials_deliverables_generate_doc"
        plan = job.plan or {}
        job_result = job.result or {}
        steps_sorted = sorted(job.steps or [], key=lambda s: s.step_index)

        # Build the full ordered message list from DB state
        messages: list[dict] = []

        messages.append(Message(
            type="generation_started", action=action,
            job_id=job.id, deliverable_id=form.deliverable_id,
        ).to_dict())

        planning_step = next(
            (s for s in steps_sorted if s.stage == AgentJobStepStage.PLANNING), None
        )
        if planning_step:
            messages.append(Message(
                type="generation_stage_start", action=action,
                job_id=job.id, stage="planning",
            ).to_dict())
            messages.append(Message(
                type="generation_job_status", action=action,
                job_id=job.id, status="planning", stage="planning", progress_pct=5,
            ).to_dict())
            if planning_step.status in (AgentJobStepStatus.COMPLETED, AgentJobStepStatus.FAILED):
                step_out = planning_step.output_data or {}
                # On failure, step_out is empty and plan may also be empty; default to 0.0, not 1.0
                overall_confidence = step_out.get(
                    "overall_confidence",
                    plan.get("overall_confidence", 0.0 if planning_step.status == AgentJobStepStatus.FAILED else 1.0),
                )
                messages.append(Message(
                    type="generation_job_status", action=action,
                    job_id=job.id, status="planning_complete", stage="planning", progress_pct=15,
                ).to_dict())
                messages.append(Message(
                    type="generation_stage_complete", action=action,
                    job_id=job.id, stage="planning",
                    questions_count=len(plan.get("questions_for_user", [])),
                    overall_confidence=overall_confidence,
                ).to_dict())

        for step in (s for s in steps_sorted if s.stage == AgentJobStepStage.SECTION_GENERATE):
            section_name = (step.input_data or {}).get("section_name", step.step_name)
            messages.append(Message(
                type="generation_stage_start", action=action,
                job_id=job.id, stage="section_generation", section_name=section_name,
            ).to_dict())
            if step.status == AgentJobStepStatus.COMPLETED:
                step_out = step.output_data or {}
                messages.append(Message(
                    type="generation_stage_complete", action=action,
                    job_id=job.id, stage="section_generation", section_name=section_name,
                    uncertain_fields=step_out.get("uncertain_fields", []),
                    confidence=(step.input_data or {}).get("estimated_confidence", 1.0),
                ).to_dict())
            elif step.status == AgentJobStepStatus.FAILED:
                messages.append(Message(
                    type="generation_stage_complete", action=action,
                    job_id=job.id, stage="section_generation", section_name=section_name,
                    uncertain_fields=["subsections"], confidence=0.0,
                    error=(step.error_message or "")[:200],
                ).to_dict())
            elif step.status == AgentJobStepStatus.IN_PROGRESS:
                # Pipeline crashed mid-section; close the stage so the frontend doesn't spin forever
                messages.append(Message(
                    type="generation_stage_complete", action=action,
                    job_id=job.id, stage="section_generation", section_name=section_name,
                    uncertain_fields=["subsections"], confidence=0.0,
                    error="Section generation did not complete.",
                ).to_dict())

        review_step = next(
            (s for s in steps_sorted if s.stage == AgentJobStepStage.CONSISTENCY_REVIEW), None
        )
        if review_step:
            messages.append(Message(
                type="generation_stage_start", action=action,
                job_id=job.id, stage="consistency_review",
            ).to_dict())
            if review_step.status == AgentJobStepStatus.COMPLETED:
                review_out = review_step.output_data or {}
                issues = review_out.get("issues", [])
                messages.append(Message(
                    type="generation_stage_complete", action=action,
                    job_id=job.id, stage="consistency_review",
                    issues_count=len(issues),
                    has_errors=any(i.get("severity") == "error" for i in issues),
                ).to_dict())
            elif review_step.status in (AgentJobStepStatus.FAILED, AgentJobStepStatus.IN_PROGRESS):
                messages.append(Message(
                    type="generation_stage_complete", action=action,
                    job_id=job.id, stage="consistency_review",
                    issues_count=0, has_errors=True,
                    error=(review_step.error_message or "Consistency review did not complete.")[:200],
                ).to_dict())

        if job.status == AgentJobStatus.AWAITING_USER:
            messages.append(Message(
                type="awaiting_user", action=action,
                job_id=job.id, questions=plan.get("questions_for_user", []),
            ).to_dict())
        elif job.status == AgentJobStatus.COMPLETED:
            output_s3_key = job_result.get("output_s3_key")
            messages.append(Message(
                type="generation_complete", action=action,
                job_id=job.id, deliverable_id=form.deliverable_id,
                s3_key=output_s3_key,
                file_path=settings.s3_key_to_medialibrary_url(output_s3_key) if output_s3_key else None,
            ).to_dict())
        elif job.status == AgentJobStatus.FAILED:
            messages.append(Message(
                type="generation_error", action=action,
                job_id=job.id, error=job_result.get("error", "Unknown error"),
            ).to_dict())
        # PENDING / PLANNING / IN_PROGRESS / REVIEWING: pipeline is still running.
        # No terminal message — the live pipeline will push subsequent events itself.

        # Send messages sequentially to guarantee delivery order
        for msg in messages:
            await websocket_manager.send_to_user(org_id=org_id, user_id=user_id, message=msg)

        logger.info(
            "handler_generate_new_doc: replayed %d messages for job %s (status=%s) to user %s",
            len(messages), job.id, job.status.value, user_id,
        )

    except Exception as e:
        logger.error(f"generate_new_doc replay error: {e}", exc_info=True)


async def handler_generate_existing_doc(
    form: GenerateExistingDocForm,
    db_m,
    db_t,
    connection_id: str,
    user_id: int,
    org_id: Optional[int],
):
    """
    Replay past pipeline events to reconnecting clients.

    The pipeline is always started via the REST API (POST /existing/start/...).
    This handler exists solely for state restoration: when the frontend
    reconnects after a page refresh it sends this action to catch up on
    events it missed.
    """
    try:
        settings = get_settings()
        action = "my_trials_deliverables_generate_existing_doc"

        result = await db_t.execute(
            select(AgentJob)
            .outerjoin(AgentJobStep, AgentJobStep.job_id == AgentJob.id)
            .options(contains_eager(AgentJob.steps))
            .where(
                AgentJob.id == form.job_id,
                AgentJob.deliverable_id == form.deliverable_id,
                AgentJob.job_type == AgentJobType.PATCH_EXISTING_DOC,
            )
        )
        job: Optional[AgentJob] = result.unique().scalar_one_or_none()

        if not job:
            logger.warning(
                "handler_generate_existing_doc: job %s not found for deliverable %s",
                form.job_id, form.deliverable_id,
            )
            await websocket_manager.send_to_user(org_id=org_id, user_id=user_id, message=Message(
                type="error",
                action=action,
                message=f"Job {form.job_id} not found.",
            ).to_dict())
            return

        job_result = job.result or {}
        plan = job.plan or {}
        steps_sorted = sorted(job.steps or [], key=lambda s: s.step_index)

        messages: list[dict] = []

        messages.append(Message(
            type="generation_started", action=action,
            job_id=job.id, deliverable_id=form.deliverable_id,
        ).to_dict())
        messages.append(Message(
            type="generation_job_status", action=action,
            job_id=job.id, status=job.status.value,
            stage="initialising", progress_pct=0, can_resume=True,
        ).to_dict())

        # Planning step completed → replay the proposed replacements question
        planning_step = next(
            (s for s in steps_sorted if s.stage == AgentJobStepStage.PLANNING), None
        )
        if planning_step and planning_step.status in (AgentJobStepStatus.COMPLETED, AgentJobStepStatus.FAILED):
            messages.append(Message(
                type="generation_question", action=action,
                job_id=job.id, questions=plan.get("questions_for_user", []),
            ).to_dict())

        # Template patching step
        patch_step = next(
            (s for s in steps_sorted if s.stage == AgentJobStepStage.TEMPLATE_PATCH), None
        )
        if patch_step:
            messages.append(Message(
                type="generation_stage_start", action=action,
                job_id=job.id, stage="template_patching",
            ).to_dict())
            if patch_step.status == AgentJobStepStatus.COMPLETED:
                output_s3_key = job_result.get("output_s3_key")
                messages.append(Message(
                    type="generation_complete", action=action,
                    job_id=job.id,
                    s3_key=output_s3_key,
                    file_path=settings.s3_key_to_medialibrary_url(output_s3_key) if output_s3_key else None,
                ).to_dict())
            elif patch_step.status in (AgentJobStepStatus.FAILED, AgentJobStepStatus.IN_PROGRESS):
                # IN_PROGRESS means the pipeline crashed mid-patch
                messages.append(Message(
                    type="generation_error", action=action,
                    job_id=job.id,
                    error=(patch_step.error_message or "Template patching did not complete.")[:200],
                ).to_dict())
        else:
            # No patch step yet — handle terminal job states
            if job.status == AgentJobStatus.COMPLETED:
                # Completed with no replacements confirmed
                output_s3_key = job_result.get("output_s3_key")
                messages.append(Message(
                    type="generation_complete", action=action,
                    job_id=job.id,
                    s3_key=output_s3_key,
                    file_path=settings.s3_key_to_medialibrary_url(output_s3_key) if output_s3_key else None,
                ).to_dict())
            elif job.status == AgentJobStatus.FAILED:
                messages.append(Message(
                    type="generation_error", action=action,
                    job_id=job.id, error=job_result.get("error", "Unknown error"),
                ).to_dict())
            # PENDING / PLANNING / AWAITING_USER / IN_PROGRESS: pipeline is still
            # running or waiting for user input. generation_question was already
            # appended above for AWAITING_USER (planning step completed).
            # No additional terminal message needed.

        for msg in messages:
            await websocket_manager.send_to_user(org_id=org_id, user_id=user_id, message=msg)

        logger.info(
            "handler_generate_existing_doc: replayed %d messages for job %s (status=%s) to user %s",
            len(messages), job.id, job.status.value, user_id,
        )

    except Exception as e:
        logger.error(f"generate_existing_doc replay error: {e}", exc_info=True)


async def handler_generate_answer(
    form: GenerateAnswerForm,
    db_m,
    db_t,
    connection_id: str,
    user_id: int,
    org_id: Optional[int],
):
    """
    Accept user answers for a new-doc job that is paused in 'awaiting_user' status,
    persist them, and resume the new-doc pipeline.
    """
    try:
        await resume_with_answers(
            job_id=form.job_id,
            answers=form.answers,
            db_m=db_m,
            db_t=db_t,
            user_id=user_id,
            org_id=org_id,
            connection_id=connection_id,
        )
    except Exception as e:
        logger.error(f"generate_answer error: {e}", exc_info=True)
        await websocket_manager.send_to_user(
            org_id=org_id,
            user_id=user_id,
            message=Message(type="error", message=f"Submitting answers failed: {str(e)}").to_dict(),
        )


async def handler_generate_existing_doc_answer(
    form: GenerateExistingDocAnswerForm,
    db_m,
    db_t,
    connection_id: str,
    user_id: int,
    org_id: Optional[int],
):
    """
    Accept user answers (confirm/reject per section) for an existing-doc job paused
    in 'awaiting_user' status, persist them, and resume the existing-doc pipeline.
    """
    try:
        result = await db_t.execute(select(AgentJob).where(AgentJob.id == form.job_id))
        job = result.scalar_one_or_none()
        if not job:
            raise ValueError(f"Job {form.job_id} not found")

        job.result = {**(job.result or {}), "user_answers": form.answers}
        job.status = AgentJobStatus.IN_PROGRESS
        await db_t.commit()

        uploaded_s3_key = (job.result or {}).get("uploaded_s3_key", "")
        data_hub_id = (job.result or {}).get("data_hub_id")

        await run_existing_doc_pipeline(
            deliverable_id=job.deliverable_id,
            uploaded_s3_key=uploaded_s3_key,
            job_id=job.id,
            db_m=db_m,
            db_t=db_t,
            user_id=user_id,
            org_id=org_id,
            connection_id=connection_id,
            data_hub_id=data_hub_id,
        )
    except Exception as e:
        logger.error(f"generate_existing_doc_answer error: {e}", exc_info=True)
        await websocket_manager.send_to_user(
            org_id=org_id,
            user_id=user_id,
            message=Message(type="error", message=f"Submitting existing-doc answers failed: {str(e)}").to_dict(),
        )
