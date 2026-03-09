# Plan: Regulatory Document Generation — Final Architecture (v3)

## User Decisions
- Uncertainty = yellow highlight in DOCX
- Template: per-trial + global default fallback
- Missing sections: mark as uncertain
- Latency: 5+ minutes OK for quality
- Human-in-loop: can pause for critical missing info
- Reproducibility: variation acceptable for quality
- Store ALL intermediate steps, thinking, and reasoning
- Checkpoint table for resumability
- Show thinking steps (like GitHub Copilot / Manus)
- Build at par with best agentic frameworks
- **Generalize jobs/steps tables** (agreed v3 design):
  - `agent_jobs` + `agent_job_steps` — generic, job_type discriminated, for ALL async batch work
  - `conversation_messages.thinking_steps` — new JSONB column for chat turn reasoning
  - Same `{timestamp, type, content, tokens}` thinking step schema in both places
  - NO polymorphic shared table — different lifecycles need different tables
  - Replace existing `DocumentTemplate` + `GeneratedDocument` with `agent_jobs` pattern

---

## Two Generation Modes

### Mode 1: New Document (template → filled doc)
Full pipeline: Planning → Section Agents → Consistency Review → Template Patching.

### Mode 2: Existing Document (user-provided doc → surgical replacement)
User uploads a mostly-filled (80–90%) Word doc. Only specific sections get replaced.

**Key differences from new_doc:**
- Stages 1 (planning) and 2 (section generation) collapse significantly
- No Pydantic section models generated — DB approved content used directly as patch context
- Shared infrastructure: `doc_section_filler.py`, `doc_header_footer_filler.py`, `agent_jobs`, `agent_job_steps`

**Option C replacement decision flow (agreed):**
1. Planning agent compares each section in existing doc vs. approved DB chat draft
2. Determines which sections differ significantly → proposes replacements
3. Returns proposal as `questions_for_user` in plan (job status = `paused_for_input`)
4. User reviews proposed replacements in UI, confirms or overrides
5. Generation resumes with only confirmed sections being replaced
6. Preserved sections: not patched, not highlighted
7. Conflict detection: existing doc content says X, DB draft says Y → yellow highlight the delta

---

## Architecture: Orchestrated Agentic Pipeline with Full Observability

### Large Context Strategy (200-page protocol)
Consistency review uses MAP-REDUCE:
- **Map** (parallel): Per section, extract compact "section commitments" JSON (~300 tokens out)
  `{population, primary_endpoints, key_timepoints, inclusion_summary, statistical_claims}`
- **Reduce** (single call): Consistency check over all commitments (~3k tokens in)
- **Adjacency deep-dives** (targeted): Only if severity=error found in Reduce step
  Pairs: `objectives↔eligibility`, `objectives↔statistical`, `design↔schedule`, `intervention↔eligibility`

### Extended Thinking (Claude)
`thinking_delta` WebSocket type is already fully wired (Streamlit test shows `💭 Agent's Reasoning Process` expander).
- Enable via `model_settings={"thinking": {"type": "enabled", "budget_tokens": 8000}}` on the Agent
- pydantic-ai's AGUIAdapter emits `thinking_delta` events automatically
- Capture in batch pipeline → persist to `agent_job_steps.thinking_steps` JSONB

### Resumability
On resume (`job_id` passed in WebSocket message):
1. Load `agent_jobs` by `job_id`
2. Load all `agent_job_steps` rows
3. Skip stages where step `status=completed`
4. Rebuild Pydantic section objects from `job_result` JSONB (no re-LLM call)
5. Continue from first non-completed stage
6. Increment `resume_count`, set `resumed_at`

---

## System Flow — New Document

