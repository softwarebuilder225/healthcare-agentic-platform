# Kitsa Agentic Platform Notes

This file is a fast-start guide for future Codex sessions working in this repo.
It complements `README/AGENT_ARCHITECTURE.md` and `CLAUDE.md` with the highest-signal implementation notes from a code audit.

## What This Repo Is

Kitsa is a regulatory document platform built around:

- conversational orchestrators for section-level and deliverable-level chat
- long-running background pipelines for document generation and validation
- DB-seeded agent and tool definitions
- Redis-backed streaming, replay, scratchpad, and config caching

Primary backend stack:

- FastAPI
- pydantic-ai
- PostgreSQL / SQLAlchemy async
- Redis
- AWS Bedrock Claude models

## Core Mental Model

There are two distinct execution modes:

1. Conversational orchestration
- Entry: chat websocket + `ChatService`
- Runtime: `_agents/_orchestrator.py`
- Output: streamed AG-UI events, persisted as conversation messages

2. Long-running job pipelines
- Entry: runtime-registered orchestrator tools such as `trigger_new_document_generation` and `trigger_validation`
- Runtime: `my_trials/generate/...` and `my_trials/validate/...`
- Output: `AgentJob` + `AgentJobStep` rows, websocket progress events, Redis replay buffers

Do not treat these as the same layer. The chat agent decides and triggers. The pipeline executes durable work in short-lived DB sessions.

## Files That Matter Most

High-value paths for most work:

- `src-backend-app/_agents/_orchestrator.py`
- `src-backend-app/_agents/_capability_factory.py`
- `src-backend-app/_agents/_agent_config.py`
- `src-backend-app/my_trials/_util/chat_service.py`
- `src-backend-app/_websocket/chat/handler_chat_websocket.py`
- `src-backend-app/_websocket/chat/handler_get_conversation_status.py`
- `src-backend-app/my_trials/_util/pipeline_event_writer.py`
- `src-backend-app/my_trials/generate/new_doc/handler_doc_generate.py`
- `src-backend-app/my_trials/generate/existing_doc/handler_existing_doc_generate.py`
- `src-backend-app/my_trials/validate/handler_validate.py`
- `src-backend-app/_initialize/agent_master/agents/config/agent_master_init.json`
- `src-backend-app/_initialize/agent_master/tools/config/agent_master_tools_init.json`
- `src-backend-app/_initialize/agent_master/tools/config/agent_available_tools_init.json`

## Agent / Tool Architecture

The intended model is DB-driven:

- `AgentMaster` defines agents
- `AgentMasterTool` defines tools
- `AgentAvailableTools` maps agent -> tool or agent -> agent delegation
- prompts live in `_initialize/agent_master/.../prompts`
- config is seeded into DB by `handler_initialize_agent_master.py`

Runtime rules:

- conversational orchestrators are assembled fresh per request
- common tools are registered in code
- specialist tools and sub-agents are loaded from DB
- generate and validate orchestrators also register Python pipeline tools at runtime

Important implication:

- config, prompts, and runtime code must stay aligned
- if tool names, categories, or expected output contracts drift, the system becomes hard to debug quickly

## Streaming Model

Chat streaming uses three persistence layers at once:

1. live websocket push
2. Redis conversation cache for durable in-session ordering
3. Redis list buffer for reconnect replay of in-flight events

Main paths:

- chat turn streaming: `my_trials/_util/chat_service.py`
- chat event replay buffer: `my_trials/_util/chat_event_buffer.py`
- reconnect handler: `_websocket/chat/handler_get_conversation_status.py`

Pipeline streaming uses:

- `PipelineEventWriter`
- Redis conversation cache
- `PipelineEventBuffer`

This is one of the strongest parts of the platform. Be careful not to break reconnect behavior when changing event payloads or sequencing.

## Pipeline Design Notes

Generation and validation pipelines follow a similar pattern:

- create `AgentJob`
- move through stage-specific statuses
- open a fresh DB session per stage or per parallel task
- emit websocket plus Redis-backed progress events
- pause in `AWAITING_USER` when needed
- resume by updating `job.result["user_answers"]`

Important implementation habit:

- keep DB sessions short-lived
- commit stage transitions explicitly
- do not hold one async session across the whole pipeline

## Scratchpad Notes

Scratchpad is shared working memory for orchestrators.

It is used for:

- attached files metadata
- current plan
- job references
- trial parameter registry
- accumulated user preferences and insights

Reserved/system-managed keys exist. Do not casually let the model overwrite pipeline-control fields.

## Known Risk Areas

These are the places where regressions are most likely:

- mismatches between seeded config and runtime expectations
- section identity mapping between planner output, DB sections, and template patching
- copy / patch behaviors that silently produce empty or over-broad document output
- replay logic that mixes persisted history with in-flight buffered deltas
- orchestrator prompts referencing tool names that do not exactly match runtime tool names

When touching generation or validation, always check both:

- the planner output contract
- the downstream stage that consumes it

## How To Work Safely Here

Before changing anything substantial:

- read the runtime file
- read the seeded JSON config for the same agent/tool
- read the corresponding prompt file
- confirm identifiers line up

When changing long-running jobs:

- verify stage status transitions
- verify `AgentJob.result` / `plan` shape
- verify emitted websocket event names
- verify reconnect/replay behavior

When changing template patching:

- verify the exact set of sections passed into `RenderedDocument`
- verify whether the patch is full-document or surgical
- verify the actual classifier mapping path in `stage_doc_filler.py`

## Useful Commands

Local backend:

```bash
source .venv/bin/activate
PYTHONPATH="../_common:_common:../src-backend-app:src-backend-app:$PYTHONPATH"
export PYTHONPATH
cd src-backend-app
uvicorn main:app --host 0.0.0.0 --port 8001 --reload
```

Initialize agent config:

```bash
python src-backend-app/_initialize/agent_master/handler_initialize_agent_master.py
```

Quick syntax check:

```bash
python -m py_compile path/to/file.py
```

Fast code search:

```bash
rg "search_term" src-backend-app _common
```

## Practical Guidance For Future Codex Sessions

- Prefer tracing one end-to-end flow before proposing architecture changes.
- For agent bugs, inspect prompt + JSON seed + runtime registration together.
- For frontend streaming bugs, inspect websocket handler + chat service + replay handler together.
- For pipeline bugs, inspect planner output, resume semantics, and patch stage as one chain.
- Be skeptical of comments that describe intended behavior; verify the consuming code.

## References

- `README/AGENT_ARCHITECTURE.md`
- `README/REGULATORY_DOC_GENERATION.md`
- `README/DOC_GENERATION_UX_GUIDE.md`
- `CLAUDE.md`
