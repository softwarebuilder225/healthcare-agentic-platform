# Regulatory Document Generation — Developer Guide

> **Scope:** Agentic pipeline that generates or surgically patches a clinical trial protocol DOCX using Pydantic AI agents, extended thinking (Claude 3.5 Sonnet via Bedrock), knowledge-base retrieval, and consistency review.

---

## Table of Contents
1. [Prerequisites](#1-prerequisites)
2. [How to Trigger the Pipeline](#2-how-to-trigger-the-pipeline)
3. [New Document Pipeline — Full Sequence](#3-new-document-pipeline--full-sequence)
4. [Existing Document Pipeline — Full Sequence](#4-existing-document-pipeline--full-sequence)
5. [Pausing & Resuming (user input)](#5-pausing--resuming-user-input)
6. [Job Status Polling](#6-job-status-polling)
7. [WebSocket Event Reference](#7-websocket-event-reference)
8. [File Map](#8-file-map)
9. [Validation Pipeline — Full Sequence](#9-validation-pipeline--full-sequence)

---

## 1. Prerequisites

```bash
# All DB migrations must be applied first
STAGE=dev alembic upgrade head

# S3 must have at least one of:
#   templates/{trial_id}/protocol_template.docx  (trial-specific)
#   templates/protocol_template_default.docx     (global fallback)

# Each deliverable needs at least one APPROVED SectionContentVersion per section type
```

---

## 2. How to Trigger the Pipeline

### Option A — Chat Orchestrator (primary, recommended)

The `generate_document_orchestrator` is a hybrid conversational agent that guides users through document generation via a chat interface. It uses internal tools to trigger pipelines:

- `trigger_new_document_generation(data_hub_id)` — starts a new-doc pipeline
- `trigger_existing_document_update(data_hub_id)` — starts an existing-doc pipeline
- `check_generation_status(job_id)` — checks pipeline progress
- `submit_generation_answers(job_id, answers)` — submits user answers to paused jobs

The orchestrator is registered as a virtual section (`kscribe_generate_document_orchestrator`) and runs through the standard chat WebSocket flow (`my_trials_deliverables_send_chat`).

**Flow:** User opens generate page → chat loads → orchestrator presents options → user picks flow → attaches files from Data Hub → orchestrator triggers pipeline → progress reported in chat.

See `DOC_GENERATION_UX_GUIDE.md` for the full frontend implementation guide.

There are no separate REST or WebSocket entry points for generation. The orchestrator's tools handle job creation, status checks, and answer submission internally.

---

## 3. New Document Pipeline — Full Sequence

```
generate_orchestrator_tools.trigger_new_document_generation()
        │
        │  creates AgentJob (status=PENDING) immediately
        │
        ▼
handler_doc_generate.run_new_doc_pipeline()
        │
        ├── STAGE 0: Data fetch
        │       get_protocol_information()        ← queries my_trials.my_trial_deliverables
        │       get_section_contexts()            ← queries APPROVED SectionContentVersion rows
        │       AgentJob created / resumed        ← my_trials.agent_jobs
        │
        ├── STAGE 1: Planning  (status → PLANNING)
        │       stage_planner.run_planning_stage()
        │           └── GenerateDocPlannerAgent.run()             ← _agents/_runtime/generate/generation_planner.py
        │               ├── Claude 3.5 Sonnet (Bedrock, extended thinking)
        │               ├── tool: search_knowledge_base          ← KnowledgeBaseService
        │               └── returns GenerationPlan
        │                     .section_strategies[]  — action per section (DB-driven)
        │                     .questions_for_user[]  — if non-empty → PAUSE
        │       AgentJobStep persisted (stage=PLANNING, thinking_steps=<JSON>)
        │
        │   ⚠ If questions_for_user is non-empty and no user_answers in job.result:
        │       status → AWAITING_USER
        │       WebSocket event: "awaiting_user" with questions list
        │       ── PIPELINE PAUSES HERE ──
        │
        ├── STAGE 2: Section generation  (status → IN_PROGRESS)
        │       stage_section_generator.run_section_generation_stage()
        │           Section agents resolved dynamically from DB:
        │             SectionAgentSettings JOIN AgentMaster → agent_type per section_id
        │
        │           action = "copy_from_db"
        │               → take content directly from SectionContext (no LLM call)
        │
        │           action = "flag_for_review"
        │               → generate via LLM + mark all fields uncertain
        │
        │           action = "generate_fresh"
        │               → GenerateDocAgent(agent_type).run()  ← _agents/_runtime/generate/generate_doc_agent.py
        │                   ├── Claude 3.5 Sonnet (extended thinking, budget_tokens=8000)
        │                   ├── tool: search_knowledge_base
        │                   ├── tool: validate_section_quality
        │                   └── returns DocumentSectionContent (generic)
        │               All sections run concurrently via asyncio.gather()
        │
        │           AgentJobStep persisted per section (stage=SECTION_GENERATE)
        │
        ├── STAGE 3: Consistency review  (status → REVIEWING)
        │       stage_consistency_review.run_consistency_review()
        │           Phase A (parallel): _extract_commitments() per section
        │               ← Claude Haiku 3.5 via Bedrock (fast/cheap)
        │           Phase B (single): _reduce_consistency_check()
        │               ← Claude 3.5 Sonnet
        │               → ConsistencyReport with issues[]
        │           Phase C (targeted): _adjacency_deepdive() for error-severity pairs
        │               Pairs identified dynamically by LLM from available section names
        │           Inconsistent fields → appended to section.uncertain_fields
        │           AgentJobStep persisted (stage=CONSISTENCY_REVIEW)
        │
        └── STAGE 4: Template patch  (status → COMPLETED)
                _run_template_patch_stage()
                    ├── resolve_template_key()         ← util/template_resolver.py
                    │     1. templates/{trial_id}/protocol_template.docx
                    │     2. templates/protocol_template_default.docx  (fallback)
                    │     3. build_fallback_template()  (programmatic, last resort)
                    ├── Builds RenderedDocument from sections + protocol metadata
                    ├── fill_document_template()       ← new_doc/stage_doc_filler.py
                    │     ├── download template from S3
                    │     ├── LLM semantic classifier maps template headings → section names
                    │     ├── per-section LLM patches run in parallel
                    │     ├── fill_header_footer()     ← doc_header_footer_filler.py
                    │     └── uncertain fields → yellow DOCX highlight (_inject_yellow_highlight)
                    └── upload patched DOCX to S3
                        job.result["output_s3_key"] = "<s3 key>"
                        WebSocket event: "generation_complete" with s3_key
```

---

## 4. Existing Document Pipeline — Full Sequence

```
generate_orchestrator_tools.trigger_existing_document_update()
    (registered via register_generate_tools() on generate_document_orchestrator)
        │
        ▼
handler_existing_doc_generate.run_existing_doc_pipeline()
        │
        ├── STAGE 0: Job init / resume   ← AgentJob (type=PATCH_EXISTING_DOC)
        │
        ├── STAGE 1: Planning  (status → PLANNING)
        │       agent_existing_doc_planner.run_existing_doc_planning_stage()
        │           ├── _extract_docx_text()  — downloads uploaded DOCX from S3, extracts plain text
        │           └── GenerateExistingDocAgent.run()   ← _agents/_runtime/generate/generate_existing_doc_agent.py
        │               ├── Claude 3.5 Sonnet (extended thinking)
        │               ├── Compares existing DOCX text with new approved DB content
        │               └── returns ExistingDocPlan
        │                     .proposed_replacements[]  — replace/keep/merge/flag_conflict per section
        │                     .questions_for_user[]     — ALWAYS non-empty (confirm replacements)
        │       AgentJobStep persisted (stage=PLANNING)
        │
        │   ⚠ Pipeline ALWAYS pauses here — user must confirm which sections to replace.
        │       status → AWAITING_USER
        │       WebSocket event: "generation_question" with proposed replacements + questions
        │       ── PIPELINE PAUSES HERE ──
        │
        ├── STAGE 2: Apply user answers
        │       _apply_user_answers()  — filters confirmed replacements from job.result["user_answers"]
        │       If no replacements confirmed → COMPLETED (no-op)
        │
        ├── STAGE 3: Conflict detection   (stage=CONSISTENCY_REVIEW)
        │       conflict_detector.detect_conflicts()  ← existing_doc/conflict_detector.py
        │           _diff_one_section() per confirmed section
        │               ← Claude Haiku 3.5 (fast diff call)
        │               → changed_concepts[]  (fields that diverge between old and new)
        │           uncertain_by_section dict persisted in job.result
        │
        └── STAGE 4: Selective patching   (stage=TEMPLATE_PATCH, status → COMPLETED)
                _run_selective_patch_stage()
                    ├── Builds RenderedDocument with only the confirmed sections
                    ├── Attaches uncertain_fields from conflict detection
                    ├── fill_document_template()  — patches the *uploaded* DOCX (not a template)
                    └── Uploads result to S3
                        job.result["output_s3_key"] = "<s3 key>"
                        WebSocket event: "generation_complete" with s3_key
```

---

## 5. Pausing & Resuming (user input)

Both pipelines (new-doc and existing-doc) pause when they need user confirmation. The job `status` becomes `awaiting_user` and a `generation_question` (or `awaiting_user`) WebSocket event is sent with the proposed replacements / questions.

### Via Orchestrator Chat (the only mechanism)
The user's response arrives as a normal chat message. The `generate_document_orchestrator` interprets the answer and calls the `submit_generation_answers` pipeline tool:
```python
submit_generation_answers(job_id=7, answers={"0": "confirm", "1": "reject", "2": "confirm"})
```
→ calls `handler_doc_generate.resume_with_answers()` (new-doc) or re-enters `handler_existing_doc_generate.run_existing_doc_pipeline(job_id=7, ...)` (existing-doc)  
→ pipeline resumes from Stage 2

**Answer semantics (existing-doc):** `_apply_user_answers()` is **reject-by-default** — only explicit `"confirm"`, `"yes"`, `"true"`, or `"1"` values cause a section to be replaced. Keys absent from the answers dict preserve the existing document content.

---

## 6. Job Status Polling

```
GET /my-trials/{trial_id}/deliverables/{deliverable_id}/generate/{job_id}
```

Response shape:
```json
{
  "job_id": 7,
  "job_type": "generate_new_doc",
  "status": "completed",
  "current_stage": "template_patch",
  "output_s3_key": "protocol-documents/42/protocol_v1_20260309.docx",
  "questions_for_user": [],
  "steps": [
    {
      "id": 1,
      "stage": "planning",
      "step_name": "generation_planning",
      "step_index": 1,
      "status": "completed",
      "started_at": "...",
      "completed_at": "...",
      "uncertain_fields": []
    },
    {
      "id": 2,
      "stage": "section_generate",
      "step_name": "objectives_endpoints",
      "step_index": 2,
      "status": "completed",
      "uncertain_fields": ["primary_endpoint", "sample_size_rationale"]
    }
  ]
}
```

`status` progression:
```
pending → planning → in_progress → reviewing → completed
                  ↘                          ↗
                   awaiting_user ───────────
                  (paused for user input)
```

---

## 7. WebSocket Event Reference

Every generation message carries **`type`**, **`action`**, and **`job_id`** on every event.
`action` is `"my_trials_deliverables_generate_doc"` (new-doc) or `"my_trials_deliverables_generate_existing_doc"` (existing-doc).

| Event type | When fired | Additional key fields |
|------------|-----------|----------------------|
| `generation_started` | New-doc pipeline begins | `deliverable_id` |
| `generation_job_status` | Key LLM milestones | `status`, `stage`, `progress_pct` |
| `generation_stage_start` | Each stage begins | `stage`, `section_name`\* |
| `generation_tool_call` | AI uses a tool (KB search, validation) | `tool_name`, `input_summary`, `output_summary` |
| `generation_stage_complete` | Each stage ends | `stage`, `section_name`\*, `confidence`, `uncertain_fields`, `issues_count` |
| `awaiting_user` | Planner has questions (new-doc) | `questions[]` |
| `generation_question` | Planner proposes replacements (existing-doc) | `questions[]` |
| `generation_complete` | Pipeline finished successfully | `s3_key`, `sections_patched` |
| `generation_error` | Any unhandled exception | `error` |

\* `section_name` is only present when `stage = "section_generation"` — there is no separate `generation_section_start` / `generation_section_complete` event type; section progress is encoded in the `stage` field of `generation_stage_start` / `generation_stage_complete`.

---

## 8. File Map

```
src-backend-app/
│
├── my_trials/generate/
│   │
│   ├── new_doc/
│   │   ├── handler_doc_generate.py           ← DTOs, DB helpers, run_new_doc_pipeline
│   │   ├── stage_planner.py                  ← Stage 1 orchestration
│   │   ├── stage_section_generator.py        ← Stage 2 orchestration (parallel, DB-driven)
│   │   ├── stage_consistency_review.py       ← Stage 3 map-reduce (dynamic pairs)
│   │   ├── doc_models.py                     ← Generic Pydantic models (RenderedDocument, DocumentSectionContent)
│   │   ├── stage_doc_filler.py               ← DOCX patch engine + yellow highlight
│   │   ├── doc_header_footer_filler.py       ← Header/footer LLM patching
│   │   └── template_to_docx.py              ← Programmatic DOCX builder (fallback)
│   │
│   ├── existing_doc/
│   │   ├── handler_existing_doc_generate.py  ← run_existing_doc_pipeline
│   │   ├── agent_existing_doc_planner.py     ← Stage 1 orchestration (existing-doc)
│   │   └── conflict_detector.py             ← Stage 3 diff per section
│   │
│   └── util/
│       └── template_resolver.py             ← S3 template lookup
│
└── _agents/_runtime/generate/
    ├── generate_doc_agent.py                 ← GenerateDocAgent (generic, all sections)
    ├── generation_planner.py                 ← GenerationPlannerAgent
    ├── generate_existing_doc_agent.py        ← GenerateExistingDocAgent
    └── generate_orchestrator_tools.py        ← Pipeline trigger tools for generate_document_orchestrator

my_trials/validate/
    ├── handler_validate.py                   ← run_validation_pipeline, stage orchestration
    ├── validate_routes.py                    ← API routes for validation trigger
    └── validation_models.py                  ← Pydantic models (ValidationPlan, CheckResult, etc.)

_agents/_runtime/validate/
    ├── validate_orchestrator_tools.py        ← Pipeline trigger tools for validator_orchestrator
    ├── validation_planner.py                 ← ValidationPlannerAgent (Stage 1)
    └── validation_check_agent.py             ← Parallel check execution agent (Stage 2)
```

| Table | Written by | Purpose |
|-------|-----------|---------|
| `my_trials.agent_jobs` | Both pipelines | Top-level job tracking, status, plan, result |
| `my_trials.agent_job_steps` | Stage modules | Per-step trace with `thinking_steps` (JSONB) |
| `my_trials.conversation_messages` | Chat service | Thinking steps from interactive chat turns |

---

## 9. Validation Pipeline — Full Sequence

The validation pipeline checks a deliverable's section content against a set of configurable rules. It is triggered exclusively via the `validator_orchestrator` chat agent.

```
validate_orchestrator_tools.trigger_validation()
    (registered via register_validate_tools() on validator_orchestrator)
        │
        ▼
handler_validate.run_validation_pipeline()
        │
        ├── STAGE 0: Init   (status → PENDING → RUNNING)
        │       Creates AgentJob (type=VALIDATE)
        │       Loads deliverable info, builds document list
        │
        ├── STAGE 1: Planning   (status → PLANNING)
        │       validation_planner.run_validation_planning_stage()
        │           └── ValidationPlannerAgent.run()   ← _agents/_runtime/validate/validation_planner.py
        │               ├── Claude 3.5 Sonnet (extended thinking)
        │               ├── Reviews deliverable context + section content
        │               └── returns ValidationPlan
        │                     .checks[]  — list of checks to run (check_type, section_type, criteria)
        │       AgentJobStep persisted (stage=PLANNING)
        │
        ├── STAGE 2: Parallel checks   (status → IN_PROGRESS)
        │       All checks in ValidationPlan run concurrently via asyncio.gather()
        │           ValidationCheckAgent.run()   ← _agents/_runtime/validate/validation_check_agent.py
        │               ├── Claude Haiku 3.5 (fast/cheap per check)
        │               ├── Evaluates section content against check criteria
        │               └── returns CheckResult (passed/failed, finding, severity)
        │       AgentJobStep persisted per check (stage=CHECK_EXECUTION)
        │
        └── STAGE 3: Synthesis   (status → COMPLETED)
                Aggregates CheckResults into ValidationReport
                    .total_checks, .passed, .failed
                    .findings[]  — failed checks with severity + recommendation
                WebSocket event: "validation_complete" with summary
                job.result["validation_report"] = <ValidationReport JSON>
```

### Validation WebSocket Events

| Event type | When fired | Additional key fields |
|------------|-----------|----------------------|
| `validation_started` | Pipeline begins | `deliverable_id`, `job_id` |
| `validation_stage_start` | Each stage begins | `stage` |
| `validation_stage_complete` | Each stage ends | `stage` |
| `validation_check_complete` | Each check finishes | `check_type`, `section_type`, `passed`, `severity` |
| `validation_complete` | Pipeline finished successfully | `total_checks`, `passed`, `failed` |
| `validation_error` | Any unhandled exception | `error` |