```
WebSocket: {action: "my_trials_deliverables_generate_doc", deliverable_id, job_id?}
         │
[0. Job Initialization]
  • INSERT agent_jobs (job_type=doc_generation_new, status=planning) or RESUME
  • Broadcast: generation_job_status {status: "planning", job_id}
         │
[1. Planning Agent]  ── pydantic_ai.Agent, output_type=GenerationPlan
  • INSERT agent_job_steps (stage=planning, status=running)
  • Streams thinking_delta tokens live to WebSocket
  • Input: trial context + section inventory (type + word_count + last_modified) + org context
  • Output: GenerationPlan {
      section_strategies: [{section_type, action, rationale, needs_kb, search_hints}]
      questions_for_user: [str]   ← if non-empty: status=paused_for_input, stop here
      overall_confidence: float
    }
  • Persist plan to agent_jobs.job_context
  • UPDATE step (status=completed, thinking_steps, token_count)
         │
         ▼  (only if no questions_for_user)
[2. Section Agents]  ── 6 Pydantic AI agents, asyncio.gather (parallel)
  Per section:
  • INSERT agent_job_steps (stage=section_generation, section_type=X, status=running)
  • Stream: generation_stage_start {section_type, section_title}
  • Agent tools:
      search_knowledge_base(query) ← KnowledgeBaseService (same as chat agents)
      validate_section_quality(draft_json) ← inline LLM quality check
  • output_type=SectionPydanticClass, retries=2
  • Capture thinking tokens → step.thinking_steps JSONB
  • On success: UPDATE step (status=completed, thinking_steps, uncertain_fields, token_count)
  • On failure after retries: uncertain_fields = all fields, continue (no crash)
  • Persist section to agent_jobs.job_result JSONB (keyed by section_type)
  • Stream: generation_stage_complete {section_type, uncertain_fields, confidence}
         │
[3. Consistency Review]  ── map-reduce
  Phase A (parallel): Extract "section commitments" JSON per section (1 LLM call each)
  Phase B (single call): Consistency checker over ALL commitments
    output_type=ConsistencyReport [{section_a, section_b, field, issue, severity}]
  Phase C (targeted): Adjacency pair deep-dives if Phase B found severity=error
  • All sub-steps written to agent_job_steps (stage=consistency_review)
  • Inconsistent fields appended to section.uncertain_fields
         │
[4. Template Patching]  ── doc_section_filler.py + doc_header_footer_filler.py
  • INSERT agent_job_steps (stage=template_patching)
  • Template resolution: per-trial S3 key → global default → template_to_docx fallback
  • uncertain_fields → yellow highlight in DOCX (lxml injection into <w:rPr>)
  • Upload result to S3
  • UPDATE agent_jobs (status=complete, output_s3_key)
  • Stream: done {s3_key, uncertain_sections, consistency_issues_count}
```

## System Flow — Existing Document

```
WebSocket: {action: "my_trials_deliverables_generate_existing_doc", deliverable_id, uploaded_s3_key, job_id?}
         │
[0. Job Initialization]
  • INSERT agent_jobs (job_type=doc_generation_existing, status=planning) or RESUME
         │
[1. Existing Doc Planning Agent]  ── pydantic_ai.Agent, output_type=ExistingDocPlan
  • Reads: extracted section text from uploaded DOCX + approved DB chat drafts
  • Proposes replacements: [{section_type, existing_summary, new_summary, diff_reason, proposed_action}]
  • ALWAYS emits questions_for_user → job status=paused_for_input
         │
[2. User Confirms]  ── PATCH /generate/{job_id}/answer
  • User approves/overrides each proposed replacement
  • agent_jobs.user_answers updated
  • Job resumes
         │
[3. Conflict Detector]
  • For each confirmed replacement: existing text vs new text → flag semantic deltas
  • Yellow highlight applied to conflicting content in output
         │
[4. Selective Template Patching]  ── shared doc_section_filler.py
  • Only confirmed sections patched
  • Preserved sections: untouched XML
  • Consistency review scoped to replaced sections + direct neighbors only
  • Upload to S3, job status=complete
```

---

## DB Table Designs

