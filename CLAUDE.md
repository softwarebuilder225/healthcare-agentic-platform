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
    _orchestrator.py           # Orchestrator factory + OrchestratorDeps
    _capability_factory.py     # Specialist tool + sub-agent closures
    _base.py                  # BaseSectionAgent + SectionAgentDeps
    _agent_config.py          # DB config manager (AgentConfigManager)
    _intent_classifier.py     # Haiku-based query intent classification
    _main.py                  # Factory functions for generation pipeline
    _runtime/                 # Agents with custom execution logic
      generate/               # Document generation agents
      conversation_summary/   # Conversation summarization
      planning/               # Conversational response planner

  _initialize/agent_master/   # Declarative agent config (JSON + prompt .txt files)
    agents/config/            # Agent definitions (agent_master_init.json)
    agents/prompts/           # System prompts (.txt per agent)
    tools/config/             # Tool definitions + agent->tool/agent associations
    tools/prompts/            # Specialist tool prompts (.txt per tool)

  _websocket/chat/            # WebSocket handlers (chat, status, doc generation)
  my_trials/                  # Business logic
    _util/chat_service.py     # Main chat orchestration + streaming
    _util/cached_agent_service.py  # Redis-backed config cache
    _util/scratchpad_service.py    # Shared working memory
    generate/                 # Document generation pipeline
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

- **Orchestrators** (protocol_orchestrator, csr_orchestrator, generate_document_orchestrator, validator_orchestrator): user-facing conversational agents. generate_document_orchestrator and validator_orchestrator are hybrid agents that combine chat with long-running pipeline execution.
- **Intent classification**: Haiku pre-classifies each message to decide tool loading + output budget
- **Specialist tools**: LLM-backed sub-agents. Get focused context (scratchpad + task query only)
- **Sub-agent delegations**: agent-to-agent via `AgentAvailableTools`. Depth-limited, scratchpad-inherited
- **Scratchpad**: Redis-first (7-day TTL), DB persist in background. Auto-populated via post-turn Haiku insight extraction
- **Trial parameter registry**: Canonical design decisions (endpoints, dosing, randomization) with affected-section tracking and cross-section consistency checking
- **Conversational planner**: Typed PlanStep execution plans for complex queries. Plan-tracked — specialist calls are checked against the plan, deviations produce warnings
- **Prompt caching**: Anthropic cache_control on system prompts + tool definitions (90% cost reduction)
- **Dynamic output budgeting**: 2K/4K/6K token budgets based on query complexity
- **See** `README/AGENT_ARCHITECTURE.md` for full details

## Adding New Agents/Tools

1. Add entry to JSON config in `_initialize/agent_master/`
2. Create `.txt` prompt file in the matching prompts directory
3. Add association in `agent_available_tools_init.json`
4. Run: `python src-backend-app/_initialize/agent_master/handler_initialize_agent_master.py`

No code changes or migrations required.

## Alembic Migrations

Edit existing migration files **in-place** — do not create new migration files.

```
909c7a3463d8 - Initial DB & Schema
92ade6a3a1aa - Enums
abbfeaadfb67 - My Trials
f2baacb99586 - My Trial Agents (agent_master, agent_master_tool, agent_available_tools, agent_scratchpad, conversations, etc.)
ab500bdb2700 - My Trial Access
c804f644f5c5 - My Trial Indexes
9ba8d6816373 - Site Selection
3fff98a3d307 - Site Selection Indexes
```

```bash
STAGE=dev alembic upgrade +9
```

## Environment Init (New Environment)

```bash
python src-backend-app/_initialize/ref_modules/handler_initialize_ref_modules.py
python src-backend-app/_initialize/ref_deliverables/handler_initialize_ref_deliverables.py
python src-backend-app/_initialize/ref_sections/handler_initialize_ref_sections.py
python src-backend-app/_initialize/ref_stages/handler_initialize_ref_stages.py
python src-backend-app/_initialize/agent_models/handler_initialize_agent_models.py
python src-backend-app/_initialize/agent_master/handler_initialize_agent_master.py
```

## Coding Conventions

- No backward-compatibility hacks or legacy re-exports. Clean imports pointing to the defining module.
- All schema changes in existing alembic files (in-place). Table columns in single `create_table_safely()` call. Indexes in separate index migration file.
- `_common/` submodule changes committed separately from main repo.
- String PKs for agent/tool tables (zero-migration additions). Surrogate BigInteger PKs for everything else.
- System prompts read live from DB — never copied or cached in other tables.
- All constants centralized in `_agents/_constants.py` (model roles, windowing limits, output budgets, tool names).
- Context formatting lives in `_agents/_context.py` — single source of truth, no duplication.
- Redis patterns: Redis-first for conversations + scratchpad (7-day TTL, DB persist in background), cache-aside with 24h TTL (agent config).
- Redis keys use hash tags for cluster slot alignment: `{conv:<id>}:meta`, `{conv:<id>}:messages`, `{conv:<id>}:scratchpad`.
- Never delete Redis conversation keys after DB persist — Redis is the read source, DB is the durable backup.
