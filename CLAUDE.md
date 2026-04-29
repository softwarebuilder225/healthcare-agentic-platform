# Kitsa Agentic Platform

Regulatory document writing platform powered by AI agents. Generates and iterates on clinical trial protocols, CSRs, and other regulatory submissions.

## Tech Stack

- **Backend:** FastAPI + pydantic-ai + AWS Bedrock (Claude Sonnet 4.6, Haiku 4.5)
- **Database:** PostgreSQL with pgvector (embeddings), SQLAlchemy async
- **Cache:** Redis (conversation cache, agent config cache, scratchpad)
- **Infra:** AWS CDK, deployed via CodePipeline
- **Submodule:** `_common/` is a git submodule (`kitsa-commmon-repo`) — shared models, utils, security

## Running Locally

```bash
source .venv/bin/activate
PYTHONPATH="../_common:_common:../src-backend-app:src-backend-app:$PYTHONPATH"
export PYTHONPATH

cd src-backend-app
uvicorn main:app --host 0.0.0.0 --port 8001 --reload
```

## Key Directories

```
src-backend-app/
  _agents/                    # Agent framework (runtime code)
    _constants.py             # Tool names, model roles, windowing limits, output budgets
    _context.py               # Context formatters (trial, deliverable, section)
    _orchestrator.py           # Orchestrator factory + OrchestratorDeps (registers pipeline tools)
    _capability_factory.py     # Specialist tool + sub-agent closures
    _base.py                  # BaseSectionAgent + SectionAgentDeps
    _agent_config.py          # DB config manager (AgentConfigManager)
    _intent_classifier.py     # Haiku-based query intent classification
    _main.py                  # Factory functions for generation pipeline
    _runtime/                 # Agents with custom execution logic
      generate/               # Document generation agents + orchestrator tools
        generate_orchestrator_tools.py  # trigger_new/existing, check_status, submit_answers
      validate/               # Validation agents + orchestrator tools
        validate_orchestrator_tools.py  # trigger_validation, check_status, submit_answers
        validation_planner.py           # ValidatorPlannerAgent
        validation_check_agent.py       # ValidationCheckAgent (structural/content/regulatory/consistency)
      conversation_summary/   # Conversation summarization
      planning/               # Conversational response planner

  _initialize/agent_master/   # Declarative agent config (JSON + prompt .txt files)
    agents/config/            # Agent definitions (agent_master_init.json)
    agents/prompts/           # System prompts (.txt per agent)
    tools/config/             # Tool definitions + agent->tool/agent associations
    tools/prompts/            # Specialist tool prompts (.txt per tool)

  _websocket/chat/            # WebSocket handlers (chat, status)
  my_trials/                  # Business logic
    _util/chat_service.py               # Main chat orchestration + streaming
    _util/cached_agent_service.py       # Redis-backed config cache
    _util/scratchpad_service.py         # Shared working memory
    _util/pipeline_event_writer.py      # Dual-write (WS + Redis) for generate/validate pipelines
    _util/pipeline_event_buffer.py      # Redis List buffer for mid-stage reconnect replay
    _util/chat_event_buffer.py          # Redis List buffer for mid-turn reconnect replay
    generate/                 # Document generation pipeline
      new_doc/                # New-doc generation (handler_doc_generate.py + stage_*.py)
      existing_doc/           # Existing-doc surgical patching (handler_existing_doc_generate.py)
    validate/                 # Document validation pipeline
      handler_validate.py     # run_validation_pipeline (stages 0-3)
      validate_routes.py      # REST routes (start, status, answer)
      validation_models.py    # ValidationPlan, ValidationReport, ValidationFinding
    chat/                     # REST chat handlers

_common/                      # Git submodule (shared across repos)
  common/sqlalchemy_models/   # All SQLAlchemy models
  common/cache/               # Redis utilities (conversation_cache, etc.)
  common/utils/               # Shared utilities (util_ml, utils_alembic, etc.)

alembic/versions/             # DB migrations (edit in-place, no new migrations)
README/                       # Architecture documentation
```

## Agent Architecture

DB-driven, declarative. Agents and tools defined in JSON + prompt files, seeded into DB at startup. No code changes needed to add new agents/tools.

- **Orchestrators** (protocol_orchestrator, csr_orchestrator, generate_document_orchestrator, validator_orchestrator): user-facing conversational agents. generate_document_orchestrator and validator_orchestrator are **hybrid agents** that combine conversational chat with long-running background pipeline execution.
- **Pipeline orchestrator tools:** generate_document_orchestrator and validator_orchestrator each have Python-backed tools (registered at runtime, not via DB tool registry) for triggering, monitoring, and resuming pipelines: `trigger_new_document_generation`, `trigger_existing_document_update`, `check_generation_status`, `submit_generation_answers` (generate); `trigger_validation`, `check_validation_status`, `submit_validation_answers` (validate). These are registered by `register_generate_tools()` / `register_validate_tools()` in `_agents/_runtime/generate/generate_orchestrator_tools.py` and `_agents/_runtime/validate/validate_orchestrator_tools.py`.
- **Intent classification**: Haiku pre-classifies each message to decide tool loading + output budget
- **Specialist tools**: LLM-backed sub-agents. Get focused context (scratchpad + task query only)
- **Sub-agent delegations**: agent-to-agent via `AgentAvailableTools`. Depth-limited, scratchpad-inherited
- **Scratchpad**: Redis-first (7-day TTL), DB persist in background. Auto-populated via post-turn Haiku insight extraction
- **Trial parameter registry**: Canonical design decisions (endpoints, dosing, randomization) with affected-section tracking and cross-section consistency checking
- **Conversational planner**: Typed PlanStep execution plans for complex queries. Plan-tracked — specialist calls are checked against the plan, deviations produce warnings
- **Prompt caching**: Anthropic cache_control on system prompts + tool definitions (90% cost reduction)
- **Dynamic output budgeting**: 2K/4K/6K token budgets based on query complexity
- **See** `README/AGENT_ARCHITECTURE.md` for full details

