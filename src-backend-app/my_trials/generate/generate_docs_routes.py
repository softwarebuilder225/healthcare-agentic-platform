"""
REST routes for the document generation pipeline.

Mounted at /my-trials/generate. Routes mirror the chat API pattern:

New-document jobs:
  POST   /new/{trial_id}/{deliverable_id}               → enter: get/create PENDING job, start pipeline, return full job state
  POST   /new/start/{trial_id}/{deliverable_id}         → force-start: cancel active job if any, create new job, start pipeline
  GET    /new/detail/{trial_id}/{deliverable_id}        → detail: latest job + full step history (page-load restore)

Existing-document (patch) jobs:
  POST   /existing/{trial_id}/{deliverable_id}          → enter: return existing job or null (upload required to start)
  POST   /existing/start/{trial_id}/{deliverable_id}    → force-start: cancel active job if any, create new job, start pipeline
  GET    /existing/detail/{trial_id}/{deliverable_id}   → detail: latest job + full step history (page-load restore)

Shared:
  GET    /status/{trial_id}/{deliverable_id}/{job_id}   → status by explicit job_id (used after answer submission)
  PATCH  /answer/{trial_id}/{deliverable_id}/{job_id}   → submit user answers to a paused job, resume pipeline

Background tasks open their own DB sessions via ``get_multi_db_session``.
Request-scoped sessions must NOT be passed to BackgroundTasks.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, desc
from sqlalchemy.orm import selectinload

from common.auth.dependencies import CurrentUserContext
from common.db.multi_db_dependencies import PortalDB, WebsiteDB
from common.db.multi_db_session import get_multi_db_session
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._main.data_hub import MyTrialDataHub
from common.sqlalchemy_models.my_trials._agent.enum import (
    AgentJobStatus,
    AgentJobStepStatus,
    AgentJobType,
)
from common.sqlalchemy_models.my_trials._agent.generate import AgentJob, AgentJobStep

logger = logging.getLogger(__name__)

generate_router = APIRouter()

# Statuses considered "active" — a job in these states is still running or paused waiting for input
_ACTIVE_STATUSES = {
    AgentJobStatus.PENDING,
    AgentJobStatus.PLANNING,
    AgentJobStatus.IN_PROGRESS,
    AgentJobStatus.REVIEWING,
    AgentJobStatus.AWAITING_USER,
}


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
    data_hub_id: Optional[int] = None,
) -> None:
    """Background task: opens fresh DB sessions and runs the new-doc pipeline."""
    from my_trials.generate.new_doc.handler_doc_generate import run_new_doc_pipeline
    async with get_multi_db_session("website") as db_m, get_multi_db_session("portal") as db_t:
        await run_new_doc_pipeline(
            deliverable_id=deliverable_id,
            job_id=job_id,
            db_m=db_m,
            db_t=db_t,
            connection_id=connection_id,
            user_id=user_id,
            org_id=org_id,
            data_hub_id=data_hub_id,
        )


async def _run_existing_doc_bg(
    *,
    deliverable_id: int,
    uploaded_s3_key: str,
    job_id: int,
    connection_id: str,
    user_id: int,
    org_id: int,
    data_hub_id: Optional[int] = None,
) -> None:
    """Background task: opens fresh DB sessions and runs the existing-doc pipeline."""
    from my_trials.generate.existing_doc.handler_existing_doc_generate import run_existing_doc_pipeline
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
            data_hub_id=data_hub_id,
        )


# ============================================================================
# Request / Response models
# ============================================================================

class StartNewDocRequest(BaseModel):
    """Optional body for POST /new/start — data_hub_id selects a template from the data hub."""
    data_hub_id: Optional[int] = Field(None, description="Data hub record ID whose S3 document is used as the DOCX template")


class StartExistingDocRequest(BaseModel):
    """Body for POST /existing/start — data_hub_id selects the existing DOCX to patch."""
    data_hub_id: int = Field(..., description="Data hub record ID whose S3 document is used as the existing DOCX to patch")


class SubmitAnswersRequest(BaseModel):
    """Body for PATCH /answer/{job_id}"""
    answers: Dict[str, Any] = Field(
        ...,
        description=(
            "For new-doc: keyed by string index ('0', '1', …), values are free-text answers. "
            "For existing-doc: keyed by string index, values are 'confirm' or 'reject'."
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
    thinking_steps: List[Dict[str, Any]] = Field(default_factory=list)


class JobStatusResponse(BaseModel):
    job_id: int
    job_type: str
    status: str
    current_stage: Optional[str] = None
    output_s3_key: Optional[str] = None
    uploaded_s3_key: Optional[str] = None
    questions_for_user: List[str] = Field(default_factory=list)
    steps: List[StepSummary] = Field(default_factory=list)
    error: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None


# ============================================================================
# Shared helpers
# ============================================================================

def _build_step_summaries(job: AgentJob) -> List[StepSummary]:
    return [
        StepSummary(
            id=s.id,
            stage=s.stage.value if s.stage else "",
            step_name=s.step_name,
            step_index=s.step_index,
            status=s.status.value if s.status else "",
            started_at=s.started_at.isoformat() if s.started_at else None,
            completed_at=s.completed_at.isoformat() if s.completed_at else None,
            error_message=s.error_message,
            uncertain_fields=(s.output_data or {}).get("uncertain_fields", []),
            thinking_steps=s.thinking_steps if isinstance(s.thinking_steps, list) else [],
        )
        for s in sorted(job.steps or [], key=lambda x: x.step_index)
    ]


def _build_job_response(job: AgentJob) -> JobStatusResponse:
    plan = job.plan if isinstance(job.plan, dict) else {}
    result = job.result or {}
    return JobStatusResponse(
        job_id=job.id,
        job_type=job.job_type.value if job.job_type else "",
        status=job.status.value if job.status else "",
        current_stage=job.current_stage.value if job.current_stage else None,
        output_s3_key=result.get("output_s3_key"),
        uploaded_s3_key=result.get("uploaded_s3_key"),
        questions_for_user=plan.get("questions_for_user", []),
        steps=_build_step_summaries(job),
        error=result.get("error"),
        started_at=job.started_at.isoformat() if job.started_at else None,
        completed_at=job.completed_at.isoformat() if job.completed_at else None,
    )


async def _get_latest_job(db_t, deliverable_id: int, job_type: AgentJobType) -> Optional[AgentJob]:
    """Return the most recent job for a deliverable+type, eagerly loading steps."""
    result = await db_t.execute(
        select(AgentJob)
        .options(selectinload(AgentJob.steps))
        .where(
            AgentJob.deliverable_id == deliverable_id,
            AgentJob.job_type == job_type,
        )
        .order_by(desc(AgentJob.started_at))
        .limit(1)
    )
    return result.scalar_one_or_none()


async def _cancel_active_jobs(db_t, deliverable_id: int, job_type: AgentJobType) -> None:
    """Mark any active jobs for this deliverable as CANCELLED."""
    result = await db_t.execute(
        select(AgentJob).where(
            AgentJob.deliverable_id == deliverable_id,
            AgentJob.job_type == job_type,
            AgentJob.status.in_(_ACTIVE_STATUSES),
        )
    )
    for job in result.scalars().all():
        job.status = AgentJobStatus.CANCELLED
        job.completed_at = datetime.now(timezone.utc)


# ============================================================================
# New-document routes
# ============================================================================

@generate_router.post("/new/{trial_id}/{deliverable_id}")
async def enter_new_doc(
    trial_id: int,
    deliverable_id: int,
    background_tasks: BackgroundTasks,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
) -> StandardResponse:
    """
    Enter the new-document generation flow (call on page load).

    - If an active or completed job exists: return it with full step history.
    - If no job exists: create a PENDING job, start the pipeline, return the job state.

    This is the primary page-load call — no job_id needs to be stored by the frontend.
    """
    try:
        user_id: int = user_context["user_id"]
        org_id: int = user_context["active_org_id"]

        existing = await _get_latest_job(db_t, deliverable_id, AgentJobType.GENERATE_NEW_DOC)
        if existing:
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="Existing generation job found",
                data=_build_job_response(existing).model_dump(),
            )

        # No job yet — create one and start the pipeline
        job = AgentJob(
            deliverable_id=deliverable_id,
            job_type=AgentJobType.GENERATE_NEW_DOC,
            status=AgentJobStatus.PENDING,
            started_at=datetime.now(timezone.utc),
        )
        db_t.add(job)
        await db_t.flush()
        job_id = job.id
        await db_t.commit()

        background_tasks.add_task(
            _run_new_doc_bg,
            deliverable_id=deliverable_id,
            job_id=job_id,
            connection_id="",
            user_id=user_id,
            org_id=org_id,
        )

        # Re-fetch with steps (empty at this point, but keeps response shape consistent)
        created = await _get_latest_job(db_t, deliverable_id, AgentJobType.GENERATE_NEW_DOC)
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Generation pipeline started",
            data=_build_job_response(created).model_dump(),
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("enter_new_doc failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc))


@generate_router.post("/new/start/{trial_id}/{deliverable_id}")
async def force_start_new_doc(
    trial_id: int,
    deliverable_id: int,
    background_tasks: BackgroundTasks,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
    request: Optional[StartNewDocRequest] = None,
) -> StandardResponse:
    """
    Force-start a fresh new-document generation job.

    Any currently active job is marked CANCELLED before the new job is created.
    Use when the user explicitly clicks "Regenerate" on a completed or failed job.

    Optional body: ``data_hub_id`` — if provided, the S3 document in that data hub
    record is used as the DOCX template instead of the default template resolver.
    """
    try:
        user_id: int = user_context["user_id"]
        org_id: int = user_context["active_org_id"]
        data_hub_id: Optional[int] = request.data_hub_id if request else None

        await _cancel_active_jobs(db_t, deliverable_id, AgentJobType.GENERATE_NEW_DOC)

        job = AgentJob(
            deliverable_id=deliverable_id,
            job_type=AgentJobType.GENERATE_NEW_DOC,
            status=AgentJobStatus.PENDING,
            result={"data_hub_id": data_hub_id} if data_hub_id is not None else None,
            started_at=datetime.now(timezone.utc),
        )
        db_t.add(job)
        await db_t.flush()
        job_id = job.id
        await db_t.commit()

        background_tasks.add_task(
            _run_new_doc_bg,
            deliverable_id=deliverable_id,
            job_id=job_id,
            connection_id="",
            user_id=user_id,
            org_id=org_id,
            data_hub_id=data_hub_id,
        )

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="New generation job started",
            data={"job_id": job_id, "deliverable_id": deliverable_id, "data_hub_id": data_hub_id},
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("force_start_new_doc failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc))


@generate_router.get("/new/detail/{trial_id}/{deliverable_id}")
async def get_new_doc_detail(
    trial_id: int,
    deliverable_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
) -> StandardResponse:
    """
    Return the latest new-document job for a deliverable with full step history
    (including thinking_steps per step).  Returns ``data: null`` if no job exists.

    Use this to reload history after a page refresh when job_id is not in local state.
    """
    try:
        job = await _get_latest_job(db_t, deliverable_id, AgentJobType.GENERATE_NEW_DOC)
        if not job:
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="No generation job found for this deliverable",
                data=None,
            )
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Generation job detail retrieved",
            data=_build_job_response(job).model_dump(),
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("get_new_doc_detail failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc))


# ============================================================================
# Existing-document (patch) routes
# ============================================================================

@generate_router.post("/existing/{trial_id}/{deliverable_id}")
async def enter_existing_doc(
    trial_id: int,
    deliverable_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
) -> StandardResponse:
    """
    Enter the existing-document patch flow (call on page load).

    Returns the most recent patch job if one exists (active or completed).
    Returns ``data: null`` if no job exists — the frontend should show the
    file-upload screen and call ``POST /existing/start`` once the user uploads.

    Unlike new-doc, no job is auto-created here because an uploaded file
    (``uploaded_s3_key``) is required before the pipeline can run.
    """
    try:
        job = await _get_latest_job(db_t, deliverable_id, AgentJobType.PATCH_EXISTING_DOC)
        if not job:
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="No existing-doc job found for this deliverable",
                data=None,
            )
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Existing patch job found",
            data=_build_job_response(job).model_dump(),
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("enter_existing_doc failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc))


@generate_router.post("/existing/start/{trial_id}/{deliverable_id}")
async def force_start_existing_doc(
    trial_id: int,
    deliverable_id: int,
    request: StartExistingDocRequest,
    background_tasks: BackgroundTasks,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
) -> StandardResponse:
    """
    Force-start a fresh existing-document patch job.

    Any currently active patch job is marked CANCELLED.
    ``data_hub_id`` must point to a data hub record; its S3 document is used as
    the existing DOCX to patch.
    """
    try:
        user_id: int = user_context["user_id"]
        org_id: int = user_context["active_org_id"]

        # Resolve the S3 key from the data hub record.
        dh_result = await db_t.execute(
            select(MyTrialDataHub).where(MyTrialDataHub.id == request.data_hub_id)
        )
        dh_record = dh_result.scalar_one_or_none()
        if not dh_record:
            raise HTTPException(status_code=404, detail=f"Data hub record {request.data_hub_id} not found")
        uploaded_s3_key: str = dh_record.s3_url

        await _cancel_active_jobs(db_t, deliverable_id, AgentJobType.PATCH_EXISTING_DOC)

        job = AgentJob(
            deliverable_id=deliverable_id,
            job_type=AgentJobType.PATCH_EXISTING_DOC,
            status=AgentJobStatus.PENDING,
            result={"uploaded_s3_key": uploaded_s3_key, "data_hub_id": request.data_hub_id},
            started_at=datetime.now(timezone.utc),
        )
        db_t.add(job)
        await db_t.flush()
        job_id = job.id
        await db_t.commit()

        background_tasks.add_task(
            _run_existing_doc_bg,
            deliverable_id=deliverable_id,
            uploaded_s3_key=uploaded_s3_key,
            job_id=job_id,
            connection_id="",
            user_id=user_id,
            org_id=org_id,
            data_hub_id=request.data_hub_id,
        )

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Existing-doc patch pipeline started",
            data={"job_id": job_id, "deliverable_id": deliverable_id, "data_hub_id": request.data_hub_id},
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("force_start_existing_doc failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc))


@generate_router.get("/existing/detail/{trial_id}/{deliverable_id}")
async def get_existing_doc_detail(
    trial_id: int,
    deliverable_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
) -> StandardResponse:
    """
    Return the latest existing-doc patch job with full step history.
    Returns ``data: null`` if none exists.
    """
    try:
        job = await _get_latest_job(db_t, deliverable_id, AgentJobType.PATCH_EXISTING_DOC)
        if not job:
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="No existing-doc job found for this deliverable",
                data=None,
            )
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Existing-doc job detail retrieved",
            data=_build_job_response(job).model_dump(),
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("get_existing_doc_detail failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc))


# ============================================================================
# Shared: status by job_id + answer submission
# ============================================================================

@generate_router.get("/status/{trial_id}/{deliverable_id}/{job_id}")
async def get_job_status(
    trial_id: int,
    deliverable_id: int,
    job_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
) -> StandardResponse:
    """Return the current status of a specific job by ID (including steps + thinking_steps)."""
    try:
        result = await db_t.execute(
            select(AgentJob)
            .options(selectinload(AgentJob.steps))
            .where(AgentJob.id == job_id)
        )
        job: Optional[AgentJob] = result.scalar_one_or_none()
        if not job:
            raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
        if job.deliverable_id != deliverable_id:
            raise HTTPException(status_code=403, detail="Job does not belong to this deliverable")

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Job status retrieved",
            data=_build_job_response(job).model_dump(),
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("get_job_status failed: %s", exc, exc_info=True)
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

    - New-doc jobs: answers are free-text, keyed by string index ('0', '1', …)
    - Existing-doc jobs: answers are 'confirm' or 'reject', keyed by string index
    """
    try:
        result = await db_t.execute(select(AgentJob).where(AgentJob.id == job_id))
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

        job.result = {**(job.result or {}), "user_answers": request.answers}
        job.status = AgentJobStatus.IN_PROGRESS
        await db_t.commit()

        user_id: int = user_context["user_id"]
        org_id: int = user_context["active_org_id"]

        if job.job_type == AgentJobType.GENERATE_NEW_DOC:
            stored_data_hub_id = (job.result or {}).get("data_hub_id")
            print(f"Scheduling new-doc background task with data_hub_id={stored_data_hub_id}")
            background_tasks.add_task(
                _run_new_doc_bg,
                deliverable_id=deliverable_id,
                job_id=job_id,
                connection_id="",
                user_id=user_id,
                org_id=org_id,
                data_hub_id=stored_data_hub_id,
            )
        elif job.job_type == AgentJobType.PATCH_EXISTING_DOC:
            uploaded_s3_key = (job.result or {}).get("uploaded_s3_key", "")
            stored_data_hub_id = (job.result or {}).get("data_hub_id")
            print(f"Scheduling existing-doc background task with data_hub_id={stored_data_hub_id}")
            background_tasks.add_task(
                _run_existing_doc_bg,
                deliverable_id=deliverable_id,
                uploaded_s3_key=uploaded_s3_key,
                job_id=job_id,
                connection_id="",
                user_id=user_id,
                org_id=org_id,
                data_hub_id=stored_data_hub_id,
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
        logger.error("submit_answers failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc))
