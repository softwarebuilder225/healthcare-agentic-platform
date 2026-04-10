# Agent Architecture — Developer Guide

> **Scope:** How the Kitsa agentic platform defines, configures, and runs AI agents for regulatory document writing. Covers the full stack from DB schema to runtime execution.

---

## Table of Contents
1. [Architecture Overview](#1-architecture-overview)
2. [Core Concepts](#2-core-concepts)
3. [Database Schema](#3-database-schema)
4. [Configuration (JSON + Prompts)](#4-configuration-json--prompts)
5. [Runtime Modules](#5-runtime-modules)
6. [Orchestrator Lifecycle](#6-orchestrator-lifecycle)
7. [Specialist Tools](#7-specialist-tools)
8. [Agent-to-Agent Delegation](#8-agent-to-agent-delegation)
9. [Shared Scratchpad](#9-shared-scratchpad)
10. [Conversational Planning](#10-conversational-planning)
11. [Caching Layer](#11-caching-layer)
12. [Adding a New Agent or Tool](#12-adding-a-new-agent-or-tool)
13. [File Map](#13-file-map)
14. [Pipeline Architecture](#14-pipeline-architecture)

---

## 1. Architecture Overview

```
User Message (WebSocket)
    |
    v
ChatService  -->  create_orchestrator_with_config()
    |                  |
    |                  +-- Dynamic instructions (trial, deliverable, section context)
    |                  +-- Conversation history
    |                  +-- Scratchpad (shared working memory)
    |                  +-- Common tools (kb_search, follow_up_questions, scratchpad R/W)
    |                  +-- Specialist tools (loaded from DB, each is a sub-agent)
    |                  +-- Sub-agent delegations (loaded from DB, agent-to-agent)
    |                  +-- Planning guidance
    |
    v
pydantic-ai Agent.run_stream()  -->  streams SSE events  -->  WebSocket  -->  Frontend
```

The platform uses a **DB-driven, declarative agent architecture**. Agents and tools are defined in JSON config files + prompt `.txt` files, seeded into the database at startup, and resolved at runtime. No code changes are needed to add new agents or tools.

---

## 2. Core Concepts

| Concept | What it is | Example |
|---------|-----------|---------|
| **Orchestrator** | User-facing conversational agent. Routes to tools/sub-agents. | `protocol_orchestrator`, `csr_orchestrator`, `generate_document_orchestrator`, `validator_orchestrator` |
| **Specialist Tool** | LLM-backed sub-agent registered as a tool on an orchestrator. Has its own system prompt and model. | `full_protocol_objectives_endpoints`, `csr_synopsis` |
| **Function Tool** | Code-backed tool (no LLM). Deterministic. | `kb_search`, `trigger_new_document_generation`, `trigger_validation`, `check_generation_status` |
| **Pipeline Tool** | Python-backed tool registered at runtime (not via DB). Combines DB writes + background tasks. | `trigger_new_document_generation`, `trigger_validation`, `submit_generation_answers` |
| **Sub-Agent** | Another orchestrator that can be called by an orchestrator. Full delegation with depth limiting. | `protocol_orchestrator` calling `csr_orchestrator` |
| **Scratchpad** | Shared key-value working memory scoped to a conversation or job. Persists across turns. | `design_decisions`, `current_plan`, `gathered_evidence` |

### Hierarchy

```
AgentMaster (orchestrators, utility agents)
    |
    +-- available tools (AgentAvailableTools, target_type='tool')
    |       |
    |       +-- AgentMasterTool (specialist: LLM sub-agent, function: code tool)
    |
    +-- available sub-agents (AgentAvailableTools, target_type='agent')
            |
            +-- AgentMaster (another orchestrator, called as a tool)
```

---

## 3. Database Schema

All tables live in the `my_trials` schema. String PKs on agent/tool tables enable zero-migration additions.

### AgentModelList
Registry of available AI models.

| Column | Type | Description |
|--------|------|-------------|
| `model_id` | String(100), PK | Stable ref key, e.g. `claude_sonnet_4_6_aws` |
| `model_name` | String(255) | Human-readable name |
| `model_provider` | String(255) | `anthropic`, `openai`, `aws_bedrock` |
| `model_path` | String(512) | Provider-specific model identifier |
| `max_tokens`, `max_output_tokens` | Integer | Token limits |
| `supports_tools`, `supports_streaming` | Boolean | Capability flags |
| `config` | JSONB | Extra config (e.g. `thinking_budget_tokens`) |

### AgentMaster
Master registry of agents.

| Column | Type | Description |
|--------|------|-------------|
| `agent_id` | String(100), PK | e.g. `protocol_orchestrator` |
| `agent_name` | String(255), unique | Human-readable name |
| `agent_category` | String(50) | `orchestrator` or `utility` |
| `default_system_prompt` | Text | Always read live, never cached elsewhere |
| `default_model_id` | FK -> AgentModelList | Default model |
| `default_temperature` | Float | Default 0.0 |

### AgentMasterTool
Registry of tools (specialists + functions).

| Column | Type | Description |
|--------|------|-------------|
| `tool_id` | String(100), PK | e.g. `full_protocol_objectives_endpoints`, `kb_search` |
| `tool_category` | String(50) | `specialist` (LLM-backed) or `function` (code-backed) |
| `tool_scope` | String(50) | `common`, `protocol`, `csr`, `site_selection` |
| `system_prompt` | Text | Populated for specialists, NULL for functions |
| `model_id` | FK -> AgentModelList | Model for specialists |
| `tool_config` | JSONB | Extensible configuration |

### AgentAvailableTools
Universal capability association. Maps an agent to both tools and sub-agents.

| Column | Type | Description |
|--------|------|-------------|
| `id` | BigInteger, PK | Surrogate key |
| `agent_id` | FK -> AgentMaster | The agent that has this capability |
| `target_type` | String(20) | `tool` or `agent` |
| `tool_id` | FK -> AgentMasterTool, nullable | Set when `target_type='tool'` |
| `target_agent_id` | FK -> AgentMaster, nullable | Set when `target_type='agent'` |
| `sequence_order` | Integer | Execution ordering |
| `delegation_config` | JSONB | Config for agent delegations (e.g. `max_depth`) |

**Constraints:** CHECK ensures mutual exclusivity (tool_id XOR target_agent_id). Unique indexes prevent duplicate assignments.

### AgentScratchpad
Shared working memory for agents.

| Column | Type | Description |
|--------|------|-------------|
| `id` | BigInteger, PK | Surrogate key |
| `scope_type` | String(20) | `conversation` or `job` |
| `scope_id` | BigInteger | conversation.id or agent_job.id |
| `key` | String(255) | Entry key (e.g. `design_decisions`) |
| `value` | JSONB | Entry value |
| `written_by` | String(100) | agent_id that wrote this |
| `version` | Integer | Incremented on each update |

---

## 4. Configuration (JSON + Prompts)

All declarative config lives under `src-backend-app/_initialize/agent_master/`:

```
_initialize/agent_master/
+-- handler_initialize_agent_master.py       # Upserts all config into DB
+-- agents/
|   +-- config/
|   |   +-- agent_master_init.json           # Agent definitions
|   +-- prompts/
|       +-- orchestrators/
|       |   +-- protocol_orchestrator.txt    # System prompts
|       |   +-- csr_orchestrator.txt
|       +-- generate/
|       |   +-- generate_new_documents.txt         (used by pipeline agents)
|       |   +-- generate_existing_documents.txt   (used by pipeline agents)
|       +-- orchestrators/
|       |   +-- generate_document_orchestrator.txt (unified generate orchestrator)
|       +-- utility/
|           +-- conversation_summary.txt
|           +-- kb_research_agent.txt
+-- tools/
    +-- config/
    |   +-- agent_master_tools_init.json     # Tool definitions
    |   +-- agent_available_tools_init.json  # Agent -> tool/agent associations
    +-- prompts/
        +-- protocol/                        # 6 protocol specialist prompts
        +-- csr/                             # 8 CSR specialist prompts
        +-- generate/
            +-- generate_new_documents_planner.txt
```

### agent_available_tools_init.json format

```json
{
  "agent_available_tools": [
    {
      "agent_id": "protocol_orchestrator",
      "tools": [
        {"tool_id": "kb_search", "sequence_order": 1},
        {"tool_id": "full_protocol_objectives_endpoints", "sequence_order": 2}
      ],
      "agents": [
        {"target_agent_id": "csr_orchestrator", "sequence_order": 10, "delegation_config": {"max_depth": 2}}
      ]
    }
  ]
}
```

---

## 5. Runtime Modules

Code that executes agents at runtime lives under `src-backend-app/_agents/`:

```
_agents/
+-- _constants.py              # Tool names, message type filters, conversation windowing limits
+-- _context.py                # Context formatters (fmt_trial_context, fmt_deliverable_context, fmt_section_context)
+-- _orchestrator.py           # OrchestratorDeps, create_orchestrator_with_config()
+-- _capability_factory.py     # make_specialist_tool(), make_sub_agent_tool()
+-- _base.py                   # BaseSectionAgent, SectionAgentDeps, create_agent_with_config()
+-- _agent_config.py           # AgentConfigManager (DB queries for runtime config)
+-- _main.py                   # Factory functions for generation pipeline agents
+-- utils_citations.py         # Citation extraction utility
+-- _runtime/                  # Agents with custom execution logic
    +-- generate/
    |   +-- generate_doc_agent.py           # GenerateDocAgent (section generation)
    |   +-- generation_planner.py           # GenerateDocPlannerAgent (planning)
    |   +-- generate_existing_doc_agent.py  # GenerateExistingDocAgent (patching)
    |   +-- generate_orchestrator_tools.py  # Pipeline trigger tools for generate_document_orchestrator
    +-- conversation_summary/
    |   +-- agent_conversation_summary.py   # ConversationSummaryAgent
    +-- planning/
    |   +-- conversational_planner.py       # ResponsePlan for conversational agents
    +-- validate/
        +-- validate_orchestrator_tools.py  # Pipeline trigger tools for validator_orchestrator
        +-- validation_planner.py           # Validation planning agent
        +-- validation_check_agent.py       # Parallel validation check agent
```

### Why `_runtime/` exists separately from `_initialize/agent_master/`

| | `_initialize/agent_master/` | `_agents/_runtime/` |
|---|---|---|
| **Contains** | Config (JSON, prompts, seed data) | Code (Python classes, execution logic) |
| **When used** | Startup / init handler | Runtime / per-request |
| **Defines** | *What* an agent is | *How* an agent runs |
| **Can be changed by** | Non-developer (edit JSON/prompt) | Developer only |

Specialist tools don't need code in `_runtime/` because they're generic (the closure factory handles all of them identically). Agents in `_runtime/` have custom execution logic that can't be expressed as config: structured output types, parallel execution, thinking extraction, etc.

---

## 6. Orchestrator Lifecycle

Each user message creates a **fresh, stateless orchestrator** via `create_orchestrator_with_config()`:

1. **Intent classification**: Haiku pre-classifies the user's message (`_intent_classifier.py`). Determines `needs_specialist` and `complexity` level. Controls which tools load and output budget.
2. **Config resolution**: `CachedAgentService.get_agent_config()` reads from Redis (24h TTL) or DB fallback
3. **Conversation history**: Loaded from Redis (or DB fallback). Windowed: last 10 messages with summary, last 20 without. Only `user_input` + `agent_final` types.
4. **Scratchpad**: Auto-created for conversations. Redis-first (7-day TTL), DB persist in background.
5. **Agent creation**: `pydantic_ai.Agent()` with system prompt, model, `output_type=str`
6. **Dynamic instructions**: Trial context, deliverable context, section context, conversation history, scratchpad summary
7. **Tool registration** (adaptive based on intent):
   - Always: `get_knowledge_context`, `display_follow_up_questions`, `read_scratchpad`, `write_scratchpad`, `update_trial_parameter`, `check_parameter_consistency`
   - When attached files exist in scratchpad: `search_attached_file` (semantic search within a specific attached file using pgvector; triggers on-demand embedding if not yet indexed)
   - When `needs_specialist=True`: specialist tools (from DB) + sub-agents (from DB)
   - When `complexity='complex'`: `plan_response` (conversational planner)
   - For `generate_document_orchestrator`: pipeline generation tools via `register_generate_tools()` (`_runtime/generate/generate_orchestrator_tools.py`)
   - For `validator_orchestrator`: pipeline validation tools via `register_validate_tools()` (`_runtime/validate/validate_orchestrator_tools.py`)
8. **Output budgeting**: Dynamic `max_output_tokens` based on complexity (2K short / 4K medium / 6K long / full for specialist drafting)
9. **Execution**: `agent.run_stream()` with AG-UI adapter, streamed via WebSocket
10. **Post-turn**: Background DB persist + auto-insights extraction (Haiku)

---

## 7. Specialist Tools

Specialist tools are LLM-backed sub-agents registered as tools on an orchestrator. The LLM sees them as regular tool calls, but under the hood each one:

1. Creates a fresh `pydantic_ai.Agent()` with the specialist's system prompt and model
2. Registers `get_knowledge_context` as a tool (for evidence lookup)
3. Receives a **focused task prompt** (the orchestrator's query) + scratchpad summary — NOT the full trial/deliverable/section context or conversation history (the orchestrator already paid for that context and composes a focused query)
4. Runs with `run_stream()` and streams deltas in real-time via `ws_send` callback
5. Returns the complete text to the orchestrator

This focused-context design saves ~2-5K input tokens per specialist call by avoiding redundant context re-fetching.

The closure factory is in `_capability_factory.py:make_specialist_tool()`.

---

## 8. Agent-to-Agent Delegation

Orchestrators can delegate to other orchestrators as sub-agents. Configured via `agent_available_tools_init.json` with `target_type='agent'`.

### Context strategy (hybrid)
- Sub-agent **inherits** the parent's scratchpad (structured decisions, evidence, preferences)
- Sub-agent does **NOT** get raw conversation history
- Parent orchestrator composes a **focused query** describing what it needs
- Max delegation depth: 3 (configurable via `delegation_config.max_depth`)

### Streaming
Sub-agent output streams in real-time via `ws_send` callback with these event types:
- `SUBAGENT_TOOL_CALL` — sub-agent started (includes agent_name, query)
- `SUBAGENT_TEXT_DELTA` — incremental text (appears inline in chat bubble)
- `SUBAGENT_TOOL_RESULT` — sub-agent finished (includes full content)

These are distinct from specialist events (`SPECIALIST_TOOL_CALL` / `SPECIALIST_TEXT_DELTA` / `SPECIALIST_TOOL_RESULT`), allowing the frontend to apply different styling if desired.

The closure factory is in `_capability_factory.py:make_sub_agent_tool()`.

---

## 9. Shared Scratchpad

Redis-first working memory scoped to a conversation or job. Same pattern as conversation messages — Redis is the source of truth during the session, DB is the durable backup.

### Service: `ScratchpadService` (`my_trials/_util/scratchpad_service.py`)
- `get(key)` / `set(key, value, written_by)` / `delete(key)` / `get_all()` / `get_summary()` / `persist_to_db(db_session)`
- Redis key: `{conv:<scope_id>}:scratchpad` (Hash, 7-day TTL, same hash tag as meta/messages)
- `set()` writes to **Redis only** — zero DB latency during conversation
- `get()` reads Redis first, falls back to DB on TTL expiry (re-warms Redis on miss)
- `persist_to_db()` called from `_bg_persist_turn` after streaming — bulk upserts to `agent_scratchpad` table

### Predefined key conventions
| Key | Purpose |
|-----|---------|
| `design_decisions` | Trial design choices made during conversation |
| `user_preferences` | Stated user constraints/preferences |
| `gathered_evidence` | KB search results worth remembering |
| `open_questions` | Unresolved items |
| `current_plan` | Active execution plan for complex queries (typed PlanStep objects with status tracking) |
| `section_dependencies` | Cross-section references |
| `trial_parameters` | Canonical trial parameter registry (endpoints, sample_size, randomization, dosing, etc.) with affected_sections per parameter. Used by `update_trial_parameter` and `check_parameter_consistency` tools for cross-section coherence. |
| `attached_files` | **System-managed.** List of file/trial metadata objects attached by the user in chat. Written by `AttachedFilesService`, never by LLM tools directly. Persisted across turns; survives Redis TTL via DB fallback. |

### System-managed scratchpad keys

The keys `attached_files`, `generation_job_id`, `generation_job_type`, `validation_job_id`, and `trial_parameters` are **protected**. The `write_scratchpad` LLM tool rejects writes to these keys. They are maintained by system code only, preventing LLMs from accidentally corrupting critical state.

### Storage wrapping

`ScratchpadService.set(key, value)` wraps non-dict values as `{"value": data}` before storing in Redis. This means readers must unwrap: check `if isinstance(v, dict) and "value" in v` before using the value. The `read_scratchpad` tool does this transparently. **Code that reads the scratchpad directly** (e.g., `_orchestrator.py` reading `attached_files`) must apply the same unwrap.

### Attached files — persistence flow

When a user drags & drops files into the chat:
1. `data_hub_ids` / `kb_ids` arrive in the WebSocket action
2. `AttachedFilesService.load_from_db()` fetches metadata (title, summary, type) from DB
3. Merged with any previously attached files already in the scratchpad
4. Written back to scratchpad key `attached_files` (persists across all future turns)
5. Written to conversation meta field `attached_files` (JSON string) for reconnect replay
6. After turn: `_bg_persist_turn` merges IDs into `Conversation.chat_metadata` (`attached_data_hub_ids`, `attached_kb_ids`) — durable DB backup
7. On Redis TTL expiry: `handler_get_conversation_status` reads IDs from DB, calls `AttachedFilesService.load_from_db()` to restore, re-warms Redis meta

Maximum 10 files per conversation. On overflow, oldest files are evicted FIFO (`AttachedFilesService`, `MAX_ATTACHED_FILES = 10`).

### Integration
- Auto-created for every conversation in `create_orchestrator_with_config()`
- Registered as `read_scratchpad` / `write_scratchpad` tools on every orchestrator
- Scratchpad summary injected as dynamic instruction context
- Inherited by sub-agents during delegation

---

## 10. Conversational Planning

Two-layer approach for conversational orchestrators:

### Layer 1: Prompt-driven (always on, zero cost)
A dynamic instruction teaches orchestrators to plan complex queries by writing to scratchpad key `current_plan` before executing tools.

### Layer 2: Explicit planning tool (opt-in)
`ResponsePlan` structured LLM call in `_runtime/planning/conversational_planner.py`. Produces complexity assessment, ordered steps, and information gaps. Appears as a normal tool call in the AG-UI stream.

---

## 11. Caching Layer

`CachedAgentService` (`my_trials/_util/cached_agent_service.py`) provides a Redis-backed cache for agent, tool, and sub-agent configurations.

| Redis key pattern | Dataclass | What it caches |
|---|---|---|
| `agent:{agent_type}` | `CachedAgentConfig` | Orchestrator config (model, prompt, temperature) |
| `agent_tools:{agent_type}` | `List[CachedToolConfig]` | All tools assigned to an orchestrator |
| `agent_sub_agents:{agent_type}` | `List[CachedSubAgentConfig]` | All sub-agent delegations for an orchestrator |
| `tool:{tool_name}` | `CachedToolConfig` | Single tool config |

- TTL: 24 hours
- DB fallback on cache miss
- `initialize_cache()` warms all keys on app startup (agents, tools, tool lists, sub-agent lists)
- `invalidate(agent_type=..., tool_name=...)` clears specific keys (including sub-agent lists)

---

## 12. Adding a New Agent or Tool

### New specialist tool
1. Add entry to `tools/config/agent_master_tools_init.json` (tool_id, display_name, tool_category, tool_scope, model_id)
2. Create prompt file: `tools/prompts/{scope}/{tool_id}.txt`
3. Add to `tools/config/agent_available_tools_init.json` under the relevant agent's `tools` array
4. Run init handler: `python src-backend-app/_initialize/agent_master/handler_initialize_agent_master.py`

### New orchestrator agent
1. Add entry to `agents/config/agent_master_init.json` (agent_id, agent_name, agent_category, model_id)
2. Create prompt file: `agents/prompts/{category}/{agent_id}.txt`
3. Add tool/agent assignments to `tools/config/agent_available_tools_init.json`
4. Run init handler

### New agent-to-agent delegation
1. Add an `agents` entry in `agent_available_tools_init.json` under the parent agent
2. Run init handler

No code changes or migrations required for any of the above.

---

## 13. File Map

```
src-backend-app/
+-- _agents/                                    # Agent framework (runtime)
|   +-- _constants.py                           #   Tool names, model roles, display names, budgets
|   +-- _context.py                             #   Context formatting helpers
|   +-- _orchestrator.py                        #   Orchestrator factory + deps + trial parameter tools
|   +-- _capability_factory.py                  #   Specialist + sub-agent tool closures (with plan tracking)
|   +-- _intent_classifier.py                   #   Haiku-based query intent classification
|   +-- _base.py                                #   BaseSectionAgent + SectionAgentDeps
|   +-- _agent_config.py                        #   DB config manager (agents, tools, sub-agents)
|   +-- _main.py                                #   Factory functions
|   +-- utils_citations.py                      #   Citation extraction
|   +-- _runtime/
|       +-- generate/
|       |   +-- generate_doc_agent.py           #   Section generation agent
|       |   +-- generation_planner.py           #   Generation planner agent
|       |   +-- generate_existing_doc_agent.py  #   Existing doc patcher agent
|       |   +-- generate_orchestrator_tools.py  #   Pipeline trigger tools for generate_document_orchestrator
|       +-- validate/
|       |   +-- validate_orchestrator_tools.py  #   Pipeline trigger tools for validator_orchestrator
|       |   +-- validation_planner.py           #   Validation planning agent
|       |   +-- validation_check_agent.py       #   Parallel validation check agent
|       +-- conversation_summary/
|       |   +-- agent_conversation_summary.py   #   Conversation summary agent
|       +-- planning/
|           +-- conversational_planner.py       #   ResponsePlan for conversations
|
+-- _initialize/agent_master/                   # Agent configuration (declarative)
|   +-- handler_initialize_agent_master.py      #   Init handler (seeds DB)
|   +-- agents/config/                          #   Agent JSON definitions
|   +-- agents/prompts/                         #   Agent system prompts
|   +-- tools/config/                           #   Tool JSON definitions + associations
|   +-- tools/prompts/                          #   Tool system prompts
|
+-- my_trials/_util/
|   +-- chat_service.py                         #   Main chat orchestration + streaming
|   +-- cached_agent_service.py                 #   Redis-backed config cache
|   +-- scratchpad_service.py                   #   Shared working memory service
|   +-- attached_files_service.py               #   Attached file metadata, on-demand embed, context injection
|   +-- utils_conversation_summary.py           #   Background summarization
|   +-- utils_knowledge_base.py                 #   KB search service
|   +-- pipeline_event_writer.py                #   Dual-write: WS + ConversationCache + PipelineEventBuffer
|   +-- pipeline_event_buffer.py                #   Redis List buffer for pipeline event replay (TTL 1h)
|   +-- chat_event_buffer.py                    #   Redis List buffer for chat event replay
|
+-- _websocket/chat/
    +-- handler_chat_websocket.py               #   WebSocket entry point
    +-- handler_get_conversation_status.py      #   Conversation status + pipeline event replay
```

### DB Tables (Agent System)

| Table | Purpose |
|-------|---------|
| `agent_model_list` | Available AI models |
| `agent_master` | Agent registry (orchestrators + utility) |
| `agent_master_tool` | Tool registry (specialists + functions) |
| `agent_available_tools` | Agent -> tool/agent associations |
| `agent_scratchpad` | Shared working memory |
| `conversations` | Conversation tracking |
| `conversation_messages` | Message history with turn tracking |
| `conversation_summaries` | Periodic conversation summaries |
| `agent_jobs` | Document generation job tracking |
| `agent_job_steps` | Per-step trace with thinking + tool calls |

---

## 14. Pipeline Architecture

Both `generate_document_orchestrator` and `validator_orchestrator` run full document pipelines as **background tasks** triggered by orchestrator tool calls. They share the same session, event, and error patterns.

### Entry Point
Orchestrator pipeline tools (`trigger_new_document_generation`, `trigger_validation`, etc.) create an `AgentJob` in the DB and then `asyncio.create_task(_run_pipeline_bg(...))` to spawn the background coroutine. The tool returns immediately with a job ID — the conversation LLM output streams normally while the pipeline runs in the background.

### Session Pattern
Each pipeline **stage** opens a short-lived `async with get_multi_db_session("portal") as db:` session and closes it before the next stage begins. No session spans multiple stages. `flush()` is used only to acquire PKs within a stage; `commit()` marks all stage transitions and the final status update.

### Event Delivery — `PipelineEventWriter`
Every stage broadcasts progress via `PipelineEventWriter` (`my_trials/_util/pipeline_event_writer.py`), which simultaneously writes to three destinations:
1. **WebSocket** — direct broadcast to all connected clients in the conversation
2. **ConversationCache** — sorted-set entry for durable 7-day history
3. **PipelineEventBuffer** — Redis List at key `pipeline:stream:{job_id}`, TTL 1h (for reconnect replay)

### Reconnect Replay
`handler_get_conversation_status` reads `active_pipeline_job_id` from conversation meta, then replays events from `PipelineEventBuffer` alongside `ChatEventBuffer` so reconnecting clients see a consistent combined stream.

### AWAITING_USER Flow
When a pipeline stage needs user input (e.g., conflict resolution in the existing-doc pipeline):
1. Stage commits job status to `AWAITING_USER`, writes structured questions into `job.plan` (JSONB)
2. Background task completes — no thread is held
3. Resumed when the orchestrator calls `submit_generation_answers` (a pipeline tool)

### Error Path
On any exception, a **fresh session** opens to mark the job `FAILED` (preventing rollback cascade from the failed stage's session). `event_writer.clear_buffer()` is always called in the `finally` block — this also clears `active_pipeline_job_id` from conversation meta.

### Existing-Doc Replacement Policy
`_apply_user_answers()` is **reject-by-default**: a section's AI-generated replacement is only written when the user explicitly provides `"confirm"` / `"yes"` / `"true"` / `"1"` for that section type. Missing keys preserve the existing document content, preventing silent content destruction.

### Pipeline Stage Summary

| Pipeline | Stage 0 | Stage 1 | Stage 2 | Stage 3 | Stage 4 | Pauses? |
|----------|---------|---------|---------|---------|---------|----------|
| **New-doc generate** | Data fetch | Planning | Section generation | Consistency check | Template patch | No |
| **Existing-doc generate** | Init / resume | Planning → `AWAITING_USER` | Apply answers | Conflict detection | Selective patch | After Stage 1 |
| **Validation** | Init | Planning | Parallel checks | Synthesis | — | No |