### Enums (add to `_common/common/sqlalchemy_models/my_trials/_main/enum.py`)
```
AgentJobType:        doc_generation_new | doc_generation_existing
AgentJobStatus:      planning | running | paused_for_input | complete | failed
AgentJobStepStatus:  pending | running | complete | failed | skipped
AgentJobStepStage:   planning | section_generation | consistency_review | template_patching
```

### `agent_jobs` (schema: my_trials — replaces DocumentTemplate + GeneratedDocument)
```
id                  BigInteger PK autoincrement
job_type            Enum(AgentJobType)
status              Enum(AgentJobStatus)
deliverable_id      BigInteger FK → my_trial_deliverables CASCADE nullable
trial_id            BigInteger FK → my_trials_info CASCADE nullable
org_id              BigInteger NOT NULL
user_id             BigInteger NOT NULL
job_context         JSONB '{}'   ← job-type-specific input (generation_plan, uploaded_s3_key, etc.)
job_result          JSONB '{}'   ← job-type-specific output (section_results, consistency_issues, etc.)
questions_for_user  JSONB '[]'
user_answers        JSONB '{}'
output_s3_key       String(500) nullable
error_details       JSONB nullable
total_tokens        Integer default 0
total_llm_calls     Integer default 0
started_at          DateTime(tz) nullable
completed_at        DateTime(tz) nullable
resumed_at          DateTime(tz) nullable
resume_count        Integer default 0
+ CustomBase (created_at, created_by, updated_at, updated_by)
```

### `agent_job_steps` (schema: my_trials)
```
id                  BigInteger PK autoincrement
job_id              BigInteger FK → agent_jobs CASCADE NOT NULL
stage               Enum(AgentJobStepStage)
section_type        String(100) nullable
step_name           String(255)
status              Enum(AgentJobStepStatus) default pending
thinking_steps      JSONB '[]'   ← [{timestamp, type, content, tokens}]
tool_calls          JSONB '[]'   ← [{tool_name, input_summary, output_summary, tokens}]
input_summary       JSONB nullable
output_summary      JSONB nullable
uncertain_fields    JSONB '[]'
token_count         Integer default 0
llm_call_count      Integer default 0
duration_seconds    Float nullable
error_details       JSONB nullable
started_at          DateTime(tz) nullable
completed_at        DateTime(tz) nullable
+ CustomBase
```

### `conversation_messages` — add column
```
thinking_steps      JSONB default '[]'::jsonb   ← [{timestamp, type, content, tokens}]
```
Persisted after each streaming chat turn completes (currently lost entirely).

---

## WebSocket Events (new)

```
generation_job_status     {job_id, status, stage, progress_pct, can_resume}
generation_stage_start    {job_id, stage, section_type?, section_title?}
generation_stage_complete {job_id, stage, section_type?, uncertain_fields?, confidence?}
generation_thinking       {job_id, stage, section_type?, content}   ← thinking tokens
generation_tool_call      {job_id, tool_name, input_summary, output_summary}
generation_question       {job_id, questions: [str]}                ← pause for user input
```

Reuse: `websocket_manager.send_to_user(org_id, user_id, {...})`

---

## Final Folder Structure

```
_agents/
  protocol/                       ← UNCHANGED (interactive chat agents)
  generate/                       ← NEW: all batch generation agent definitions
    batch_section_agent_base.py   ← BatchSectionAgentDeps, base class, KB + validation tools
    batch_section_agents.py       ← 6 concrete section agents
    generation_planner.py         ← new doc planning agent
    existing_doc_planner.py       ← existing doc planning agent

src-backend-app/my_trials/generate/
  new_doc/                        ← full pipeline (template → filled doc)
    agent_generation_planner.py   ← orchestrator calling _agents/generate/generation_planner.py
    agent_section_generator.py    ← orchestrator calling _agents/generate/batch_section_agents.py
    consistency_reviewer.py
    doc_section_filler.py         ← SHARED patching engine
    doc_header_footer_filler.py   ← SHARED
    generate_protocol_template.py
    handler_protocol_generate_basemodel.py   ← full pipeline rewrite
    section_mapping.py
    section_validator.py
    template_to_docx.py
  existing_doc/                   ← surgical replacement pipeline
    agent_existing_doc_planner.py
    conflict_detector.py
    handler_existing_doc_generate.py
  util/
    template_resolver.py          ← NEW: per-trial S3 → global default → fallback
    helper_functions.py

_common/common/sqlalchemy_models/my_trials/_agent/
  generate.py                     ← REWRITE: agent_jobs + agent_job_steps (remove old models)
  chat.py                         ← ADD thinking_steps column to conversation_messages
```

