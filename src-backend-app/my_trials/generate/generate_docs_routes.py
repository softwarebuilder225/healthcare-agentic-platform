"""
REST routes for the document generation pipeline.

Mounted at /my-trials/generate — all routes follow the pattern /action/{trial_id}/{deliverable_id}:
- POST  /new/{trial_id}/{deliverable_id}                  → create a new-doc job, return {job_id}
- POST  /existing/{trial_id}/{deliverable_id}             → create an existing-doc job, return {job_id}
- GET   /status/{trial_id}/{deliverable_id}/{job_id}      → job status + steps
- PATCH /answer/{trial_id}/{deliverable_id}/{job_id}      → submit user answers to a paused job

The POST routes create the AgentJob stub synchronously (so job_id is returned
immediately) then hand off to a background task that opens its own DB sessions
via ``get_multi_db_session``.  Request-scoped sessions must NOT be passed to
FastAPI BackgroundTasks because they are closed before the task runs.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from common.auth.dependencies import CurrentUserContext
from common.db.multi_db_dependencies import PortalDB, WebsiteDB
from common.db.multi_db_session import get_multi_db_session
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._agent.enum import (
    AgentJobStatus,
    AgentJobStepStatus,
    AgentJobType,
)
from common.sqlalchemy_models.my_trials._agent.generate import AgentJob, AgentJobStep

logger = logging.getLogger(__name__)

generate_router = APIRouter()


# ============================================================================
# Background task helpers (own their own DB sessions)
# ============================================================================

async def _run_new_doc_bg(
    *,
    deliverable_id: int,
    job_id: int,
    connection_id: str,
    user_id: int,
    org_id: int,
) -> None:
    """Background task: opens fresh DB sessions and runs the new-doc pipeline."""
    from my_trials.generate.new_doc.handler_doc_generate import (
        run_new_doc_pipeline,
    )

    async with get_multi_db_session("website") as db_m, get_multi_db_session("portal") as db_t:
        await run_new_doc_pipeline(
            deliverable_id=deliverable_id,
            job_id=job_id,
            db_m=db_m,
            db_t=db_t,
            connection_id=connection_id,
            user_id=user_id,
            org_id=org_id,
        )


async def _run_existing_doc_bg(
    *,
    deliverable_id: int,
    uploaded_s3_key: str,
    job_id: int,
    connection_id: str,
    user_id: int,
    org_id: int,
) -> None:
    """Background task: opens fresh DB sessions and runs the existing-doc pipeline."""
    from my_trials.generate.existing_doc.handler_existing_doc_generate import (
        run_existing_doc_pipeline,
    )

    async with get_multi_db_session("website") as db_m, get_multi_db_session("portal") as db_t:
        await run_existing_doc_pipeline(
            deliverable_id=deliverable_id,
            uploaded_s3_key=uploaded_s3_key,
            job_id=job_id,
            db_m=db_m,
            db_t=db_t,
            connection_id=connection_id,
            user_id=user_id,
            org_id=org_id,
        )


# ============================================================================
# Request / Response models
# ============================================================================

class StartNewDocGenerationRequest(BaseModel):
    """Body for POST /generate"""
    job_id: Optional[int] = Field(None, description="Existing job ID to resume (omit to start fresh)")


class StartExistingDocGenerationRequest(BaseModel):
    """Body for POST /generate/existing"""
    uploaded_s3_key: str = Field(..., description="S3 key of the uploaded DOCX to patch")
    job_id: Optional[int] = Field(None, description="Existing job ID to resume (omit to start fresh)")


class SubmitAnswersRequest(BaseModel):
    """Body for PATCH /generate/{job_id}/answer"""
    answers: Dict[str, Any] = Field(
        ...,
        description=(
            "User confirmation keyed by section_type. "
            'Values: "confirm" / "reject". Absent keys default to "confirm".'
        ),
    )


class StepSummary(BaseModel):
    id: int
    stage: str
    step_name: str
    step_index: int
    status: str
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    error_message: Optional[str] = None
    uncertain_fields: List[str] = Field(default_factory=list)


class JobStatusResponse(BaseModel):
    job_id: int
    job_type: str
    status: str
    current_stage: Optional[str] = None
    output_s3_key: Optional[str] = None
    questions_for_user: List[str] = Field(default_factory=list)
    steps: List[StepSummary] = Field(default_factory=list)
    error: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None


# ============================================================================
# Routes
# ============================================================================

@generate_router.post("/new/{trial_id}/{deliverable_id}")
async def start_new_doc_generation(
    trial_id: int,
    deliverable_id: int,
    request: StartNewDocGenerationRequest,
    background_tasks: BackgroundTasks,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
) -> StandardResponse:
    """
    Start (or resume) the new-document generation pipeline.
    Creates an ``AgentJob`` stub synchronously so ``job_id`` is returned
    immediately, then defers the actual pipeline to a background task.
    Live progress is streamed via WebSocket.
    """
    try:
        user_id: int = user_context["user_id"]
        org_id: int = user_context["active_org_id"]

        if request.job_id is not None:
            # Resume an existing job — verify it belongs to this deliverable
            result = await db_m.execute(
                select(AgentJob).where(AgentJob.id == request.job_id)
            )
            job: Optional[AgentJob] = result.scalar_one_or_none()
            if not job:
                raise HTTPException(status_code=404, detail=f"Job {request.job_id} not found")
            if job.deliverable_id != deliverable_id:
                raise HTTPException(status_code=403, detail="Job does not belong to this deliverable")
            job_id = job.id
        else:
            # Create a new PENDING job stub so we can return job_id immediately
            job = AgentJob(
                deliverable_id=deliverable_id,
                job_type=AgentJobType.GENERATE_NEW_DOC,
                status=AgentJobStatus.PENDING,
                started_at=datetime.now(timezone.utc),
            )
            db_m.add(job)
            await db_m.flush()
            job_id = job.id
            await db_m.commit()

        # Background task creates its own sessions — never pass request sessions
        background_tasks.add_task(
            _run_new_doc_bg,
            deliverable_id=deliverable_id,
            job_id=job_id,
            connection_id="",
            user_id=user_id,
            org_id=org_id,
        )

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Generation pipeline started",
            data={"job_id": job_id, "deliverable_id": deliverable_id},
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to start new-doc pipeline: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc))


@generate_router.post("/existing/{trial_id}/{deliverable_id}")
async def start_existing_doc_generation(
    trial_id: int,
    deliverable_id: int,
    request: StartExistingDocGenerationRequest,
    background_tasks: BackgroundTasks,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
) -> StandardResponse:
    """
    Start (or resume) the existing-document surgical-replacement pipeline.
    Creates an ``AgentJob`` stub synchronously, returns ``job_id`` immediately,
    then defers the pipeline to a background task.
    """
    try:
        user_id: int = user_context["user_id"]
        org_id: int = user_context["active_org_id"]

        if request.job_id is not None:
            result = await db_m.execute(
                select(AgentJob).where(AgentJob.id == request.job_id)
            )
            job: Optional[AgentJob] = result.scalar_one_or_none()
            if not job:
                raise HTTPException(status_code=404, detail=f"Job {request.job_id} not found")
            if job.deliverable_id != deliverable_id:
                raise HTTPException(status_code=403, detail="Job does not belong to this deliverable")
            job_id = job.id
        else:
            job = AgentJob(
                deliverable_id=deliverable_id,
                job_type=AgentJobType.PATCH_EXISTING_DOC,
                status=AgentJobStatus.PENDING,
                result={"uploaded_s3_key": request.uploaded_s3_key},
                started_at=datetime.now(timezone.utc),
            )
            db_m.add(job)
            await db_m.flush()
            job_id = job.id
            await db_m.commit()

        background_tasks.add_task(
            _run_existing_doc_bg,
            deliverable_id=deliverable_id,
            uploaded_s3_key=request.uploaded_s3_key,
            job_id=job_id,
            connection_id="",
            user_id=user_id,
            org_id=org_id,
        )

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Existing-doc pipeline started",
            data={"job_id": job_id, "deliverable_id": deliverable_id, "uploaded_s3_key": request.uploaded_s3_key},
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to start existing-doc pipeline: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc))


@generate_router.get("/status/{trial_id}/{deliverable_id}/{job_id}")
async def get_job_status(
    trial_id: int,
    deliverable_id: int,
    job_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
) -> StandardResponse:
    """Return the current status of a generation job and all its steps."""
    try:
        result = await db_m.execute(
            select(AgentJob)
            .options(selectinload(AgentJob.steps))
            .where(AgentJob.id == job_id)
        )
        job: Optional[AgentJob] = result.scalar_one_or_none()
        if not job:
            raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

        # Verify the job belongs to this deliverable
        if job.deliverable_id != deliverable_id:
            raise HTTPException(status_code=403, detail="Job does not belong to this deliverable")

        plan = job.plan if isinstance(job.plan, dict) else {}
        questions = plan.get("questions_for_user", [])
        output_s3_key = (job.result or {}).get("output_s3_key") if job.result else None

        steps = [
            StepSummary(
                id=s.id,
                stage=s.stage.value if s.stage else "",
                step_name=s.step_name,
                step_index=s.step_index,
                status=s.status.value if s.status else "",
                started_at=s.started_at.isoformat() if s.started_at else None,
                completed_at=s.completed_at.isoformat() if s.completed_at else None,
                error_message=s.error_message,
                uncertain_fields=(s.output_data or {}).get("uncertain_fields", []) if s.output_data else [],
            )
            for s in sorted(job.steps or [], key=lambda x: x.step_index)
        ]

        response = JobStatusResponse(
            job_id=job.id,
            job_type=job.job_type.value if job.job_type else "",
            status=job.status.value if job.status else "",
            current_stage=job.current_stage.value if job.current_stage else None,
            output_s3_key=output_s3_key,
            questions_for_user=questions,
            steps=steps,
            error=(job.result or {}).get("error") if job.result else None,
            started_at=job.started_at.isoformat() if job.started_at else None,
            completed_at=job.completed_at.isoformat() if job.completed_at else None,
        )

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            data=response.model_dump(),
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to get job status: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc))


@generate_router.patch("/answer/{trial_id}/{deliverable_id}/{job_id}")
async def submit_answers(
    trial_id: int,
    deliverable_id: int,
    job_id: int,
    request: SubmitAnswersRequest,
    background_tasks: BackgroundTasks,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
) -> StandardResponse:
    """
    Submit user answers to a paused job (status=``awaiting_user``) and resume
    the pipeline.

    For new-doc jobs: answers confirm that questions have been addressed
    (the pipeline will skip the question-asking stage on resume).
    For existing-doc jobs: answers confirm / reject proposed section replacements.
    """
    try:
        result = await db_m.execute(select(AgentJob).where(AgentJob.id == job_id))
        job: Optional[AgentJob] = result.scalar_one_or_none()
        if not job:
            raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

        if job.deliverable_id != deliverable_id:
            raise HTTPException(status_code=403, detail="Job does not belong to this deliverable")

        if job.status != AgentJobStatus.AWAITING_USER:
            raise HTTPException(
                status_code=409,
                detail=f"Job is not awaiting input (current status: {job.status.value})",
            )

        # Persist answers
        job.result = {**(job.result or {}), "user_answers": request.answers}
        job.status = AgentJobStatus.IN_PROGRESS
        await db_m.commit()

        # Resume the appropriate pipeline
        user_id: int = user_context["user_id"]
        org_id: int = user_context["active_org_id"]

        if job.job_type == AgentJobType.GENERATE_NEW_DOC:
            background_tasks.add_task(
                _run_new_doc_bg,
                deliverable_id=deliverable_id,
                job_id=job_id,
                connection_id="",
                user_id=user_id,
                org_id=org_id,
            )
        elif job.job_type == AgentJobType.PATCH_EXISTING_DOC:
            uploaded_s3_key = (job.result or {}).get("uploaded_s3_key", "")
            background_tasks.add_task(
                _run_existing_doc_bg,
                deliverable_id=deliverable_id,
                uploaded_s3_key=uploaded_s3_key,
                job_id=job_id,
                connection_id="",
                user_id=user_id,
                org_id=org_id,
            )
        else:
            raise HTTPException(status_code=400, detail=f"Unsupported job type: {job.job_type.value}")

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Answers submitted; pipeline resuming",
            data={"job_id": job_id},
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Failed to submit answers: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc))
