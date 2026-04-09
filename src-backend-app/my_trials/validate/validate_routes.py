"""
REST routes for the document validation pipeline.

Mounted at /my-trials/validate.

Routes:
  POST   /start/{trial_id}/{deliverable_id}             → start a validation job
  GET    /detail/{trial_id}/{deliverable_id}             → latest job + findings
  GET    /status/{trial_id}/{deliverable_id}/{job_id}    → status by explicit job_id
  PATCH  /answer/{trial_id}/{deliverable_id}/{job_id}    → submit user answers to paused job

Background tasks open their own DB sessions via ``get_multi_db_session``.
Request-scoped sessions must NOT be passed to BackgroundTasks.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, BackgroundTasks, Body, HTTPException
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
    AgentJobType,
)
from common.sqlalchemy_models.my_trials._agent.generate import AgentJob, AgentJobStep

logger = logging.getLogger(__name__)

validate_router = APIRouter()

# Statuses considered "active"
_ACTIVE_STATUSES = {
    AgentJobStatus.PENDING,
    AgentJobStatus.PLANNING,
    AgentJobStatus.IN_PROGRESS,
    AgentJobStatus.REVIEWING,
    AgentJobStatus.AWAITING_USER,
}


# ============================================================================
# Background task helper
# ============================================================================

async def _run_validation_bg(
    *,
    deliverable_id: int,
    data_hub_ids: List[int],
    user_intent: Optional[str],
    job_id: int,
    connection_id: str,
    user_id: int,
    org_id: int,
    conversation_id: Optional[int] = None,
) -> None:
    """Background task: opens a fresh DB session and runs the validation pipeline."""
    from my_trials.validate.handler_validate import run_validation_pipeline
    async with get_multi_db_session("portal") as db:
        await run_validation_pipeline(
            deliverable_id=deliverable_id,
            data_hub_ids=data_hub_ids,
            user_intent=user_intent,
            job_id=job_id,
            db=db,
            connection_id=connection_id,
            user_id=user_id,
            org_id=org_id,
            conversation_id=conversation_id,
        )


# ============================================================================
# Request / Response models
# ============================================================================

class StartValidationRequest(BaseModel):
    """Body for POST /validate/start"""
    data_hub_ids: List[int] = Field(
        ..., description="Data hub record IDs of documents to validate"
    )
    user_intent: Optional[str] = Field(
        None, description="Optional description of what to validate"
    )


class SubmitValidationAnswersRequest(BaseModel):
    """Body for PATCH /validate/answer"""
    answers: Dict[str, Any] = Field(
        ..., description="User answers keyed by string index ('0', '1', …)"
    )


class ValidationStepSummary(BaseModel):
    id: int
    stage: str
    step_name: str
    step_index: int
    status: str
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    error_message: Optional[str] = None
    findings_count: int = 0
    thinking_steps: List[Dict[str, Any]] = Field(default_factory=list)


class ValidationJobResponse(BaseModel):
    job_id: int
    job_type: str
    status: str
    current_stage: Optional[str] = None
    report: Optional[Dict[str, Any]] = None
    questions_for_user: List[str] = Field(default_factory=list)
    steps: List[ValidationStepSummary] = Field(default_factory=list)
    error: Optional[str] = None
    started_at: Optional[str] = None
    completed_at: Optional[str] = None


# ============================================================================
# Shared helpers
# ============================================================================

def _build_step_summaries(job: AgentJob) -> List[ValidationStepSummary]:
    return [
        ValidationStepSummary(
            id=s.id,
            stage=s.stage.value if s.stage else "",
            step_name=s.step_name,
            step_index=s.step_index,
            status=s.status.value if s.status else "",
            started_at=s.started_at.isoformat() if s.started_at else None,
            completed_at=s.completed_at.isoformat() if s.completed_at else None,
            error_message=s.error_message,
            findings_count=len((s.output_data or {}).get("findings", [])),
            thinking_steps=s.thinking_steps if isinstance(s.thinking_steps, list) else [],
        )
        for s in sorted(job.steps or [], key=lambda x: x.step_index)
    ]


def _build_job_response(job: AgentJob) -> ValidationJobResponse:
    plan = job.plan if isinstance(job.plan, dict) else {}
    result = job.result or {}
    return ValidationJobResponse(
        job_id=job.id,
        job_type=job.job_type.value if job.job_type else "",
        status=job.status.value if job.status else "",
        current_stage=job.current_stage.value if job.current_stage else None,
        report=result.get("report"),
        questions_for_user=plan.get("questions_for_user", []),
        steps=_build_step_summaries(job),
        error=result.get("error"),
        started_at=job.started_at.isoformat() if job.started_at else None,
        completed_at=job.completed_at.isoformat() if job.completed_at else None,
    )


async def _get_latest_validation_job(db, deliverable_id: int) -> Optional[AgentJob]:
    """Return the most recent validation job for a deliverable, eagerly loading steps."""
    result = await db.execute(
        select(AgentJob)
        .options(selectinload(AgentJob.steps))
        .where(
            AgentJob.deliverable_id == deliverable_id,
            AgentJob.job_type == AgentJobType.VALIDATE_DOCUMENTS,
        )
        .order_by(desc(AgentJob.started_at))
        .limit(1)
    )
    return result.scalar_one_or_none()


async def _cancel_active_validation_jobs(db, deliverable_id: int) -> None:
    """Mark any active validation jobs for this deliverable as CANCELLED."""
    result = await db.execute(
        select(AgentJob).where(
            AgentJob.deliverable_id == deliverable_id,
            AgentJob.job_type == AgentJobType.VALIDATE_DOCUMENTS,
            AgentJob.status.in_(_ACTIVE_STATUSES),
        )
    )
    for job in result.scalars().all():
        job.status = AgentJobStatus.CANCELLED
        job.completed_at = datetime.now(timezone.utc)


# ============================================================================
# Routes
# ============================================================================

@validate_router.post("/start/{trial_id}/{deliverable_id}")
async def start_validation(
    trial_id: int,
    deliverable_id: int,
    request: StartValidationRequest,
    background_tasks: BackgroundTasks,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
) -> StandardResponse:
    """
    Start a new document validation job.

    Cancels any active validation jobs for this deliverable, creates a new job,
    and starts the validation pipeline in the background.

    ``data_hub_ids`` must point to data hub records belonging to this trial.
    """
    try:
        user_id: int = user_context["user_id"]
        org_id: int = user_context["active_org_id"]

        # Validate all data hub records exist and belong to this trial
        for dh_id in request.data_hub_ids:
            dh_result = await db_t.execute(
                select(MyTrialDataHub).where(MyTrialDataHub.id == dh_id)
            )
            dh_record = dh_result.scalar_one_or_none()
            if not dh_record:
                raise HTTPException(status_code=404, detail=f"Data hub record {dh_id} not found")
            if dh_record.trial_id != trial_id:
                raise HTTPException(
                    status_code=403,
                    detail=f"Data hub record {dh_id} does not belong to this trial"
                )

        # Cancel any active validation jobs
        await _cancel_active_validation_jobs(db_t, deliverable_id)

        # Create new job
        job = AgentJob(
            deliverable_id=deliverable_id,
            job_type=AgentJobType.VALIDATE_DOCUMENTS,
            status=AgentJobStatus.PENDING,
            result={
                "data_hub_ids": request.data_hub_ids,
                "user_intent": request.user_intent,
            },
            started_at=datetime.now(timezone.utc),
        )
        db_t.add(job)
        await db_t.flush()
        job_id = job.id
        await db_t.commit()

        background_tasks.add_task(
            _run_validation_bg,
            deliverable_id=deliverable_id,
            data_hub_ids=request.data_hub_ids,
            user_intent=request.user_intent,
            job_id=job_id,
            connection_id="",
            user_id=user_id,
            org_id=org_id,
        )

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Validation pipeline started",
            data={
                "job_id": job_id,
                "deliverable_id": deliverable_id,
                "data_hub_ids": request.data_hub_ids,
            },
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("start_validation failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc))


@validate_router.get("/detail/{trial_id}/{deliverable_id}")
async def get_validation_detail(
    trial_id: int,
    deliverable_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
) -> StandardResponse:
    """
    Return the latest validation job for a deliverable with full step history
    and findings report. Returns ``data: null`` if no job exists.
    """
    try:
        job = await _get_latest_validation_job(db_t, deliverable_id)
        if not job:
            return StandardResponse(
                status=ResponseStatus.SUCCESS,
                message="No validation job found for this deliverable",
                data=None,
            )
        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Validation job detail retrieved",
            data=_build_job_response(job).model_dump(),
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("get_validation_detail failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc))


@validate_router.get("/status/{trial_id}/{deliverable_id}/{job_id}")
async def get_validation_status(
    trial_id: int,
    deliverable_id: int,
    job_id: int,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
) -> StandardResponse:
    """Return the current status of a specific validation job by ID."""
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
            message="Validation job status retrieved",
            data=_build_job_response(job).model_dump(),
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("get_validation_status failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc))


@validate_router.patch("/answer/{trial_id}/{deliverable_id}/{job_id}")
async def submit_validation_answers(
    trial_id: int,
    deliverable_id: int,
    job_id: int,
    request: SubmitValidationAnswersRequest,
    background_tasks: BackgroundTasks,
    user_context: CurrentUserContext,
    db_m: WebsiteDB,
    db_t: PortalDB,
) -> StandardResponse:
    """
    Submit user answers to a paused validation job (status=``awaiting_user``)
    and resume the pipeline.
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

        # Persist answers and mark as resuming
        original_result = job.result or {}
        data_hub_ids = original_result.get("data_hub_ids", [])
        user_intent = original_result.get("user_intent")

        job.result = {**original_result, "user_answers": request.answers}
        job.status = AgentJobStatus.IN_PROGRESS
        await db_t.commit()

        user_id: int = user_context["user_id"]
        org_id: int = user_context["active_org_id"]

        background_tasks.add_task(
            _run_validation_bg,
            deliverable_id=deliverable_id,
            data_hub_ids=data_hub_ids,
            user_intent=user_intent,
            job_id=job_id,
            connection_id="",
            user_id=user_id,
            org_id=org_id,
            conversation_id=job.conversation_id,
        )

        return StandardResponse(
            status=ResponseStatus.SUCCESS,
            message="Answers submitted; validation pipeline resuming",
            data={"job_id": job_id},
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("submit_validation_answers failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail=str(exc))
