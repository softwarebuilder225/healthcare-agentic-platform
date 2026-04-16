"""
handler_doc_generate.py

Core DTOs, DB helpers, and the new-document generation pipeline orchestrator.

Public exports
--------------
RunNewDocPipelineForm             — request form DTO
handler(form, db_t)               — testable entry point (use db='mt' with test_handler)
TrialInfo                         — trial metadata DTO
SectionContext                    — per-section content DTO (from DB)
get_trial_information(...)        → Optional[Tuple[TrialInfo, int]]
get_section_contexts(...)         → List[SectionContext]
run_new_doc_pipeline(...)         → None  (called by handler)
resume_with_answers(...)          → None  (WS resume helper)
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, Field
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from common.sqlalchemy_models.my_trials._agent.enum import (
    AgentJobStatus,
    AgentJobStepStage,
    AgentJobType,
)
from common.sqlalchemy_models.my_trials._agent.generate import AgentJob
from common.db.multi_db_session import get_multi_db_session
from common.sqlalchemy_models.my_trials._main.workflow import StageContent, StageContentAssociation, DirectContentBlock
from common.sqlalchemy_models.my_trials._main.enum import SectionType, WorkflowType
from common.sqlalchemy_models.my_trials._main.data_hub import MyTrialDataHub, MyTrialDataHubAssociations
from common.sqlalchemy_models.my_trials._main.my_trial import (
    MyTrialDeliverable,
    MyTrialDeliverableContext,
    MyTrial,
    MyTrialSection,
)
from common.sqlalchemy_models.user.org import Organization
from common.utils.config_settings import get_settings
from my_trials._util.pipeline_event_writer import PipelineEventWriter

logger = logging.getLogger(__name__)
settings = get_settings()


# ============================================================================
# Request form
# ============================================================================

class RunNewDocPipelineForm(BaseModel):
    """Request form for the new-document generation pipeline."""
    deliverable_id: int = Field(..., description="Deliverable to generate a document for")
    job_id: Optional[int] = Field(None, description="Existing job ID to resume (None = start fresh)")
    user_id: int
    org_id: int
    data_hub_id: Optional[int] = Field(None, description="Data hub record ID whose S3 document is used as the DOCX template")


# ============================================================================
# Testable entry point
# ============================================================================

async def handler(
    form: RunNewDocPipelineForm,
    db_t: AsyncSession,
) -> None:
    """
    Testable entry point.  Called with ``db='t'`` via ``test_handler``.
    """
    template_s3_key: Optional[str] = None
    if form.data_hub_id is not None:
        template_s3_key = await _resolve_data_hub_template(db_t, form.data_hub_id)
    await run_new_doc_pipeline(
        deliverable_id=form.deliverable_id,
        job_id=form.job_id,
        user_id=form.user_id,
        org_id=form.org_id,
        template_s3_key=template_s3_key,
    )



# ============================================================================
# DTOs  (imported by stage modules and the existing-doc pipeline)
# ============================================================================

class TrialInfo(BaseModel):
    """Trial metadata DTO."""
    deliverable_id: int
    deliverable_type: str
    protocol_uq_id: str
    trial_id: str
    protocol_version_name: str
    status: str
    tags: List[str]
    notes: Optional[str] = None
    trial_title: Optional[str] = None
    conditions: List[str] = Field(default_factory=list)
    trial_info: Optional[str] = None
    organization_name: Optional[str] = None


class SectionContext(BaseModel):
    """Current section content fetched from the DB."""
    section_id: int
    section_type: SectionType
    section_name: str
    section_number: int
    content: str
    section_uq_id: Optional[str] = None


# ============================================================================
# DB helpers
# ============================================================================

async def get_trial_information(
    db: AsyncSession,
    deliverable_id: int,
    org_id: int,
) -> Optional[Tuple[TrialInfo, int]]:
    """Fetch trial metadata from the database. Returns (TrialInfo, module_id)."""
    deliverable_result = await db.execute(
        select(MyTrialDeliverable).where(MyTrialDeliverable.id == deliverable_id)
    )
    deliverable = deliverable_result.scalar_one_or_none()
    if not deliverable:
        return None

    trial_context_result = await db.execute(
        select(MyTrialDeliverableContext)
        .where(MyTrialDeliverableContext.deliverable_id == deliverable_id)
        .order_by(MyTrialDeliverableContext.id)
    )
    trial_contexts = trial_context_result.scalars().all()
    trial_info_parts = [
        tc.info_content for tc in trial_contexts if tc.info_content and tc.info_content.strip()
    ]

    my_trial_result = await db.execute(
        select(MyTrial).where(MyTrial.id == deliverable.trial_id)
    )
    my_trial = my_trial_result.scalar_one_or_none()

    org_result = await db.execute(select(Organization.name).where(Organization.id == org_id))
    org_name = org_result.scalars().first()

    trial_info = TrialInfo(
        deliverable_id=deliverable.id,
        deliverable_type=deliverable.deliverable_uq_id.value,
        protocol_uq_id=f"PROT-{deliverable.id}",
        trial_id=str(deliverable.trial_id),
        protocol_version_name=deliverable.deliverable_name,
        status=deliverable.status.value,
        tags=deliverable.tags or [],
        notes=deliverable.notes,
        trial_title=my_trial.trial_title if my_trial else None,
        conditions=my_trial.conditions or [] if my_trial else [],
        trial_info="\n\n".join(trial_info_parts) or None,
        organization_name=org_name,
    )
    return trial_info, int(deliverable.module_id)


async def get_section_contexts(
    db: AsyncSession,
    deliverable_id: int,
) -> List[SectionContext]:
    """Fetch all APPROVED current section versions for this deliverable."""
    result = await db.execute(
        select(
            StageContentAssociation.section_id,
            StageContent.content,
            MyTrialSection.section_name,
            MyTrialSection.section_type,
            MyTrialSection.sequence_order,
            MyTrialSection.section_uq_id,
        )
        .join(StageContent, StageContent.id == StageContentAssociation.content_id)
        .join(MyTrialSection, StageContentAssociation.section_id == MyTrialSection.id)
        .where(
            and_(
                MyTrialSection.deliverable_id == deliverable_id,
                StageContentAssociation.is_current == True,  # noqa: E712
            )
        )
        .order_by(MyTrialSection.sequence_order)
    )
    return [
        SectionContext(
            section_id=row.section_id,
            section_type=row.section_type,
            section_name=row.section_name,
            section_number=row.sequence_order,
            content=row.content,
            section_uq_id=row.section_uq_id,
        )
        for row in result.fetchall()
    ]


async def get_direct_section_contexts(
    db: AsyncSession,
    deliverable_id: int,
) -> List[SectionContext]:
    """Fetch all current direct-workflow content blocks for this deliverable.

    Sections with ``workflow_type = 'direct'`` store their content as ordered
    ``DirectContentBlock`` rows instead of ``StageContent``.  Each block has an
    optional ``title`` and a ``content`` body.  This helper serialises all
    current blocks for each such section into a single formatted string and
    returns them as ``SectionContext`` objects so downstream stages receive them
    identically to approval-workflow sections.
    """
    result = await db.execute(
        select(
            MyTrialSection.id.label("section_id"),
            MyTrialSection.section_type,
            MyTrialSection.section_name,
            MyTrialSection.sequence_order,
            MyTrialSection.section_uq_id,
            DirectContentBlock.title,
            DirectContentBlock.content,
            DirectContentBlock.sequence_order.label("block_order"),
        )
        .join(DirectContentBlock, DirectContentBlock.section_id == MyTrialSection.id)
        .where(
            and_(
                MyTrialSection.deliverable_id == deliverable_id,
                MyTrialSection.workflow_type == WorkflowType.DIRECT,
                DirectContentBlock.is_current == True,  # noqa: E712
            )
        )
        .order_by(MyTrialSection.sequence_order, DirectContentBlock.sequence_order)
    )
    rows = result.fetchall()

    # Group blocks by section, preserving section ordering
    from collections import OrderedDict
    sections_map: OrderedDict = OrderedDict()
    for row in rows:
        if row.section_id not in sections_map:
            sections_map[row.section_id] = {
                "section_type": row.section_type,
                "section_name": row.section_name,
                "section_number": row.sequence_order,
                "section_uq_id": row.section_uq_id,
                "blocks": [],
            }
        sections_map[row.section_id]["blocks"].append((row.title, row.content))

    contexts = []
    for section_id, meta in sections_map.items():
        block_parts = [
            f"## {title}\n{content}" if title else content
            for title, content in meta["blocks"]
        ]
        contexts.append(
            SectionContext(
                section_id=section_id,
                section_type=meta["section_type"],
                section_name=meta["section_name"],
                section_number=meta["section_number"],
                content="\n\n".join(block_parts),
                section_uq_id=meta.get("section_uq_id"),
            )
        )
    return contexts


# ============================================================================
# Internal helpers
# ============================================================================

async def _init_or_resume_job(
    *,
    db: AsyncSession,
    deliverable_id: int,
    job_id: Optional[int],
    job_type: AgentJobType,
) -> AgentJob:
    """Return the existing AgentJob (if job_id provided) or create a new PENDING one."""
    if job_id:
        result = await db.execute(select(AgentJob).where(AgentJob.id == job_id))
        job = result.scalar_one_or_none()
        if job:
            return job

    job = AgentJob(
        deliverable_id=deliverable_id,
        job_type=job_type,
        status=AgentJobStatus.PENDING,
        started_at=datetime.now(timezone.utc),
    )
    db.add(job)
    await db.flush()
    return job


async def _resolve_data_hub_template(db: AsyncSession, data_hub_id: int) -> str:
    """
    Return the S3 key stored in a MyTrialDataHub record.

    Data hub uploads always go to MediaBucketS3Storage (MEDIALIBRARY_BUCKET) via
    handler_my_trials_data_hub_add, so the s3_url field is always a media-library key.
    fill_document_template downloads from that bucket when given a str key, so we
    simply return the key here.

    Raises ValueError if the record does not exist.
    """
    result = await db.execute(select(MyTrialDataHub).where(MyTrialDataHub.id == data_hub_id))
    record = result.scalar_one_or_none()
    if not record:
        raise ValueError(f"Data hub record {data_hub_id} not found")
    logger.info("Using data hub template — id=%s s3_key=%s", data_hub_id, record.s3_url)
    return record.s3_url


async def _run_template_patch_stage(
    *,
    job: AgentJob,
    sections: Dict[str, Any],
    trial_info: TrialInfo,
    trial_id: int,
    module_id: int,
    deliverable_id: int,
    db: AsyncSession,
    data_hub_template_key: Optional[str] = None,
) -> str:
    """
    Assemble a RenderedDocument from the generated sections, resolve the DOCX
    template from S3, apply section patches, upload the result, and return
    the output S3 key.
    """
    from my_trials.generate.new_doc.doc_models import RenderedDocument, DocumentSectionContent
    from my_trials.generate.new_doc.stage_doc_filler import fill_document_template
    from my_trials.generate.util.template_resolver import resolve_template_key
    from common.media.storage import MediaBucketS3Storage

    # Build the RenderedDocument from generated section content
    ordered_sections: List[DocumentSectionContent] = [
        sec for sec in sections.values()
        if isinstance(sec, DocumentSectionContent)
    ]

    document = RenderedDocument(
        document_title=trial_info.trial_title,
        document_number=trial_info.protocol_uq_id,
        document_version=trial_info.protocol_version_name,
        sponsor=trial_info.organization_name,
        sections=ordered_sections,
    )

    s3_client = MediaBucketS3Storage()
    if data_hub_template_key is not None:
        # Template explicitly selected from the data hub — use it directly.
        template_key: str = data_hub_template_key
    else:
        template_key = await resolve_template_key(trial_info.deliverable_type, s3_client)

    loop = asyncio.get_event_loop()
    output_key: str = await loop.run_in_executor(
        None, lambda: fill_document_template(document, trial_id, template_key, deliverable_id, module_id)
    )
    return output_key


# ============================================================================
# Main pipeline entry point
# ============================================================================

async def run_new_doc_pipeline(
    *,
    deliverable_id: int,
    job_id: Optional[int] = None,
    user_id: int,
    org_id: int,
    template_s3_key: Optional[str] = None,
    conversation_id: Optional[int] = None,
) -> None:
    """
    Orchestrate the new-document generation pipeline.

    Stage 0  — Fetch protocol info + section contexts.
    Stage 1  — Planning (GenerateDocPlannerAgent).
    Stage 2  — Parallel section generation (DocSectionAgents, DB-driven).
    Stage 3  — Consistency review (map-reduce, LLM-identified pairs).
    Stage 4  — Template patch (fill DOCX → upload to S3).

    The pipeline pauses at Stage 1 when the planner raises questions_for_user
    and no answers are stored yet.  Call :func:`resume_with_answers` to
    continue from Stage 2 once the user has replied.
    """
    from my_trials._util.utils_knowledge_base import KnowledgeBaseService
    from my_trials.generate.new_doc.stage_planner import run_planning_stage
    from my_trials.generate.new_doc.stage_section_generator import run_section_generation_stage
    from my_trials.generate.new_doc.stage_consistency_review import run_consistency_review

    _job_id: Optional[int] = None
    event_writer: Optional[PipelineEventWriter] = None
    try:
        # ── Stage 0: data fetch + job init (short session) ───────────────────
        async with get_multi_db_session("portal") as db:
            result = await get_trial_information(db, deliverable_id, org_id)
            if not result:
                raise ValueError(f"Trial not found for deliverable {deliverable_id}")
            trial_info, module_id = result

            trial_id = int(trial_info.trial_id)
            section_contexts = await get_section_contexts(db, deliverable_id)
            direct_contexts = await get_direct_section_contexts(db, deliverable_id)
            section_contexts = section_contexts + direct_contexts

            job = await _init_or_resume_job(
                db=db,
                deliverable_id=deliverable_id,
                job_id=job_id,
                job_type=AgentJobType.GENERATE_NEW_DOC,
            )
            await db.commit()
            _job_id = job.id
            user_answers = (job.result or {}).get("user_answers")
            saved_template_key = (job.result or {}).get("template_s3_key")
            # If user_answers are present this is a resume — planning was already
            # done and the frontend previously saw progress_pct=15. Use that as
            # the HWM floor so the progress bar never regresses on resume.
            last_progress_pct = 15 if user_answers else 0

        event_writer = PipelineEventWriter(
            org_id=org_id, user_id=user_id, job_id=_job_id,
            action="my_trials_deliverables_generate_doc",
            conversation_id=conversation_id,
            min_progress_pct=last_progress_pct,
        )
        await event_writer.emit(event_type="generation_started", deliverable_id=deliverable_id)

        # ── Stage 1: planning (short session) ────────────────────────────────
        async with get_multi_db_session("portal") as db:
            job = await db.get(AgentJob, _job_id)
            job.status = AgentJobStatus.PLANNING
            job.current_stage = AgentJobStepStage.PLANNING
            await db.commit()

            kb_service = KnowledgeBaseService(db, deliverable_id=deliverable_id)
            plan = await run_planning_stage(
                job=job,
                trial_id=trial_id,
                org_id=org_id,
                user_id=user_id,
                trial_info=trial_info,
                section_contexts=section_contexts,
                db=db,
                kb_service=kb_service,
                event_writer=event_writer,
                user_answers=user_answers,
                conversation_id=conversation_id,
            )

            if plan.questions_for_user and not user_answers:
                job.status = AgentJobStatus.AWAITING_USER
                job.plan = plan.model_dump()
                await db.commit()
                await event_writer.emit(event_type="awaiting_user", questions=plan.questions_for_user)
                return

        # ── Stage 2: section generation (short session for orchestration;
        #    each section opens its own session internally) ────────────────────
        async with get_multi_db_session("portal") as db:
            job = await db.get(AgentJob, _job_id)
            job.status = AgentJobStatus.IN_PROGRESS
            job.current_stage = AgentJobStepStage.SECTION_GENERATE
            await db.commit()

            kb_service = KnowledgeBaseService(db, deliverable_id=deliverable_id)
            sections = await run_section_generation_stage(
                job=job,
                trial_id=trial_id,
                org_id=org_id,
                user_id=user_id,
                plan=plan,
                trial_info=trial_info,
                section_contexts=section_contexts,
                db=db,
                kb_service=kb_service,
                event_writer=event_writer,
                user_answers=user_answers,
                conversation_id=conversation_id,
            )

        # ── Stage 3: consistency review (short session) ──────────────────────
        async with get_multi_db_session("portal") as db:
            job = await db.get(AgentJob, _job_id)
            job.status = AgentJobStatus.REVIEWING
            job.current_stage = AgentJobStepStage.CONSISTENCY_REVIEW
            await db.commit()

            reviewed_sections = await run_consistency_review(
                job=job,
                sections=sections,
                db=db,
                event_writer=event_writer,
                deliverable_id=deliverable_id,
            )

        # ── Stage 4: template patch + done (short session) ───────────────────
        await event_writer.emit(
            event_type="generation_job_status",
            stage="template_patching",
            progress_pct=90,
        )
        async with get_multi_db_session("portal") as db:
            job = await db.get(AgentJob, _job_id)
            job.current_stage = AgentJobStepStage.TEMPLATE_PATCH
            await db.commit()

            resolved_template_key: Optional[str] = template_s3_key or saved_template_key

            output_key = await _run_template_patch_stage(
                job=job,
                sections=reviewed_sections,
                trial_info=trial_info,
                trial_id=trial_id,
                module_id=module_id,
                deliverable_id=deliverable_id,
                db=db,
                data_hub_template_key=resolved_template_key,
            )

            # ── Done ─────────────────────────────────────────────────────────
            job.status = AgentJobStatus.COMPLETED
            job.completed_at = datetime.now(timezone.utc)
            job.result = {**(job.result or {}), "output_s3_key": output_key}

            # Save generated document to the data hub
            output_filename = output_key.rsplit("/", 1)[-1]
            content_hash = hashlib.sha256(output_key.encode()).hexdigest()
            data_hub_entry = MyTrialDataHub(
                trial_id=trial_id,
                source_id_hash=hashlib.sha256(f"generated:{deliverable_id}:{output_key}".encode()).hexdigest(),
                s3_url=output_key,
                source_content_hash=content_hash,
                title=f"Generated document — {trial_info.protocol_version_name}",
                file_name=output_filename,
                file_type="docx",
                category="Regulatory Document",
                source="System",
            )
            db.add(data_hub_entry)
            await db.flush()
            db.add(MyTrialDataHubAssociations(
                data_hub_id=data_hub_entry.id,
                trial_id=trial_id,
                module_id=module_id,
                deliverable_id=deliverable_id,
            ))
            await db.commit()

        await event_writer.emit(event_type="generation_job_status", stage="complete", progress_pct=100)
        await event_writer.emit(
            event_type="generation_complete", deliverable_id=deliverable_id,
            s3_key=output_key,
            file_path=settings.s3_key_to_medialibrary_url(output_key) if output_key else None,
        )
        await event_writer.clear_buffer()

        if conversation_id:
            from my_trials._util.utils_conversation_summary import trigger_background_summarization
            trigger_background_summarization(deliverable_id, conversation_id, section_id=None)

    except Exception as exc:
        logger.error(
            "New-doc pipeline failed for deliverable %s: %s",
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
            if event_writer:
                await event_writer.emit(event_type="generation_error", error=str(exc))
                await event_writer.clear_buffer()
        except Exception:
            pass
        raise


async def resume_with_answers(
    *,
    job_id: int,
    answers: Dict[str, Any],
    user_id: int,
    org_id: int,
    conversation_id: Optional[int] = None,
) -> None:
    """
    Persist user answers for a paused AWAITING_USER job and re-run the pipeline
    from Stage 2.

    Called by the orchestrator tool when the user submits answers to the
    questions_for_user prompt raised by the planning stage.
    """
    async with get_multi_db_session("portal") as db:
        result = await db.execute(select(AgentJob).where(AgentJob.id == job_id))
        job = result.scalar_one_or_none()
        if not job:
            raise ValueError(f"Job {job_id} not found")

        job.result = {**(job.result or {}), "user_answers": answers}
        job.status = AgentJobStatus.IN_PROGRESS
        _deliverable_id = job.deliverable_id
        await db.commit()

    await run_new_doc_pipeline(
        deliverable_id=_deliverable_id,
        job_id=job_id,
        user_id=user_id,
        org_id=org_id,
        conversation_id=conversation_id,
    )


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    req = RunNewDocPipelineForm(
        deliverable_id=42,
        job_id=None,
        user_id=1,
        org_id=1,
        data_hub_id=21,
    )

    result = test_handler(handler, req, stage='dev', db='t')
    print(result)