## Pipeline Architecture (Generate & Validate)

Both document generation and validation share the same session, event, and error patterns:

- **Entry point:** Orchestrator tool (`trigger_*`) creates an `AgentJob` (DB), then `asyncio.create_task(_run_pipeline_bg(...))` spawns it. The tool returns immediately — the pipeline runs in the background.
- **DB sessions:** Per-stage `async with get_multi_db_session("portal") as db:` — no long-lived session held across stages. `flush()` only for PK acquisition; `commit()` for all stage transitions.
- **Event delivery:** `PipelineEventWriter` dual-writes: (1) `websocket_manager.send_to_user()` for real-time delivery; (2) `ConversationCache` sorted set for refresh persistence; (3) `PipelineEventBuffer` (Redis List) for mid-stage reconnect replay.
- **Reconnect replay:** `handler_get_conversation_status` reads `active_pipeline_job_id` from conversation meta, replays `PipelineEventBuffer` alongside the `ChatEventBuffer`.
- **AWAITING_USER:** Pipeline commits status, writes questions/proposed-replacements into `job.plan`, returns. Resumed by `submit_*_answers` tool, which patches `job.result["user_answers"]` and re-calls `_run_pipeline_bg`.
- **Error path:** Fresh `get_multi_db_session` session marks job FAILED. `event_writer.clear_buffer()` always called in both success and error paths.
- **Existing-doc replace policy:** `_apply_user_answers()` is **reject-by-default** — only sections with explicit `"confirm"` answers are patched. Missing keys → skip (preserve existing content).

## Adding New Agents/Tools

1. Add entry to JSON config in `_initialize/agent_master/`
2. Create `.txt` prompt file in the matching prompts directory
3. Add association in `agent_available_tools_init.json`
4. Run: `python src-backend-app/_initialize/agent_master/handler_initialize_agent_master.py`

No code changes or migrations required.

### Alembic Hard Rules

1. **Never create new migration files.** Update the existing domain migration instead. Only exception: user explicitly overrides.
2. **New columns go inside the existing `create_table_safely` block** alongside the other columns — never as `op.add_column` below it.
3. **FK and unique constraints belong in the same `create_table_safely` constraint list** — not as separate `op.create_foreign_key` / `op.create_unique_constraint` calls.
4. **Indexes go in the index files** (`c804f644f5c5`, `3fff98a3d307`), not in table-definition migrations.
5. **Single definition principle:** Every element (column, constraint, enum, index) has exactly one definition in one alembic file. No overrides, no duplicates across files. Each alembic file is a standalone, complete definition of its domain — never patching or overriding another file's tables.
6. **Model–alembic–DB reconciliation rule:** Model and alembic are the source of truth. If DB drifts from model+alembic (via manual SQL), provide manual SQL to bring DB back in line. If model and alembic disagree, fix the wrong one in-place (never create a new file). Never let model, alembic, and DB get out of sync.


## Prompt Conventions

- **Never hardcode dynamic values in static prompt files.** Section types, tool names, enum values, and any other data that is defined in the DB or code must be injected at runtime into the task prompt (the per-call user message), not baked into the system prompt `.txt` file. Static prompt files describe *rules and structure*; runtime prompt builders (e.g. `_build_existing_doc_prompt`) inject the actual values from live data.
- **Section type identifiers come from `section_contexts` at call time.** The valid `section_type` values for a given document are derived from the `SectionContext` list passed to the planning function — never listed statically. This applies to `generate_existing_documents.txt` and any future planner prompts.
- **Tool names in prompts must match registered names.** The KB search tool is registered as `get_knowledge_context` (not `kb_search`). Always verify the registered name in `_agents/_orchestrator.py` before writing it in a prompt file.

## Coding Conventions

- No backward-compatibility hacks or legacy re-exports. Clean imports pointing to the defining module.
- `_common/` submodule changes committed separately from main repo.
- String PKs for agent/tool tables (zero-migration additions). Surrogate BigInteger PKs for everything else.
- All constants centralized in `_agents/_constants.py` (model roles, windowing limits, output budgets, tool names).
- Context formatting lives in `_agents/_context.py` — single source of truth, no duplication.
- Redis patterns: Redis-first for conversations + scratchpad (7-day TTL, DB persist in background), cache-aside with 24h TTL (agent config).
- Redis keys use hash tags for cluster slot alignment: `{conv:<id>}:meta`, `{conv:<id>}:messages`, `{conv:<id>}:scratchpad`.
- Never delete Redis conversation keys after DB persist — Redis is the read source, DB is the durable backup.
