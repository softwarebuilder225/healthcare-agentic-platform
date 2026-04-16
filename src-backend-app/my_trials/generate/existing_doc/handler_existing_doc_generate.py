"""
Existing Document Generation Pipeline — Orchestrator.

Stages
------
0: Job initialisation / resume
1: Existing-doc planning agent → ExistingDocPlan  (always pauses for user input)
2: User confirms replacements via REST  PATCH /generate/{job_id}/answer
3: Conflict detection → uncertain_fields per section
4: Selective template patching → S3 key

Entry point: ``run_existing_doc_pipeline()``
Called by: ``_agents/_runtime/generate/generate_orchestrator_tools._run_existing_doc_bg``

Resume: ``run_existing_doc_pipeline(job_id=existing_id, ...)``
        Called after the user submits answers via the orchestrator tool.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
from datetime import datetime, timezone
from io import BytesIO
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from common.db.multi_db_session import get_multi_db_session

from common.sqlalchemy_models.my_trials._agent.enum import (
    AgentJobStatus,
    AgentJobStepStage,
    AgentJobStepStatus,
    AgentJobType,
)
from common.sqlalchemy_models.my_trials._agent.generate import AgentJob, AgentJobStep
from common.sqlalchemy_models.my_trials._main.data_hub import MyTrialDataHub, MyTrialDataHubAssociations
from common.utils.config_settings import get_settings
from my_trials._util.pipeline_event_writer import PipelineEventWriter
from my_trials._util.utils_knowledge_base import KnowledgeBaseService
from my_trials.generate.new_doc.handler_doc_generate import (
    TrialInfo,
    SectionContext,
    get_trial_information,
    get_section_contexts,
    get_direct_section_contexts,
)

logger = logging.getLogger(__name__)
settings = get_settings()



# ============================================================================
# Request form
# ============================================================================

class RunExistingDocPipelineForm(BaseModel):
    """Request form for the existing-document surgical-replacement pipeline."""
    deliverable_id: int = Field(..., description="Deliverable to patch")
    data_hub_id: int = Field(..., description="Data hub record ID whose S3 document is used as the existing DOCX to patch")
    job_id: Optional[int] = Field(None, description="Existing job ID to resume (None = start fresh)")
    user_id: int
    org_id: int


# ============================================================================
# Testable entry point
# ============================================================================

async def handler(
    form: RunExistingDocPipelineForm,
    db_t: AsyncSession,
) -> None:
    """
    Testable entry point.  Called with ``db='t'`` via ``test_handler``.
    """
    from sqlalchemy import select as sa_select
    dh_result = await db_t.execute(sa_select(MyTrialDataHub).where(MyTrialDataHub.id == form.data_hub_id))
    dh_record = dh_result.scalar_one_or_none()
    if not dh_record:
        raise ValueError(f"Data hub record {form.data_hub_id} not found")

    await run_existing_doc_pipeline(
        deliverable_id=form.deliverable_id,
        uploaded_s3_key=dh_record.s3_url,
        job_id=form.job_id,
        user_id=form.user_id,
        org_id=form.org_id,
        data_hub_id=form.data_hub_id,
    )


# ============================================================================
# Main pipeline entry point
# ============================================================================

async def run_existing_doc_pipeline(
    *,
    deliverable_id: int,
    uploaded_s3_key: str,
    job_id: Optional[int] = None,
    user_id: int,
    org_id: int,
    data_hub_id: Optional[int] = None,
    conversation_id: Optional[int] = None,
) -> None:
    """
    Orchestrate the existing-document surgical-replacement pipeline.

    On first call: stages 0 + 1 run, then job pauses for user confirmation.
    On resume (job_id provided, status=AWAITING_USER with answers set):
      stages 3 + 4 run.
    """
    _job_id: Optional[int] = None
    event_writer: Optional[PipelineEventWriter] = None
    try:
        # ── Stage 0: init + data fetch (short session) ───────────────────────
        async with get_multi_db_session("portal") as db:
            job = await _init_or_resume_job(
                deliverable_id=deliverable_id,
                job_id=job_id,
                uploaded_s3_key=uploaded_s3_key,
                db=db,
                user_id=user_id,
                org_id=org_id,
            )
            await db.commit()
            _job_id = job.id
            _job_status = job.status.value
            _job_plan = job.plan if isinstance(job.plan, dict) else {}
            _job_result = dict(job.result or {})
            last_progress_pct = 0  # will be raised by completed_stages check below

            result = await get_trial_information(db, deliverable_id, org_id)
            if not result:
                raise ValueError(f"Trial not found for deliverable {deliverable_id}")
            trial_info, module_id = result
            section_contexts = await get_section_contexts(db, deliverable_id)
            direct_contexts = await get_direct_section_contexts(db, deliverable_id)
            section_contexts = section_contexts + direct_contexts

            _steps_result = await db.execute(
                select(AgentJobStep).where(AgentJobStep.job_id == _job_id)
            )
            completed_stages = {
                step.stage
                for step in _steps_result.scalars().all()
                if step.status == AgentJobStepStatus.COMPLETED
            }

        # Derive the resume checkpoint from completed stages — more reliable than
        # last_progress_pct stored in job.result (which may be absent on older jobs).
        # Take the max so the HWM only moves forward.
        if AgentJobStepStage.TEMPLATE_PATCH in completed_stages:
            last_progress_pct = max(last_progress_pct, 100)
        elif AgentJobStepStage.CONSISTENCY_REVIEW in completed_stages:
            last_progress_pct = max(last_progress_pct, 88)
        elif AgentJobStepStage.PLANNING in completed_stages:
            last_progress_pct = max(last_progress_pct, 20)

        event_writer = PipelineEventWriter(
            org_id=org_id, user_id=user_id, job_id=_job_id,
            action="my_trials_deliverables_generate_existing_doc",
            conversation_id=conversation_id,
            min_progress_pct=last_progress_pct,
        )
        await event_writer.emit(
            event_type="generation_job_status",
            content="Initialising existing document pipeline",
            status=_job_status,
            stage="initialising",
            progress_pct=0,
            can_resume=True,
        )

        # ── Stage 1: Planning (short session) ────────────────────────────────
        if AgentJobStepStage.PLANNING not in completed_stages:
            async with get_multi_db_session("portal") as db:
                from my_trials.generate.existing_doc.agent_existing_doc_planner import (
                    run_existing_doc_planning_stage,
                )
                job = await db.get(AgentJob, _job_id)
                job.status = AgentJobStatus.PLANNING
                job.current_stage = AgentJobStepStage.PLANNING
                await db.commit()

                ctx_s3_key = uploaded_s3_key or _job_result.get("uploaded_s3_key", "")
                kb_service = KnowledgeBaseService(db, deliverable_id)

                plan = await run_existing_doc_planning_stage(
                    job=job,
                    trial_id=trial_info.trial_id,
                    org_id=org_id,
                    user_id=user_id,
                    trial_info=trial_info,
                    section_contexts=section_contexts,
                    uploaded_s3_key=ctx_s3_key,
                    db=db,
                    kb_service=kb_service,
                    event_writer=event_writer,
                    conversation_id=conversation_id,
                )
                job.plan = plan.model_dump()
                job.result = {**(job.result or {}), "uploaded_s3_key": ctx_s3_key}
                job.status = AgentJobStatus.AWAITING_USER
                await db.commit()

            await event_writer.emit(
                event_type="generation_question",
                content="Proposed replacements ready for review",
                questions=plan.questions_for_user,
            )
            return  # always pause — user must confirm replacements

        # ── Stage 2: Load confirmed replacements (no DB needed) ──────────────
        from _agents._runtime.generate.generate_existing_doc_agent import ExistingDocPlan

        plan = ExistingDocPlan(**_job_plan)
        user_answers: Dict[str, Any] = _job_result.get("user_answers", {})
        confirmed = _apply_user_answers(plan, user_answers)

        if not confirmed:
            async with get_multi_db_session("portal") as db:
                job = await db.get(AgentJob, _job_id)
                job.status = AgentJobStatus.COMPLETED
                job.completed_at = datetime.now(timezone.utc)
                await db.commit()
            await event_writer.emit(
                event_type="generation_complete",
                content="No replacements confirmed by user",
                s3_key=None,
                sections_patched=0,
                message="No replacements confirmed by user.",
            )
            return

        # ── Stage 3: Conflict detection (short session) ─────────────────────
        uploaded_s3_key_for_patch = _job_result.get("uploaded_s3_key", uploaded_s3_key)
        if AgentJobStepStage.CONSISTENCY_REVIEW not in completed_stages:
            from my_trials.generate.existing_doc.conflict_detector import detect_conflicts

            existing_text_map = await _extract_section_texts_from_doc(uploaded_s3_key_for_patch)
            new_text_map = {sc.section_type.value: sc.content for sc in section_contexts}

            uncertain_by_section = await detect_conflicts(
                confirmed_replacements=confirmed,
                existing_text_by_section=existing_text_map,
                new_text_by_section=new_text_map,
            )

            await event_writer.emit(
                event_type="generation_job_status",
                stage="conflict_detection",
                progress_pct=50,
            )
            async with get_multi_db_session("portal") as db:
                job = await db.get(AgentJob, _job_id)
                job.result = {**(job.result or {}), "uncertain_by_section": uncertain_by_section}
                step = AgentJobStep(
                    job_id=_job_id,
                    stage=AgentJobStepStage.CONSISTENCY_REVIEW,
                    step_name="conflict_detection",
                    step_index=10,
                    status=AgentJobStepStatus.COMPLETED,
                    started_at=datetime.now(timezone.utc),
                    completed_at=datetime.now(timezone.utc),
                    output_data=uncertain_by_section,
                )
                db.add(step)
                await db.commit()
        else:
            uncertain_by_section = _job_result.get("uncertain_by_section", {})

        # ── Stage 4: Selective patching (short session) ─────────────────────
        await event_writer.emit(
            event_type="generation_job_status",
            stage="template_patching",
            progress_pct=75,
        )
        if AgentJobStepStage.TEMPLATE_PATCH not in completed_stages:
            async with get_multi_db_session("portal") as db:
                job = await db.get(AgentJob, _job_id)
                await _run_selective_patch_stage(
                    job=job,
                    confirmed_replacements=confirmed,
                    uncertain_by_section=uncertain_by_section,
                    uploaded_s3_key=uploaded_s3_key_for_patch,
                    section_contexts=section_contexts,
                    trial_info=trial_info,
                    module_id=module_id,
                    deliverable_id=deliverable_id,
                    db=db,
                    event_writer=event_writer,
                )

                # Save output to data hub
                output_s3_key: Optional[str] = (job.result or {}).get("output_s3_key")
                if output_s3_key:
                    trial_id = int(trial_info.trial_id)
                    output_filename = output_s3_key.rsplit("/", 1)[-1]
                    source_doc_name = uploaded_s3_key_for_patch.rsplit("/", 1)[-1]

                    from common.media.storage import MediaBucketS3Storage
                    def _hash_doc() -> str:
                        doc_bytes = MediaBucketS3Storage().download(output_s3_key)
                        return hashlib.sha256(doc_bytes or b"").hexdigest()
                    content_hash = await asyncio.get_event_loop().run_in_executor(None, _hash_doc)

                    existing_dh = await db.execute(
                        select(MyTrialDataHub).where(
                            MyTrialDataHub.trial_id == trial_id,
                            MyTrialDataHub.source_content_hash == content_hash,
                        )
                    )
                    if existing_dh.scalar_one_or_none() is None:
                        data_hub_entry = MyTrialDataHub(
                            trial_id=trial_id,
                            source_id_hash=hashlib.sha256(f"patched:{deliverable_id}:{output_s3_key}".encode()).hexdigest(),
                            s3_url=output_s3_key,
                            source_content_hash=content_hash,
                            title=f"Patched document — {source_doc_name}",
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

        await event_writer.clear_buffer()

        if conversation_id:
            from my_trials._util.utils_conversation_summary import trigger_background_summarization
            trigger_background_summarization(deliverable_id, conversation_id, section_id=None)

    except Exception as exc:
        logger.error("Existing-doc pipeline failed: %s", exc, exc_info=True)
        if _job_id is not None:
            try:
                async with get_multi_db_session("portal") as db:
                    job = await db.get(AgentJob, _job_id)
                    if job:
                        job.status = AgentJobStatus.FAILED
                        job.result = {**(job.result or {}), "error": str(exc)}
                        await db.commit()
            except Exception:
                pass
        if event_writer:
            await event_writer.emit(
                event_type="generation_error",
                content=f"Generation failed: {exc}",
                error=str(exc),
            )
            await event_writer.clear_buffer()


# ============================================================================
# Stage 0: Job init / resume
# ============================================================================

async def _init_or_resume_job(
    *,
    deliverable_id: int,
    job_id: Optional[int],
    uploaded_s3_key: str,
    db: AsyncSession,
    user_id: int,
    org_id: int,
) -> AgentJob:
    if job_id:
        result = await db.execute(select(AgentJob).where(AgentJob.id == job_id))
        job = result.scalar_one_or_none()
        if not job:
            raise ValueError(f"AgentJob {job_id} not found")
        logger.info("Resuming existing-doc job %s", job.id)
    else:
        job = AgentJob(
            deliverable_id=deliverable_id,
            job_type=AgentJobType.PATCH_EXISTING_DOC,
            status=AgentJobStatus.PLANNING,
            started_at=datetime.now(timezone.utc),
            result={"uploaded_s3_key": uploaded_s3_key},
        )
        db.add(job)
        await db.flush()
        logger.info("Created existing-doc job %s for deliverable %s", job.id, deliverable_id)

    return job


# ============================================================================
# Helpers
# ============================================================================

def _apply_user_answers(
    plan,
    user_answers: Dict[str, Any],
) -> List[dict]:
    """
    Filter ``plan.proposed_replacements`` to only those the user confirmed.

    ``user_answers`` is keyed by section_type with value "confirm" / "reject".
    If a key is absent, default to rejecting — explicit confirmation is required
    to replace content in an existing document.
    """
    confirmed = []
    for r in plan.proposed_replacements:
        answer = user_answers.get(r.section_type, "reject")
        if str(answer).lower() in ("confirm", "yes", "true", "1"):
            confirmed.append(r.model_dump() if hasattr(r, "model_dump") else r)
    return confirmed


async def _extract_section_texts_from_doc(s3_key: str) -> Dict[str, str]:
    """
    Very lightweight: download the uploaded doc, return the full text under
    a synthetic key ``"all"`` and an empty dict otherwise.
    In a future iteration this could use heading-based splitting.
    """
    try:
        from common.media.storage import MediaBucketS3Storage
        from docx import Document

        def _do():
            sc = MediaBucketS3Storage()
            doc_bytes = sc.download(s3_key)
            if not doc_bytes:
                return {}
            doc = Document(BytesIO(doc_bytes))
            return {"all": "\n".join(p.text for p in doc.paragraphs if p.text.strip())}

        return await asyncio.get_event_loop().run_in_executor(None, _do)
    except Exception as exc:
        logger.warning("Could not extract section texts from uploaded doc: %s", exc)
        return {}


async def _run_selective_patch_stage(
    *,
    job: AgentJob,
    confirmed_replacements: List[dict],
    uncertain_by_section: Dict[str, List[str]],
    uploaded_s3_key: str,
    section_contexts: List[SectionContext],
    trial_info: TrialInfo,
    module_id: int,
    deliverable_id: int,
    db: AsyncSession,
    event_writer: PipelineEventWriter,
) -> None:
    """
    Download the uploaded doc, apply patches only for confirmed sections,
    and upload the result to S3.
    """
    step = AgentJobStep(
        job_id=job.id,
        stage=AgentJobStepStage.TEMPLATE_PATCH,
        step_name="selective_patching",
        step_index=20,
        status=AgentJobStepStatus.IN_PROGRESS,
        started_at=datetime.now(timezone.utc),
    )
    db.add(step)
    await db.commit()  # flush + commit: release FK KEY SHARE lock on agent_jobs before S3/DOCX operations

    await event_writer.emit(
        event_type="generation_stage_start",
        content="Template patching stage started",
        stage="template_patching",
    )

    try:
        import re as _re
        from my_trials.generate.new_doc.stage_doc_filler import fill_document_template, SURGICAL_REPLACE_SYSTEM_PROMPT
        from my_trials.generate.new_doc.doc_models import RenderedDocument, DocumentSectionContent, SubSection, Para

        def _has_meaningful_content(content: Optional[str]) -> bool:
            """Return True only when content has actual text beyond HTML/whitespace."""
            if not content:
                return False
            return bool(_re.sub(r"<[^>]+>", "", content).strip())

        def _parse_subsections(content: str) -> list[SubSection]:
            """
            Split markdown content on ## headings into SubSection objects.
            Each ## heading becomes a SubSection with its body as a single Para.
            Content before the first ## heading (if any) is treated as an
            untitled subsection. Falls back to a single subsection when there
            are no ## headings.
            """
            # Split on full heading lines so the title is not duplicated in the body
            parts = _re.split(r"(?m)^#{1,3}\s+.+\n?", content)
            headings = _re.findall(r"(?m)^#{1,3}\s+(.+)", content)

            subsections: list[SubSection] = []
            # parts[0] is text before the first heading (often empty)
            if parts[0].strip():
                subsections.append(SubSection(paragraphs=[Para(content=parts[0].strip())]))

            for title, body in zip(headings, parts[1:]):
                body = body.strip()
                subsections.append(SubSection(
                    title=title.strip(),
                    paragraphs=[Para(content=body)] if body else [],
                ))

            if not subsections:
                subsections = [SubSection(paragraphs=[Para(content=content)])]
            return subsections

        # Build section content objects for patching.
        # Only include sections that have actual content — empty sections pollute
        # the classifier catalogue and cause it to return zero matches.
        #
        # For sections with multiple ## subsections (e.g. general_information with
        # Dosing, Medication, Safety …) each subsection becomes its own
        # DocumentSectionContent using the subsection title as section_name.
        # This mirrors the normal pipeline where each section has a meaningful,
        # classifiable name, so the semantic classifier can map template headings
        # to individual topics rather than a single generic "General Information".
        #
        # We restrict patching to confirmed sections only.  The planning agent may
        # store either DB enum values or uploaded-doc heading text in section_type,
        # so we match on two passes: (1) exact section_type.value match, then
        # (2) case-insensitive section_name match against section_title.  If no
        # confirmed section maps to a DB record we fall back to all non-empty
        # sections so the pipeline degrades gracefully rather than silently.
        uncertain = uncertain_by_section  # short alias

        # Build lookup sets from confirmed replacements for fast matching.
        confirmed_type_keys = {r["section_type"].lower() for r in confirmed_replacements}
        confirmed_title_keys = {r.get("section_title", "").lower() for r in confirmed_replacements if r.get("section_title")}

        def _is_confirmed_section(sc) -> bool:
            if sc.section_type.value.lower() in confirmed_type_keys:
                return True
            if sc.section_name.lower() in confirmed_title_keys:
                return True
            return False

        confirmed_contexts = [sc for sc in section_contexts if _has_meaningful_content(sc.content) and _is_confirmed_section(sc)]
        # Graceful fallback: if identifier mismatch left us with nothing, include
        # all non-empty sections so the stage doesn't silently produce a blank doc.
        contexts_for_patching = confirmed_contexts if confirmed_contexts else [
            sc for sc in section_contexts if _has_meaningful_content(sc.content)
        ]
        if not confirmed_contexts:
            logger.warning(
                "_run_selective_patch_stage: could not map confirmed replacements to DB sections "
                "(confirmed keys: %s) — falling back to all non-empty sections",
                confirmed_type_keys | confirmed_title_keys,
            )

        ordered_sections: list[DocumentSectionContent] = []
        for sc in contexts_for_patching:
            if not _has_meaningful_content(sc.content):
                continue

            subsections = _parse_subsections(sc.content)
            named = [ss for ss in subsections if ss.title]

            if named:
                # Expand: one DocumentSectionContent per titled subsection so the
                # classifier can match each topic independently.
                for ss in named:
                    sub_sec = DocumentSectionContent(
                        section_title=ss.title,
                        section_name=ss.title,
                        subsections=[ss],
                    )
                    sub_sec.uncertain_fields = uncertain.get(sc.section_type.value, [])
                    ordered_sections.append(sub_sec)
            else:
                # No ## headings — treat as a single section the normal way.
                sec = DocumentSectionContent(
                    section_title=sc.section_name,
                    section_name=sc.section_name,
                    subsections=subsections,
                )
                sec.uncertain_fields = uncertain.get(sc.section_type.value, [])
                ordered_sections.append(sec)

        document = RenderedDocument(
            document_title=trial_info.trial_title or "Clinical Trial Protocol",
            document_number=trial_info.protocol_uq_id,
            document_version=trial_info.protocol_version_name,
            sponsor=trial_info.organization_name or "Sponsor",
            sections=ordered_sections,
        )

        # The uploaded document (from the data hub) is the template to patch into.
        # No separate S3 template lookup is needed — we patch the existing file in-place.
        template_key = uploaded_s3_key

        output_s3_key = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: fill_document_template(
                document,
                trial_info.trial_id,
                template_key,
                deliverable_id,
                module_id,
                skip_metadata_only_sections=True,
                system_prompt_override=SURGICAL_REPLACE_SYSTEM_PROMPT,
            ),
        )

        job.status = AgentJobStatus.COMPLETED
        job.result = {**(job.result or {}), "output_s3_key": output_s3_key}
        job.completed_at = datetime.now(timezone.utc)

        step.status = AgentJobStepStatus.COMPLETED
        step.output_data = {"output_s3_key": output_s3_key}
        step.completed_at = datetime.now(timezone.utc)
        await db.flush()

        await event_writer.emit(event_type="generation_job_status", stage="complete", progress_pct=100)
        await event_writer.emit(
            event_type="generation_complete",
            content=f"Document patched — {len(confirmed_replacements)} section(s) updated",
            s3_key=output_s3_key,
            file_path=settings.s3_key_to_medialibrary_url(output_s3_key),
            sections_patched=len(confirmed_replacements),
        )

    except Exception as exc:
        step.status = AgentJobStepStatus.FAILED
        step.error_message = str(exc)
        step.completed_at = datetime.now(timezone.utc)
        await db.flush()
        raise


if __name__ == "__main__":
    from common.utils.utils_test import test_handler

    req = RunExistingDocPipelineForm(
        deliverable_id=18,
        data_hub_id=21,
        job_id=None,
        user_id=33,
        org_id=1,
    )

    result = test_handler(handler, req, stage='dev', db='t')
    print(result)