---

## Phased Implementation

### Phase 0: Bug Fixes (prerequisite for all phases)
1. `_common/common/utils/utils_litellm.py` — `LiteLLMClient.__init__` references `self.api_key` before assignment
2. `new_doc/section_mapping.py` — return type annotation says `tuple[int, Type]` but returns just `Type`
3. `new_doc/template_to_docx.py` — `protocol_to_docx()` unpacks `get_all_sections()` as tuples; it returns plain section objects
4. `new_doc/handler_protocol_generate_basemodel.py` — creates a `LiteLLMClient` that `doc_section_filler` silently ignores (creates its own); standardize to one shared client

### Phase 1: DB Tables + Alembic Migration
- Rewrite `_common/common/sqlalchemy_models/my_trials/_agent/generate.py` with `AgentJob`, `AgentJobStep`
- Add 4 new enums to `_common/common/sqlalchemy_models/my_trials/_main/enum.py`
- Add `thinking_steps` JSONB column to `conversation_messages` model + migration
- Alembic migration: create enums → create `agent_jobs` → create `agent_job_steps` → alter `conversation_messages`
- Remove `DocumentTemplate` + `GeneratedDocument` back_populates from `MyTrialDeliverable`

### Phase 2: WebSocket Streaming for Generation
- New action `my_trials_deliverables_generate_doc` in `_websocket/websocket_routes.py`
- New handler: `src-backend-app/_websocket/chat/handler_doc_generation_websocket.py`
- Sends: `generation_job_status`, `generation_stage_start/complete`, `generation_thinking`, `generation_tool_call`, `generation_question`

### Phase 3: Uncertainty Highlighting in DOCX
- `doc_section_filler.py`: add `uncertain: bool = false` to patch schema; inject `<w:highlight w:val="yellow"/>` in `<w:rPr>` via lxml when `uncertain=true`
- `doc_header_footer_filler.py`: same treatment
- `generate_protocol_template.py`: add `uncertain_fields: list[str] = []` to each section base model
- `doc_section_filler.build_section_context()`: include `uncertain_fields` in context JSON

### Phase 4: Agent Definitions — `_agents/generate/`
- `batch_section_agent_base.py`: `BatchSectionAgentDeps`, `BaseBatchSectionAgent`, tools (`search_knowledge_base`, `validate_section_quality`)
- `batch_section_agents.py`: 6 concrete agents (`ProtocolObjectivesAgent`, etc.), `output_type=SectionPydanticClass`, `retries=2`, extended thinking enabled
- `generation_planner.py`: planning agent, `output_type=GenerationPlan`
- `existing_doc_planner.py`: existing doc planning agent, `output_type=ExistingDocPlan`

### Phase 5: New Document Pipeline Orchestrator
- Full rewrite of `handler_protocol_generate_basemodel.py`
- Stages 0→1→2→3→4 in sequence; Python controls flow, agents provide judgment
- Checkpoint writes at each stage; resume logic skips completed steps
- Persist accumulated `thinking_delta` tokens to `agent_job_steps.thinking_steps`

### Phase 6: Existing Document Pipeline
- `existing_doc/agent_existing_doc_planner.py` — calls `_agents/generate/existing_doc_planner.py`
- `existing_doc/conflict_detector.py` — semantic delta detection between existing and new content
- `existing_doc/handler_existing_doc_generate.py` — orchestrator (plan → pause → confirm → selective patch)

