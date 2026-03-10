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

from pydantic import BaseModel, Field

from common.utils.utils_websocket import websocket_manager, Message

logger = logging.getLogger(__name__)


# ============================================================================
# FORM MODELS
# ============================================================================

class GenerateNewDocForm(BaseModel):
    action: str
    deliverable_id: int = Field(..., description="Target deliverable")
    job_id: Optional[int] = Field(None, description="Existing job ID to resume")

    class Config:
        extra = "ignore"


class GenerateExistingDocForm(BaseModel):
    action: str
    deliverable_id: int = Field(..., description="Target deliverable")
    uploaded_s3_key: str = Field(..., description="S3 key of the uploaded DOCX")
    job_id: Optional[int] = Field(None, description="Existing job ID to resume")

    class Config:
        extra = "ignore"


class GenerateAnswerForm(BaseModel):
    action: str
    job_id: int = Field(..., description="Job ID to answer")
    answers: dict = Field(..., description="User answers keyed by question index or section_type")

    class Config:
        extra = "ignore"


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
    Start or resume the new-document generation pipeline.

    Flow:
      1. Import orchestrator lazily to avoid circular imports at module load.
      2. Delegate entirely to the orchestrator; it handles job creation/resume,
         all WebSocket events, and DB writes.
    """
    try:
        from my_trials.generate.new_doc.handler_doc_generate import (
            run_new_doc_pipeline,
        )
        await run_new_doc_pipeline(
            deliverable_id=form.deliverable_id,
            job_id=form.job_id,
            db_m=db_m,
            db_t=db_t,
            user_id=user_id,
            org_id=org_id,
            connection_id=connection_id,
        )
    except Exception as e:
        logger.error(f"generate_new_doc error: {e}", exc_info=True)
        await websocket_manager.send_to_user(
            org_id=org_id,
            user_id=user_id,
            message=Message(type="error", message=f"Document generation failed: {str(e)}").to_dict(),
        )


async def handler_generate_existing_doc(
    form: GenerateExistingDocForm,
    db_m,
    db_t,
    connection_id: str,
    user_id: int,
    org_id: Optional[int],
):
    """Start or resume the existing-document surgical replacement pipeline."""
    try:
        from my_trials.generate.existing_doc.handler_existing_doc_generate import (
            run_existing_doc_pipeline,
        )
        await run_existing_doc_pipeline(
            deliverable_id=form.deliverable_id,
            uploaded_s3_key=form.uploaded_s3_key,
            job_id=form.job_id,
            db_m=db_m,
            db_t=db_t,
            user_id=user_id,
            org_id=org_id,
            connection_id=connection_id,
        )
    except Exception as e:
        logger.error(f"generate_existing_doc error: {e}", exc_info=True)
        await websocket_manager.send_to_user(
            org_id=org_id,
            user_id=user_id,
            message=Message(type="error", message=f"Existing-doc generation failed: {str(e)}").to_dict(),
        )


async def handler_generate_answer(
    form: GenerateAnswerForm,
    db_m,
    db_t,
    connection_id: str,
    user_id: int,
    org_id: Optional[int],
):
    """
    Accept user answers for a job that is paused in 'awaiting_user' status,
    persist them, and resume the appropriate pipeline.
    """
    try:
        from my_trials.generate.new_doc.handler_doc_generate import (
            resume_with_answers,
        )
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