### Phase 7: Template Source Management
- `util/template_resolver.py`: `resolve_template_key(trial_id, s3_client) → str`
  - Try `templates/{trial_id}/protocol_template.docx`
  - Fallback: `templates/protocol_template_default.docx`
  - Last resort: `template_to_docx.protocol_to_docx()` (after Phase 0 fix)

### Phase 8: HTTP REST Routes
- `POST /my-trials/{trial_id}/deliverables/{deliverable_id}/generate` → `{job_id}` (new doc)
- `POST /my-trials/{trial_id}/deliverables/{deliverable_id}/generate/existing` → `{job_id}` (existing doc)
- `GET  /my-trials/{trial_id}/deliverables/{deliverable_id}/generate/{job_id}` → job status + steps
- `PATCH /my-trials/{trial_id}/deliverables/{deliverable_id}/generate/{job_id}/answer` → submit user answers, resume
- Auth: existing `auth_service` patterns

### Phase 9: Persist Chat Turn Thinking
- `chat_service.send_message_with_tools_streaming_using_ag_ui()`: accumulate `thinking_delta` chunks during stream
- After stream completes: UPDATE `conversation_messages` SET `thinking_steps = [...]` for the agent message

---

## Files to Create (New)
- `_agents/generate/batch_section_agent_base.py`
- `_agents/generate/batch_section_agents.py`
- `_agents/generate/generation_planner.py`
- `_agents/generate/existing_doc_planner.py`
- `src-backend-app/my_trials/generate/new_doc/agent_generation_planner.py`
- `src-backend-app/my_trials/generate/new_doc/agent_section_generator.py`
- `src-backend-app/my_trials/generate/new_doc/consistency_reviewer.py`
- `src-backend-app/my_trials/generate/existing_doc/agent_existing_doc_planner.py`
- `src-backend-app/my_trials/generate/existing_doc/conflict_detector.py`
- `src-backend-app/my_trials/generate/existing_doc/handler_existing_doc_generate.py`
- `src-backend-app/my_trials/generate/util/template_resolver.py`
- `src-backend-app/_websocket/chat/handler_doc_generation_websocket.py`
- `alembic/versions/{hash}_agent_jobs_and_steps.py`

## Files to Rewrite / Significantly Modify
- `_common/common/sqlalchemy_models/my_trials/_agent/generate.py` — full rewrite (AgentJob, AgentJobStep)
- `_common/common/sqlalchemy_models/my_trials/_main/enum.py` — 4 new enums
- `_common/common/sqlalchemy_models/my_trials/_agent/chat.py` — add `thinking_steps` column
- `src-backend-app/my_trials/generate/new_doc/handler_protocol_generate_basemodel.py` — full pipeline rewrite
- `src-backend-app/_websocket/websocket_routes.py` — new action dispatch

## Files to Partially Modify
- `src-backend-app/my_trials/generate/new_doc/doc_section_filler.py` — uncertain patch flag + yellow highlight
- `src-backend-app/my_trials/generate/new_doc/doc_header_footer_filler.py` — same
- `src-backend-app/my_trials/generate/new_doc/generate_protocol_template.py` — add `uncertain_fields`
- `src-backend-app/my_trials/generate/new_doc/section_mapping.py` — type annotation fix
- `src-backend-app/my_trials/generate/new_doc/template_to_docx.py` — tuple unpack bug fix
- `src-backend-app/my_trials/my_trials_routes.py` — add generate routes
- `src-backend-app/my_trials/_util/chat_service.py` — persist thinking_steps after stream
- `_common/common/utils/utils_litellm.py` — Phase 0 bug fix

---

## Scope Exclusions
- Does not change existing interactive chat agents (`_agents/protocol/`)
- Does not add new LLM providers
- No frontend UI for reviewing uncertain content (separate concern)
- pydantic-ai version pin is a separate devops concern
