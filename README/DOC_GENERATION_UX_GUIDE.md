# Document Generation — Frontend & UX Guide

> **Audience:** Frontend developer building the document generation UI.
>
> **What this doc covers:** Every WebSocket message the backend sends, exactly what it contains, and exactly what UI component to render for it. Nothing else.

---

## Table of Contents
1. [Overview — How it works from the user's perspective](#1-overview)
2. [Connecting & Authentication](#2-connecting--authentication)
3. [WebSocket Actions — what you send](#3-websocket-actions--what-you-send)
4. [REST API Reference](#4-rest-api-reference)
5. [WebSocket Messages — Generation (what you receive)](#5-websocket-messages--generation-what-you-receive)
6. [WebSocket Messages — Chat (what you receive)](#6-websocket-messages--chat-what-you-receive)
7. [UX Component Spec — Generation](#7-ux-component-spec--generation)
8. [UX Component Spec — Chat](#8-ux-component-spec--chat)
9. [Full event sequences (timeline diagrams)](#9-full-event-sequences)
10. [Handling reconnects & page refresh](#10-handling-reconnects--page-refresh)
11. [Summary table](#11-summary-table)
12. [Validate Page — How it works](#12-validate-page--how-it-works)
13. [WebSocket Messages — Validation (what you receive)](#13-websocket-messages--validation-what-you-receive)
14. [UX Component Spec — Validation](#14-ux-component-spec--validation)
15. [Validate — Full event sequences](#15-validate--full-event-sequences)
16. [Attached Files — Drag & Drop Context](#16-attached-files--drag--drop-context)

---

## 1. Overview

Document generation uses a **unified chat-based orchestrator** (`generate_document_orchestrator`) that combines conversational guidance with long-running pipeline execution — the same hybrid pattern as the validator orchestrator.

### Primary flow (chat-driven)

The user opens the Generate Document page, which loads a **chat interface**. The orchestrator:

1. **Welcomes the user** with two options: "Generate New Document" or "Update Existing Document"
2. **Guides setup** — asks the user to attach files (template or existing doc) from the Data Hub via drag & drop
3. **Confirms intent** — summarizes what will happen and asks for confirmation
4. **Triggers the pipeline** — calls internal tools that start the generation pipeline as a background task
5. **Reports progress** — the user can ask for status updates; the orchestrator checks job state and reports back
6. **Handles questions** — if the pipeline pauses for user input, the orchestrator presents questions in chat and collects answers
7. **Delivers results** — reports completion with download links

### Chat entry point

| API | Purpose |
|-----|---------|
| `GET /my-trials/chat/enter/{deliverable_id}/{section_id}` | Page load — gets or creates conversation for the generate orchestrator section |
| `my_trials_deliverables_send_chat` (WebSocket) | Send chat messages to the orchestrator |

The `section_id` is the virtual section `kscribe_generate_document_orchestrator` (section_type: `virtual`, agent: `generate_document_orchestrator`).

### Pipeline execution (background)

Once the orchestrator triggers a pipeline, it runs as a background task. The two pipeline types are unchanged:

| Pipeline | What it does | Pauses for input? |
|----------|-------------|-------------------|
| **New document** | Plan → parallel section generation → consistency review → template patch | Sometimes — if the AI needs clarifying info |
| **Existing document update** | Diff planning → user confirmation → conflict detection → selective patching | Always — user must confirm each proposed replacement |

Pipeline progress is broadcast via WebSocket push messages (same `generation_*` events as before). These events arrive in parallel with chat messages.

### No separate REST or WebSocket entry points

The old generation REST routes (`/my-trials/generate/...`) and WebSocket replay actions (`my_trials_deliverables_generate_doc`, etc.) have been removed. The orchestrator's internal tools handle job creation, status checking, and answer submission. Pipeline progress events (`generation_*`) are still broadcast to the user via `websocket_manager.send_to_user()` — see section 5 for the event reference.

---

## 2. Connecting & Authentication

Connect to:
```
ws://[host]/ws
```

Authentication is via a cookie (`kitsa_access_token`). The cookie is set by the login flow and sent automatically by the browser.

Immediately on connect, the backend sends a **handshake**:
```json
{
  "type": "handshake",
  "connection_id": "ws-1-1-abc123"
}
```
Store `connection_id` — you may need it for debugging. Then you're ready to send actions.

---

## 3. WebSocket Actions — what you send

All messages you send over the WebSocket are JSON with an `"action"` field.

---

### 3.1 Chat actions

#### Send a chat message (streaming)
```json
{
  "action": "my_trials_deliverables_send_chat",
  "conversation_id": 123,
  "message": "What are the study endpoints?",
  "deliverable_id": 15,
  "section_id": 27,
  "request_id": "req-abc-123",
  "data_hub_ids": [42, 50],
  "kb_ids": [15, 23],
  "metadata": {}
}
```
`conversation_id` — obtained from the REST `enter` or `start` API calls (see section 4.2).
`section_id` — the section the chat belongs to (from `section_list` table).
`request_id` — optional. If supplied, it is echoed on every streamed response chunk — useful for in-flight deduplication.
`data_hub_ids` — optional. Array of `MyTrialDataHub` row IDs to attach as context files for this and all future turns. Omit when not attaching files.
`kb_ids` — optional. Array of `KnowledgeBase` row IDs to attach as context (can be documents or clinical trials). Omit when not attaching files.

**When `data_hub_ids` or `kb_ids` are provided:** The backend fetches metadata for each ID (title, summary, file type), merges them with any previously attached files in the conversation scratchpad, and registers a `search_attached_file` tool on the orchestrator. The agent can then semantically search within a specific file using pgvector — embeddings are generated on-demand if not yet indexed. Attached files persist across all future turns in this conversation (up to 10 files; oldest evicted FIFO).

The backend streams multiple messages back in real time (see section 6).

#### Check conversation status / replay in-flight events
```json
{
  "action": "my_trials_deliverables_get_chat_status",
  "conversation_id": 123
}
```
Send this on page load / reconnect. When Redis has cached history, the backend sends a **`conversation_history`** message first, then a **`conversation_status`** message:

```
← { "type": "conversation_history", "action": "my_trials_deliverables_get_chat_status",
    "conversation_id": 123, "messages": [...], "has_more": false,
    "stream_events": [...],        ← buffered in-flight + pipeline events (may be empty)
    "attached_files": [...]        ← list of AttachedFileInfo objects (may be empty)
  }

← { "type": "conversation_status", "action": "my_trials_deliverables_get_chat_status",
    "conversation_id": 123, "status": "in_progress", "can_send_message": false, ... }
```

If Redis has expired (cold load), only chat buffer events are sent individually (tagged `action: "my_trials_deliverables_send_chat"`), then `conversation_status` follows:
```
← { "type": "status",  "action": "my_trials_deliverables_send_chat", "message": "processing", ... }
← { "type": "THINKING_TEXT_MESSAGE_CONTENT", "action": "my_trials_deliverables_send_chat", ... }
...  (any other buffered events) ...
← { "type": "conversation_status", "action": "my_trials_deliverables_get_chat_status",
    "conversation_id": 123, "status": "in_progress", "can_send_message": false, ... }
```

If no turn was in progress, only the `conversation_status` is sent:
```json
{
  "type": "conversation_status",
  "action": "my_trials_deliverables_get_chat_status",
  "conversation_id": 123,
  "status": "active",
  "can_send_message": true,
  "time_in_current_status_seconds": 45,
  "is_stuck": false
}
```

**How to handle this on the frontend:**
- On `conversation_history`: render `messages[]` as history; process `stream_events[]` exactly as live stream events (append to bubble, etc.); restore the attached files panel from `attached_files[]` (see section 16).
- Process any events with `action: "my_trials_deliverables_send_chat"` exactly as live stream events.
- When `conversation_status` arrives, use `can_send_message` and `status` to set the UI state (show/hide spinner, enable/disable input).

`status`: `"active"` | `"in_progress"` | `"initializing"`.  
`can_send_message` — if `false`, the conversation is locked (AI is processing).  
`is_stuck` — if `true`, the conversation may be in a broken state; offer a "Reset" option.

---

## 4. REST API Reference

Use REST APIs to manage chat conversations and message history.

Base URL: `http://[host]`  Authentication: `kitsa_access_token` cookie (same as WebSocket).

---


### 4.1 Chat REST APIs

> Generation is triggered exclusively through the chat orchestrator. There are no separate generation REST endpoints.

All endpoints are under `/my-trials`. `section_id` comes from the `section_list` table — every section (Objectives, Statistical Analysis, Knowledge Base, General Chat, etc.) has a row.

#### Message shape

Every `messages` array returned by the REST endpoints uses the same flat message shape:

```json
{
  "id": 18,
  "type": "message",
  "role": "user",
  "content": "What are the primary objectives?",
  "message_type": "user_input",
  "created_at": "2026-03-24T21:39:42.983700+00:00",
  "token_count": 8,
  "metadata": {},
  "turn_group_id": "550e8400-e29b-41d4-a716-446655440000",
  "tool_name": null
}
```

**`message_type` values** — render each type differently:

| `message_type` | `role` | What to render |
|---|---|---|
| `user_input` | `user` | User's chat bubble |
| `agent_thinking` | `agent` | Collapsible "AI is thinking…" block |
| `tool_call` | `agent` | Tool invocation indicator — use `tool_name` as the label |
| `tool_result` | `agent` | Tool result (can be hidden or shown as inline context) |
| `agent_final` | `agent` | Main assistant reply bubble — use `metadata.follow_up_questions` and `metadata.references_list` |
| `pipeline_event` | `agent` | **Pipeline milestone** — a durable status row from the generate or validate pipeline. Render as a small inline status chip (e.g. "⚙ Generation started", "✅ Validation complete"). Use `metadata.event_type` to distinguish milestones and `metadata.job_id` to correlate with progress panels. These appear in conversation history when a pipeline was triggered in this conversation. |

**`turn_group_id`** — all rows belonging to one request/response turn share the same UUID. Use this to visually group `agent_thinking` → `tool_call` → `tool_result` → `agent_final` under one "agent reply" block in the UI.

**`tool_name`** — human-readable display name (e.g. `"Protocol Objectives & Endpoints"`). Populated on `tool_call` and `tool_result` rows.

**`metadata`** — only populated on `agent_final` rows:
```json
{
  "follow_up_questions": ["Should the primary objective include...?"],
  "references_list": []
}
```

**Example — one complete turn (4 rows):**
```json
[
  {
    "id": 17, "type": "message", "role": "user",
    "content": "What are the primary objectives for this NKH study?",
    "message_type": "user_input",
    "created_at": "2026-03-24T21:39:42.983700+00:00",
    "token_count": 12, "metadata": {},
    "turn_group_id": "550e8400-e29b-41d4-a716-446655440000",
    "tool_name": null
  },
  {
    "id": 18, "type": "message", "role": "agent",
    "content": "The user is asking about NKH objectives. I should search the protocol.",
    "message_type": "agent_thinking",
    "created_at": "2026-03-24T21:39:42.983734+00:00",
    "token_count": 22, "metadata": {},
    "turn_group_id": "550e8400-e29b-41d4-a716-446655440000",
    "tool_name": null
  },
  {
    "id": 19, "type": "message", "role": "agent",
    "content": "What are the primary objectives for a longitudinal NKH study?",
    "message_type": "tool_call",
    "created_at": "2026-03-24T21:39:42.983736+00:00",
    "token_count": 14, "metadata": {},
    "turn_group_id": "550e8400-e29b-41d4-a716-446655440000",
    "tool_name": "Protocol Objectives & Endpoints"
  },
  {
    "id": 20, "type": "message", "role": "agent",
    "content": "### Primary Objectives\n1. Characterize the natural history...",
    "message_type": "tool_result",
    "created_at": "2026-03-24T21:39:42.983741+00:00",
    "token_count": 189, "metadata": {},
    "turn_group_id": "550e8400-e29b-41d4-a716-446655440000",
    "tool_name": "Protocol Objectives & Endpoints"
  },
  {
    "id": 21, "type": "message", "role": "agent",
    "content": "Great question! Let me pull from the protocol...",
    "message_type": "agent_final",
    "created_at": "2026-03-24T21:39:43.291254+00:00",
    "token_count": 1109,
    "metadata": {
      "references_list": [],
      "follow_up_questions": ["Should the primary objective include a conventional trial endpoint?"]
    },
    "turn_group_id": "550e8400-e29b-41d4-a716-446655440000",
    "tool_name": null
  }
]
```

---

#### Enter chat *(call on page load — gets or creates a conversation)*
```
GET /my-trials/chat/enter/{deliverable_id}/{section_id}
```
Response:
```json
{
  "status": "success",
  "data": {
    "conversation_id": 123,
    "is_new": false,
    "title": "Statistical Analysis Plan",
    "status": "active",
    "chat_status": "active",
    "message_count": 14,
    "messages": [ ...flat message list, see shape above... ],
    "has_more": true
  }
}
```
`chat_status`: `"initializing"` | `"in_progress"` | `"active"`. If `in_progress`, the AI is still streaming — connect to WebSocket and show spinner.
`messages` — the most recent N messages. Render these and let the user scroll up to load more.

---

#### Start a new conversation *(force a fresh conversation)*
```
POST /my-trials/chat/start/{deliverable_id}/{section_id}?force_new=true
```
Same response shape as `enter`.

---

#### List all conversations for a section *(conversation history sidebar)*
```
GET /my-trials/chat/history/{deliverable_id}/{section_id}
```
Response:
```json
{
  "status": "success",
  "data": [
    { "conversation_id": 123, "title": "...", "status": "active", "message_count": 14 },
    { "conversation_id": 99,  "title": "...", "status": "active", "message_count": 5 }
  ]
}
```

---

#### Get conversation history *(with pagination)*
```
GET /my-trials/chat/detail/{deliverable_id}/{conversation_id}?limit=50&before_timestamp=2026-03-10T12:00:00
```
`before_timestamp` — ISO 8601. Omit for the latest page. Pass the timestamp of the oldest message you have to load earlier messages. The cursor is the `oldest_timestamp` from the previous response.

> `limit=50` means ~50 user/agent exchanges (each exchange may expand to 4–5 flat rows). Plan UI pagination accordingly.

Response:
```json
{
  "status": "success",
  "data": {
    "messages": [ ...flat message list, see shape above... ],
    "has_more": true,
    "oldest_timestamp": "2026-03-10T11:30:00"
  }
}
```

---

#### Load more messages *(scroll-up pagination)*
```
POST /my-trials/chat/messages/load-more
Content-Type: application/json

{
  "conversation_id": 123,
  "deliverable_id": 15,
  "limit": 50,
  "before_timestamp": "2026-03-10T11:30:00"
}
```

---

#### Delete a conversation
```
DELETE /my-trials/chat/delete/{deliverable_id}/{conversation_id}
```

---

### 4.2 Validate REST Routes

Unlike generation (chat-only), the validate pipeline also has dedicated REST routes. These are useful if you want to show a standalone validate dashboard without going through chat.

#### Start validation
```
POST /my-trials/validate/start/{trial_id}/{deliverable_id}
Content-Type: application/json

{
  "data_hub_ids": [15, 16],
  "user_intent": "Check regulatory alignment against ICH E6(R2)"
}
```
Response:
```json
{
  "status": "success",
  "data": {
    "job_id": 12,
    "deliverable_id": 42,
    "data_hub_ids": [15, 16]
  }
}
```
Cancels any existing active validation job for this deliverable, creates a new `AgentJob`, starts the pipeline in the background. Store `job_id` — you need it to submit answers and fetch status.

---

#### Get latest validation job + findings
```
GET /my-trials/validate/detail/{trial_id}/{deliverable_id}
```
Returns the most recent validation job with its full `ValidationReport`. Call this after receiving `validation_complete` over WebSocket to get the full findings.

Response:
```json
{
  "status": "success",
  "data": {
    "job_id": 12,
    "job_type": "validate_documents",
    "status": "completed",
    "current_stage": "synthesis",
    "report": {
      "overall_assessment": "Needs revision",
      "total_findings": 7,
      "critical_count": 1,
      "major_count": 3,
      "minor_count": 2,
      "informational_count": 1,
      "documents_validated": ["Protocol v1.0 Final.docx"],
      "synthesis_notes": "Validated 1 document(s) across 4 check(s).",
      "findings": [
        {
          "finding_id": "C-1",
          "severity": "critical",
          "check_type": "regulatory_alignment",
          "document_title": "Protocol v1.0 Final.docx",
          "section": "Statistical Analysis Plan",
          "finding": "Section 9.2 references ICH E9(R1) but the alpha-spending approach is non-compliant.",
          "citation": "ICH E9(R1) §2.1",
          "recommendation": "Update the alpha-spending description with explicit function and parameters."
        }
      ]
    },
    "questions_for_user": [],
    "steps": [
      {
        "id": 1,
        "stage": "validation_planning",
        "step_name": "validation_planning",
        "step_index": 1,
        "status": "completed",
        "findings_count": 0
      }
    ],
    "started_at": "2026-04-10T12:00:00",
    "completed_at": "2026-04-10T12:03:45"
  }
}
```
Returns `data: null` if no validation job exists for this deliverable.

`status` progression:
```
pending → planning → in_progress → reviewing → completed
                  ↘                           ↗
                   awaiting_user ────────────
```

---

#### Get specific validation job status
```
GET /my-trials/validate/status/{trial_id}/{deliverable_id}/{job_id}
```
Same response shape as `detail` but targets a specific `job_id`.

---

#### Submit answers to paused validation job
```
PATCH /my-trials/validate/answer/{trial_id}/{deliverable_id}/{job_id}
Content-Type: application/json

{
  "answers": {
    "0": "ICH E6(R2)",
    "1": "Phase III"
  }
}
```
Only valid when job `status = "awaiting_user"`. Returns `409` if the job is already running. Immediately resumes the pipeline in the background.

---

## 5. WebSocket Messages — Generation (what you receive)

Every generation message has these fields present on every event:

| Field | Type | Always present? | Description |
|-------|------|----------------|-------------|
| `type` | string | ✅ | Identifies the event (see below) |
| `action` | string | ✅ | Which pipeline: `my_trials_deliverables_generate_doc` or `my_trials_deliverables_generate_existing_doc` |
| `job_id` | int | ✅ | The job being run. Store this — you need it to submit answers via REST PATCH `/answer/...` |

---

### `generation_started`
*New-doc only. First event after you send the generate action.*

```json
{
  "type": "generation_started",
  "action": "my_trials_deliverables_generate_doc",
  "job_id": 7,
  "deliverable_id": 42
}
```

---

### `generation_job_status`
*Internal progress ticker. Fires at key LLM milestones.*

```json
{
  "type": "generation_job_status",
  "action": "my_trials_deliverables_generate_doc",
  "job_id": 7,
  "status": "planning",
  "stage": "planning",
  "progress_pct": 5
}
```

| `status` value | `progress_pct` | Meaning |
|---|---|---|
| `"planning"` | `5` | AI has started planning |
| `"planning_complete"` | `15` | Planning phase done, sections about to start |

> Existing-doc also emits a `generation_job_status` on job init/resume with the raw `job.status` value and `stage: "initialising"`, `progress_pct: 0`.

`progress_pct` is an integer 0–100. Use it to drive a progress bar.

---

### `generation_stage_start`
*Fired when a named pipeline stage begins.*

```json
{
  "type": "generation_stage_start",
  "action": "my_trials_deliverables_generate_doc",
  "job_id": 7,
  "stage": "section_generation",
  "section_name": "Objectives and Endpoints"
}
```

| `stage` value | What's happening |
|---|---|
| `"planning"` | AI is making a plan for the whole document |
| `"section_generation"` | AI is writing one section (`section_name` present) |
| `"consistency_review"` | AI is checking for consistency across all sections |
| `"template_patching"` | (Existing-doc) Applying confirmed replacements into the DOCX |

`section_name` is **only present** when `stage = "section_generation"`.

---

### `generation_tool_call`
*Fired each time the AI uses an internal tool (e.g. knowledge-base search).*

```json
{
  "type": "generation_tool_call",
  "action": "my_trials_deliverables_generate_doc",
  "job_id": 7,
  "tool_name": "search_knowledge_base",
  "input_summary": "HER2-positive breast cancer Phase III endpoints",
  "output_summary": "4 result(s) returned"
}
```

| `tool_name` value | Icon to show |
|---|---|
| `"search_knowledge_base"` | 🔍 Magnifying glass |
| `"validate_section_quality"` | ✅ Checkmark / shield |

---

### `generation_stage_complete`
*Fired when a stage finishes. Extra fields depend on the stage.*

**Planning complete:**
```json
{
  "type": "generation_stage_complete",
  "action": "my_trials_deliverables_generate_doc",
  "job_id": 7,
  "stage": "planning",
  "overall_confidence": 0.72,
  "questions_count": 5,
  "replacements_proposed": 3
}
```
`questions_count` — if > 0, the `awaiting_user` (or `generation_question`) event arrives immediately after.
`replacements_proposed` — only present in existing-doc flow.
`overall_confidence` — float 0–1. Show as a percentage label next to the planning step.

**Section generation complete:**
```json
{
  "type": "generation_stage_complete",
  "action": "my_trials_deliverables_generate_doc",
  "job_id": 7,
  "stage": "section_generation",
  "section_name": "Statistical Analysis Plan",
  "uncertain_fields": ["sample_size_calculation", "alpha_spending_function"],
  "confidence": 0.61,
  "error": "KB search timed out"
}
```
`uncertain_fields` — list of sub-fields the AI couldn't fill confidently. These will be **yellow-highlighted** in the output DOCX. Show a warning pill if non-empty.
`error` — only present if the section agent crashed. The pipeline continues (a stub section is used), but warn the user.

**Consistency review complete:**
```json
{
  "type": "generation_stage_complete",
  "action": "my_trials_deliverables_generate_doc",
  "job_id": 7,
  "stage": "consistency_review",
  "issues_count": 2,
  "has_errors": true
}
```
`has_errors` — if true, inconsistencies were found. They'll be yellow-highlighted in the DOCX.

---

### `awaiting_user`
*New-doc flow only. Pipeline is **paused**. User must answer before generation can continue.*

```json
{
  "type": "awaiting_user",
  "action": "my_trials_deliverables_generate_doc",
  "job_id": 7,
  "questions": [
    "What is Drug X and what is its mechanism of action?",
    "What is the primary endpoint for this Phase III study?",
    "What is the study design and who is the comparator?",
    "What is the target patient population?",
    "What are the key secondary endpoints?"
  ]
}
```

The pipeline will not move forward until the orchestrator calls `submit_generation_answers` with the user's answers (collected via chat conversation).

---

### `generation_question`
*Existing-doc flow only. Pipeline is **paused**. User must confirm or reject each proposed replacement.*

```json
{
  "type": "generation_question",
  "action": "my_trials_deliverables_generate_existing_doc",
  "job_id": 8,
  "questions": [
    "Replace 'Objectives and Endpoints' with the approved draft? Reason: Uploaded version is missing the co-primary endpoint.",
    "Replace 'Statistical Analysis Plan' with the approved draft? Reason: Uploaded uses outdated alpha-spending function."
  ]
}
```

The orchestrator collects confirm/reject decisions via chat, then calls `submit_generation_answers` with answers keyed by `section_type` and values `"confirm"` or `"reject"`.

---

### `generation_complete`
*Terminal success event. Document is ready to download.*

**New-doc:**
```json
{
  "type": "generation_complete",
  "action": "my_trials_deliverables_generate_doc",
  "job_id": 7,
  "deliverable_id": 42,
  "s3_key": "generated/42/protocol_v1_20260310.docx",
  "file_path": "https://media.example.com/authenticated/my_trials/42/protocol_v1_20260310.docx"
}
```
`file_path` — pre-built media library URL. Use this directly as the download href (no need to generate a signed URL separately). `null` if `s3_key` is `null`.

**Existing-doc:**
```json
{
  "type": "generation_complete",
  "action": "my_trials_deliverables_generate_existing_doc",
  "job_id": 8,
  "s3_key": "generated/42/patched_draft_20260310.docx",
  "sections_patched": ["objectives_endpoints", "statistical_analysis"]
}
```

If the user rejected all replacements:
```json
{
  "type": "generation_complete",
  "action": "my_trials_deliverables_generate_existing_doc",
  "job_id": 8,
  "s3_key": null,
  "sections_patched": [],
  "message": "No replacements confirmed by user."
}
```
> `sections_patched` is always an **array** — empty `[]` when no replacements were applied, or a list of section names when patches were made. (`s3_key` is `null` in the no-replacement case.)

Use `s3_key` to generate a signed download URL via the REST API.

---

### `generation_error`
*Terminal failure event.*

```json
{
  "type": "generation_error",
  "action": "my_trials_deliverables_generate_doc",
  "job_id": 7,
  "error": "Protocol not found for deliverable 42"
}
```

---

## 6. WebSocket Messages — Chat (what you receive)

> **Important:** The chat stream uses the **[AG UI protocol](https://docs.ag-ui.com/)** (from Pydantic AI's `AGUIAdapter`). Event `type` values are the AG UI standard names — all-caps strings like `TEXT_DELTA`, `TOOL_CALL_START`, etc. These are passed through directly from the agent to your WebSocket connection.

> **Specialist tools:** Each section may have one or more specialist tools configured (e.g., `full_protocol_statistical_considerations`, `csr_efficacy_evaluation`). The orchestrator calls these as regular tools, so they appear in the stream as `TOOL_CALL_START` / `TOOL_CALL_ARGS` / `TOOL_CALL_RESULT` events. The specialist's output text is streamed in real-time as `TEXT_MESSAGE_CONTENT` deltas — so the specialist answer appears inline in the chat bubble as it's being written.
>
> **Sub-agent delegations:** Orchestrators can also delegate to other orchestrator agents (e.g., `protocol_orchestrator` calling `csr_orchestrator` for cross-document references). Sub-agent output is streamed identically to specialist output — as `TEXT_MESSAGE_CONTENT` deltas that appear inline in the chat bubble. From the frontend's perspective, specialist tools and sub-agent delegations look the same: the user sees the response text stream in real-time. The `TOOL_CALL_START` event's `toolCallDisplayName` field will show the sub-agent's friendly name (e.g., "CSR Orchestrator").

### Message envelope

Every chat message received over the WebSocket has these fields injected by the backend:

| Field | Always? | Description |
|---|---|---|
| `type` | ✅ | AG UI event type (see below) |
| `action` | ✅ | Always `"my_trials_deliverables_send_chat"` |
| `conversation_id` | ✅ | Which conversation this belongs to |
| `deliverable_id` | ✅ | Which deliverable |
| `section_id` | ✅ | Which section |
| `request_id` | If sent | Echoed from the action you sent — use for deduplication |

---

### `status` — bookend events
*Sent directly by the server (not from the agent). Always the first and last message for every request.*

```json
{
  "type": "status",
  "action": "my_trials_deliverables_send_chat",
  "message": "processing",
  "conversation_id": 123,
  "deliverable_id": 15,
  "section_id": 27
}
```

`message` is `"processing"` at the start; `"complete"` at the end.  
Show a typing/loading indicator on `"processing"`, hide it on `"complete"`.

---

### `THINKING_TEXT_MESSAGE_CONTENT` — extended thinking delta
*Streamed while the AI is reasoning (extended thinking / Claude's thinking budget). Arrives as many small chunks — one per token.*

```json
{
  "type": "THINKING_TEXT_MESSAGE_CONTENT",
  "delta": "The user is asking about primary endpoints. I should cross-reference the SAP with the IB to check...",
  "action": "my_trials_deliverables_send_chat",
  "conversation_id": 123,
  "deliverable_id": 15,
  "section_id": 27
}
```

Accumulate all `delta` values into a buffer — they are partial strings. Display in a collapsible "AI is thinking…" panel. Reset the buffer when `THINKING_END` arrives.

---

### `THINKING_END` — end of one thinking block
*Signals that a complete thinking block has finished. There may be multiple thinking blocks per response.*

```json
{
  "type": "THINKING_END",
  "action": "my_trials_deliverables_send_chat",
  "conversation_id": 123,
  "deliverable_id": 15,
  "section_id": 27
}
```

The entire thinking text accumulated since the previous `THINKING_END` (or the start) is now one complete reasoning block. Collapse the thinking panel or mark it as complete.

---

### `TOOL_CALL_START` — AI is calling a tool
*Fired once per tool call, before any arguments are streamed.*

```json
{
  "type": "TOOL_CALL_START",
  "toolCallId": "call-abc123",
  "toolCallName": "get_knowledge_context",
  "toolCallDisplayName": "Search Knowledge Base",
  "action": "my_trials_deliverables_send_chat",
  "conversation_id": 123,
  "deliverable_id": 15,
  "section_id": 27
}
```

> **`toolCallDisplayName`** is a human-readable label sourced from the backend database (`AgentMasterTool.display_name`). Always use this for UI labels instead of the raw `toolCallName` — e.g. show *"🔍 Protocol Objectives & Endpoints…"* instead of `"full_protocol_objectives_endpoints"`.

> The `display_follow_up_questions` tool is internal — it is the **only** tool that never emits `TOOL_CALL_START` / `TOOL_CALL_RESULT` to the frontend. Suppress any UI indicator for it.

| `toolCallName` | What to show |
|---|---|
| `"display_follow_up_questions"` | No UI — internal tool, skip it |
| Any other value | Use `toolCallDisplayName` (e.g. `"🔍 Search Knowledge Base…"`) |

---

### `TOOL_CALL_ARGS` — tool argument chunks
*Streamed while the AI formulates the tool input. Many small chunks — concatenate them.*

```json
{
  "type": "TOOL_CALL_ARGS",
  "toolCallId": "call-abc123",
  "delta": "HER2-positive breast",
  "action": "my_trials_deliverables_send_chat",
  "conversation_id": 123,
  "deliverable_id": 15,
  "section_id": 27
}
```

Optional: display the accumulated query string inside the tool indicator so the user can see what the AI is searching for.

---

### `TOOL_CALL_RESULT` — tool finished
*Fired once per tool call with the result.*

```json
{
  "type": "TOOL_CALL_RESULT",
  "toolCallId": "call-abc123",
  "content": "Found 4 results: ...",
  "toolCallDisplayName": "Search Knowledge Base",
  "action": "my_trials_deliverables_send_chat",
  "conversation_id": 123,
  "deliverable_id": 15,
  "section_id": 27
}
```

Update the tool indicator: "🔍 Found 4 results". Dismiss it once `TEXT_DELTA` events start arriving.

**Specialist tool results:** When the tool call is for a specialist sub-agent (e.g. `statistical_analysis_specialist`), the backend also emits the full result text as an additional `TEXT_MESSAGE_CONTENT` delta immediately after the `TOOL_CALL_RESULT`. Render that text inline in the assistant message bubble as part of the final answer.

---

### `TEXT_DELTA` — response text chunk
*The final answer, streamed token-by-token. Will also appear as `TEXT_MESSAGE_CONTENT` in some configurations.*

```json
{
  "type": "TEXT_DELTA",
  "delta": "The primary endpoint for this Phase III study is progression-free survival",
  "action": "my_trials_deliverables_send_chat",
  "conversation_id": 123,
  "deliverable_id": 15,
  "section_id": 27
}
```

Append each `delta` to the assistant's message bubble in real time. Apply markdown rendering after the full message arrives (on `done`), or use an incremental markdown renderer for a smoother experience.

> Also handle `type = "TEXT_MESSAGE_CONTENT"`, `"text-delta"`, `"message-delta"` — all carry a `delta` field and mean the same thing.

---

### `USAGE` — token counts
*Fired at the end of the stream with token usage data.*

```json
{
  "type": "USAGE",
  "usage": {
    "output_tokens": 842,
    "input_tokens": 3210
  },
  "action": "my_trials_deliverables_send_chat",
  "conversation_id": 123,
  "deliverable_id": 15,
  "section_id": 27
}
```

Optional: show token count in a debug overlay. Not needed in normal UI.

---

### `done` — response complete
*Custom event emitted by the backend after all AG UI events. Carries post-processed metadata.*

```json
{
  "type": "done",
  "content": "",
  "metadata": {
    "follow_up_questions": [
      "Would you like to review the sample size calculation?",
      "Should I cross-check the endpoints against the IB?"
    ],
    "references_list": [
      { "id": "ref-1", "title": "KEYNOTE-522 Study", "source": "PubMed" }
    ]
  },
  "action": "my_trials_deliverables_send_chat",
  "conversation_id": 123,
  "deliverable_id": 15,
  "section_id": 27
}
```

- Finalize and render the message bubble with full markdown.
- Display `follow_up_questions` as suggestion chips below the message.
- Display `references_list` as a collapsible citations panel.
- Enable the input box and scroll to the bottom.

---

### `error` (chat)
*Sent by the server when the agent run fails.*

```json
{
  "type": "error",
  "action": "my_trials_deliverables_send_chat",
  "message": "Agent configuration error: agent not found for section 27",
  "conversation_id": 123,
  "deliverable_id": 15,
  "section_id": 27
}
```

Show an inline error message. The conversation status is automatically reset to `"active"` so the user can retry.

> **Always followed by `done`:** A `done` event is emitted immediately after `error` (with the same error info in `metadata`). Use `done` as the single consistent signal to enable the input box and stop spinners — handle it the same way as a successful `done`.

---

### Complete chat event sequence

```
You send:   my_trials_deliverables_send_chat { conversation_id, message, deliverable_id, section_id }

──── Bookend (start) ────────────────────────────────────────────────────────────────
Receive:  type="status", message="processing"           → show typing indicator

──── Extended thinking (repeats for each thinking block) ────────────────────────────
Receive:  type="THINKING_TEXT_MESSAGE_CONTENT", delta=" The user..." → buffer thinking text
Receive:  type="THINKING_TEXT_MESSAGE_CONTENT", delta=" I should..."  → append to buffer
Receive:  type="THINKING_END"                           → flush buffer → show thinking block

──── Orchestrator tool use (repeats for each tool call) ─────────────────────────────
Receive:  type="TOOL_CALL_START",  toolCallName="get_knowledge_context",
                                   toolCallDisplayName="Search Knowledge Base"
                                                        → show "🔍 Search Knowledge Base…"
Receive:  type="TOOL_CALL_ARGS",   delta="HER2-positive Phase III..."
                                                        → optionally show query text
Receive:  type="TOOL_CALL_RESULT", content="Found 4 results...",
                                   toolCallDisplayName="Search Knowledge Base"
                                                        → update "🔍 Found 4 results"

──── Specialist sub-agent (if orchestrator delegates to a specialist tool) ───────────
Receive:  type="TOOL_CALL_START",  toolCallName="full_protocol_statistical_analysis",
                                   toolCallDisplayName="Protocol Statistical Analysis"
                                                        → show "🤖 Protocol Statistical Analysis…"
Receive:  type="TOOL_CALL_ARGS",   delta="Draft the SAP section..."
                                                        → optionally show query text
Receive:  type="TOOL_CALL_RESULT", content="## Statistical Analysis Plan\n...",
                                   toolCallDisplayName="Protocol Statistical Analysis"
                                                        → update indicator with completion

   ← Backend immediately re-emits the specialist result as TEXT: →
Receive:  type="TEXT_MESSAGE_CONTENT", delta="## Statistical Analysis Plan\n..."
                                                        → append to message bubble
   (This TEXT_MESSAGE_CONTENT has the same text as the TOOL_CALL_RESULT.content above)

──── Orchestrator response text (if the orchestrator adds its own summary/text) ─────
Receive:  type="TEXT_DELTA", delta="The primary endpoint..."  → start/continue message bubble
Receive:  type="TEXT_DELTA", delta=" for this trial..."       → append
Receive:  type="TEXT_DELTA", delta=" is PFS at 12 months."   → append

──── Usage & completion ─────────────────────────────────────────────────────────────
Receive:  type="USAGE", usage={ output_tokens: 842 }    → (optional debug display)
Receive:  type="done",  metadata={ follow_up_questions, references_list }
                                                        → render markdown, show chips + citations
                                                           enable input, scroll to bottom
Receive:  type="status", message="complete"             → hide typing indicator
```

> **Note on `TEXT_MESSAGE_CONTENT` vs `TEXT_DELTA`:** The event type may be either `TEXT_MESSAGE_CONTENT` or `TEXT_DELTA` (and rarely `text-delta` / `message-delta`). All carry a `delta` field. Treat them identically — append `delta` to the assistant message bubble.

---

## 7. UX Component Spec — Generation

---

### Component A — Generation Progress Panel

**Opens on:** `generation_started`
**Closes on:** `generation_complete` or `generation_error`

A slide-in panel or overlay that tracks the entire pipeline. It stays open until the document is ready or an error occurs.

**Structure:**
```
┌─────────────────────────────────────────┐
│  Generating: Protocol v1 — Trial XYZ    │
│  ─────────────────────────────────      │
│  ████████████░░░░░░░░  45%              │  ← progress bar (from generation_job_status.progress_pct)
│                                         │
│  STAGES                                 │
│  ✅ Planning          Confidence: 72%   │
│  ⏳ Section writing                     │
│     ✅ Objectives & Endpoints    [⚠ 1] │
│     ⏳ Statistical Analysis Plan        │
│     ○  Eligibility Criteria             │
│     ○  Study Design                     │
│  ○  Consistency Review                  │
│  ○  Building Document                   │
│                                         │
│  LIVE ACTIVITY                          │
│  🔍 Searched KB: "HER2 Phase III..."   │
│  ✅ Validated section quality           │
│  🔍 Searched KB: "alpha-spending..."   │
└─────────────────────────────────────────┘
```

**Stage stepper states:**
- `○` Not started (grey)
- `⏳` In progress (spinner + blue)
- `✅` Complete (green checkmark)
- `⚠` Complete with warnings (amber checkmark)
- `✗` Failed (red X)

**Triggering each state:**
| State | Triggered by |
|---|---|
| In progress | `generation_stage_start` with matching `stage` |
| Complete | `generation_stage_complete` with matching `stage` |
| Failed | `generation_stage_complete` with `error` field present |

---

### Component B — Progress Bar

**Driven by:** `generation_job_status.progress_pct`

A simple animated horizontal bar. Animate smoothly to each new `progress_pct` value.
Show a text label from `status`:

| `status` | Label |
|---|---|
| `"planning"` | "AI is planning the document…" |
| `"planning_complete"` | "Planning complete" |
| `"paused_for_input"` | "Waiting for your confirmation…" |

---

### Component C — Live Activity Feed

**Driven by:** `generation_tool_call`

An auto-scrolling list of tool call events inside the progress panel.
Show the last 20 entries. Older entries can be collapsed under a "Show more" link.

Each row:
```
🔍  search_knowledge_base
    "HER2-positive breast cancer Phase III endpoints"  →  4 result(s) returned
    12:34:07
```

```
✅  validate_section_quality
    "validation_focus: completeness, regulatory compliance"  →  approved=True, score=0.9
    12:34:22
```

---

### Component D — Section Row (inside stage stepper)

**Driven by:** `generation_stage_start` (stage=section_generation) and `generation_stage_complete` (stage=section_generation)

One row per section being generated. Sections appear when their `generation_stage_start` arrives (they can run in parallel so multiple may be in-progress at once).

**Complete row with no issues:**
```
✅  Statistical Analysis Plan
```

**Complete row with uncertain fields:**
```
⚠   Statistical Analysis Plan   [⚠ 2 uncertain fields]
```
Hover tooltip on the pill shows the field names: "sample_size_calculation, alpha_spending_function".
These fields will be **yellow-highlighted** in the downloaded DOCX — tell the user that.

**Failed section:**
```
✗   Statistical Analysis Plan   [section failed — will be highlighted in doc]
```
The pipeline continues — a placeholder section is used. The document will still be generated.

---

### Component E — Questions Modal (blocking)

**Triggered by:** `awaiting_user`
**Dismissed when:** User submits answers

This is a **blocking modal** (not dismissible via backdrop click or Escape). Generation cannot continue until the user answers.

```
┌──────────────────────────────────────────────────────┐
│  We need a few details before we can continue        │
│  ─────────────────────────────────────────────────   │
│  The AI needs clarifying information to generate     │
│  an accurate document.                               │
│                                                      │
│  1. What is Drug X and what is its mechanism         │
│     of action?                                       │
│     ┌────────────────────────────────────────┐       │
│     │                                        │       │
│     └────────────────────────────────────────┘       │
│                                                      │
│  2. What is the primary endpoint for this            │
│     Phase III study?                                 │
│     ┌────────────────────────────────────────┐       │
│     │                                        │       │
│     └────────────────────────────────────────┘       │
│                                                      │
│  ... (one textarea per question)                     │
│                                                      │
│        [Cancel]    [Continue Generation ▶]           │
│              (disabled until all fields filled)       │
└──────────────────────────────────────────────────────┘
```

**On submit:** In the chat-driven flow, the user answers questions in chat. The orchestrator collects answers and calls `submit_generation_answers(job_id, answers)` with keys as zero-based string indices (`"0"`, `"1"`, ...).

**On Cancel:** The user can ignore the questions. The job stays paused in the database. The user can resume later by answering in a future chat message.

---

### Component F — Replacement Confirmation Panel (blocking)

**Triggered by:** `generation_question` (existing-doc only)
**Dismissed when:** User submits confirmations

A **full-screen side panel or modal** showing each proposed section replacement as a card the user can confirm or reject.

```
┌──────────────────────────────────────────────────────┐
│  Review proposed changes                             │
│  ─────────────────────────────────────────────────   │
│  The AI has compared your uploaded document against  │
│  the latest approved database drafts.                │
│  Please confirm which sections you want to replace.  │
│                                                      │
│  ┌─────────────────────────────────────────────┐     │
│  │ Objectives and Endpoints                    │     │
│  │ Replace with approved draft?                │     │
│  │ Reason: Uploaded version is missing the     │     │
│  │ co-primary endpoint.                        │     │
│  │                          [✗ Keep] [✓ Replace]│     │
│  └─────────────────────────────────────────────┘     │
│                                                      │
│  ┌─────────────────────────────────────────────┐     │
│  │ Statistical Analysis Plan                   │     │
│  │ Replace with approved draft?                │     │
│  │ Reason: Uploaded uses outdated              │     │
│  │ alpha-spending function.                    │     │
│  │                          [✗ Keep] [✓ Replace]│     │
│  └─────────────────────────────────────────────┘     │
│                                                      │
│       [Cancel]    [Apply confirmed changes ▶]        │
└──────────────────────────────────────────────────────┘
```

Default state for each card: **Replace** (pre-selected).

**On submit:** In the chat-driven flow, the user confirms/rejects each section in chat. The orchestrator collects decisions and calls `submit_generation_answers(job_id, answers)` with keys as `section_type` values and values as `"confirm"` or `"reject"`.

---

### Component G — Success State + Download

**Triggered by:** `generation_complete`

Replace the progress panel header with the success state.

```
┌──────────────────────────────────────────┐
│  ✅  Document Ready                      │
│                                          │
│  Your document has been generated.       │
│                                          │
│       [ ⬇ Download Document ]           │
│                                          │
│  Sections with yellow highlights         │
│  need manual review before submission.   │
│                                          │
│  ─────────────────────────────────────   │
│  (existing-doc only):                    │
│  Sections updated:                       │
│  • Objectives and Endpoints              │
│  • Statistical Analysis Plan             │
└──────────────────────────────────────────┘
```

If `s3_key` is `null`:
```
ℹ  No changes were applied — original document was kept unchanged.
```

The download button should call your REST endpoint to generate a short-lived signed URL from `s3_key`, then trigger a browser download.

Re-enable all document-edit controls after this event.

---

### Component H — Error State

**Triggered by:** `generation_error`

```
┌──────────────────────────────────────────┐
│  ✗  Generation failed                    │
│                                          │
│  Something went wrong:                   │
│  "Protocol not found for deliverable 42" │
│                                          │
│  Job ID: 7  (quote this to support)      │
│                                          │
│       [ Try Again ]                      │
└──────────────────────────────────────────┘
```

**Try Again** tells the user to ask the orchestrator to re-run generation in the chat. The orchestrator's `trigger_new_document_generation` / `trigger_existing_document_update` tools cancel the failed job automatically before starting a new one.

Mark the currently active stage step as ✗ failed.
Re-enable the "Generate" button so the user is not stuck.

---

## 8. UX Component Spec — Chat

### Component I — Chat Message Thread

**On page load:**
1. Call `GET /my-trials/chat/enter/{deliverable_id}/{section_id}`
2. Send `my_trials_deliverables_get_chat_status` over WebSocket — if the response is `replay_start`/events/`replay_end`, reconstruct the in-progress response; otherwise use the `conversation_status` to show or hide a spinner.
3. Render the `messages[]` from the REST response.
4. If `has_more = true` → show "Load earlier messages" button at the top.

**REST message shape (what comes from `enter`, `detail`, `load-more`):**

Each message object has:

| Field | Description |
|---|---|
| `id` | Row ID |
| `role` | `"user"` or `"assistant"` |
| `content` | Message text |
| `message_type` | `"user_input"` or `"agent_final"` (only visible types are returned) |
| `created_at` | ISO timestamp |
| `token_count` | Optional |
| `metadata` | Object — may contain `follow_up_questions`, `references_list` |
| `parts` | **Only on `agent_final` messages.** Array of intermediate steps for this turn. |

**`parts[]` entry shape** (each entry is an intermediate step in the agent's reasoning):

| Field | Values | Meaning |
|---|---|---|
| `message_type` | `"agent_thinking"` | Extended thinking block |
| `message_type` | `"tool_call"` | A tool was called (`tool_name` present) |
| `message_type` | `"tool_result"` | A tool returned (`tool_name` present) |
| `content` | string | Full text of the block |
| `tool_name` | string or null | Tool name (for `tool_call` / `tool_result` entries) |
| `sequence_order` | int | Order within the turn (use for chronological display) |

> **Migration note:** The old `thinking_steps` field on messages no longer exists. All reasoning history is now in `parts[]` on the `agent_final` row.

**Message bubble rendering:**
- `role: "user"` (message_type `"user_input"`) → right-aligned bubble
- `role: "assistant"` (message_type `"agent_final"`) → left-aligned bubble, supports markdown
  - `parts` where `message_type == "agent_thinking"` → render as collapsible "AI thought" block above the bubble
  - `parts` where `message_type == "tool_call"` → render as a collapsible tool-call indicator (tool_name + content as query)
- While streaming `TEXT_DELTA` / `TEXT_MESSAGE_CONTENT` chunks → append to live bubble with cursor blink

---

### Component J — Typing / Processing Indicator

**Show on:** `status` (message=`"processing"`)
**Hide on:** `status` (message=`"complete"`)

Show as three animated dots inside a left-aligned bubble. The indicator must stay visible through all `THINKING_TEXT_MESSAGE_CONTENT`, `TOOL_CALL_START`, `TOOL_CALL_ARGS`, `TOOL_CALL_RESULT`, and `TEXT_DELTA` events.

---

### Component K — AI Thinking Panel (optional)

**Driven by:** `THINKING_TEXT_MESSAGE_CONTENT` events, bookended by `THINKING_END`

A collapsible panel above or beside the message thread (e.g. a small "AI is thinking" chip that expands). Append each `THINKING_TEXT_MESSAGE_CONTENT.delta` chunk inside it as scrollable text. When `THINKING_END` arrives, mark the block as complete and allow the user to expand/collapse it. Reset on the next `THINKING_TEXT_MESSAGE_CONTENT`.

---

### Component L — Tool Call Indicator

**Show on:** `TOOL_CALL_START`
**Update on:** `TOOL_CALL_RESULT`
**Hide on:** `done`

```
🔍 Searching knowledge base...          ← TOOL_CALL_START (toolCallName="get_knowledge_context")
🔍 Found 4 results for "HER2..."        ← TOOL_CALL_RESULT (content="...")
```

---

### Component M — Conversation History Sidebar

**Load on:** `GET /my-trials/chat/history/{deliverable_id}/{section_id}`

List cards with title, message count. Clicking one calls:
```
GET /my-trials/chat/detail/{deliverable_id}/{conversation_id}
```
and renders the returned messages.

---

### Component N — Load Earlier Messages

**Trigger:** User scrolls to top, or clicks "Load earlier messages"

```
POST /my-trials/chat/messages/load-more
{ "conversation_id": 123, "deliverable_id": 15, "before_timestamp": "<oldest timestamp you have>" }
```

Prepend returned messages above the existing ones. Preserve scroll position.

---

## 9. Full event sequences

### Chat-driven new-doc generation (primary flow)

```
PAGE LOAD:
  Call:     GET /my-trials/chat/enter/{deliverable_id}/{section_id}
            (returns conversation with welcome message presenting two options)

USER PICKS "Generate New Document":
  Send:     my_trials_deliverables_send_chat { conversation_id, message: "Generate New Document", ... }
  Receive:  status (processing) → THINKING → TEXT_DELTA (orchestrator asks to attach template) → done

USER ATTACHES TEMPLATE (drag & drop from Data Hub):
  Send:     my_trials_deliverables_send_chat { ..., message: "Ready to generate", data_hub_ids: [8] }
  Receive:  status (processing)
  Receive:  THINKING → orchestrator confirms files and calls trigger_new_document_generation tool
  Receive:  TOOL_CALL_START (trigger_new_document_generation) → TOOL_CALL_RESULT (job started)
  Receive:  TEXT_DELTA ("Generation started! Job #7...") → done

  Meanwhile, generation_* events stream in parallel:
  Receive:  generation_started → generation_stage_start (planning) → ...
  Receive:  generation_stage_complete (planning) → generation_stage_start (section) → ...
  Receive:  generation_complete (s3_key, file_path)

USER ASKS FOR STATUS (optional, at any point):
  Send:     my_trials_deliverables_send_chat { ..., message: "What's the status?" }
  Receive:  TOOL_CALL_START (check_generation_status) → TOOL_CALL_RESULT (status report)
  Receive:  TEXT_DELTA ("Job #7 is 60% complete...") → done
```

### Chat-driven existing-doc update (primary flow)

```
PAGE LOAD:
  Call:     GET /my-trials/chat/enter/{deliverable_id}/{section_id}
            (returns conversation with welcome message)

USER PICKS "Update Existing Document":
  Send:     my_trials_deliverables_send_chat { ..., message: "Update Existing Document" }
  Receive:  TEXT_DELTA (orchestrator asks to attach document) → done

USER ATTACHES DOCUMENT:
  Send:     my_trials_deliverables_send_chat { ..., message: "Ready", data_hub_ids: [12] }
  Receive:  TOOL_CALL_START (trigger_existing_document_update) → TOOL_CALL_RESULT (job started)
  Receive:  TEXT_DELTA ("Update pipeline started...") → done

  Pipeline pauses for user confirmation:
  Receive:  generation_question (questions=[...])

USER CHECKS STATUS:
  Send:     my_trials_deliverables_send_chat { ..., message: "What's the status?" }
  Receive:  TOOL_CALL_START (check_generation_status) → TOOL_CALL_RESULT (AWAITING_USER + questions)
  Receive:  TEXT_DELTA (orchestrator presents questions and collects answers in chat)

USER ANSWERS QUESTIONS IN CHAT:
  Send:     my_trials_deliverables_send_chat { ..., message: "Confirm all replacements" }
  Receive:  TOOL_CALL_START (submit_generation_answers) → TOOL_CALL_RESULT (pipeline resumed)
  Receive:  TEXT_DELTA ("Answers submitted, pipeline resuming...") → done

  Receive:  generation_complete (s3_key, file_path)
```

---

### Pipeline event sequences (internal reference)

> These sequences show the raw pipeline events. In the chat-driven flow, these events arrive in parallel with chat messages. They are used by the frontend to drive the progress panel.

#### New-doc — happy path (no questions)

```
Pipeline starts (triggered by orchestrator tool or REST):
Orchestrator tool: trigger_new_document_generation(data_hub_id)
            (pipeline starts in background)

(Pipeline broadcasts events to all user connections)
            (triggers replay of all events so far + live events going forward)

Receive:    generation_started                 → Open progress panel
Receive:    generation_stage_start (planning)  → Planning step = ⏳
Receive:    generation_job_status  (pct=5)     → Progress bar → 5%
Receive:    generation_tool_call               → Activity feed row
Receive:    generation_tool_call               → Activity feed row
Receive:    generation_job_status  (pct=15)    → Progress bar → 15%
Receive:    generation_stage_complete(planning)→ Planning step = ✅, confidence badge

            [stage="section_generation" fires in parallel for each section]
Receive:    generation_stage_start (section, "Objectives & Endpoints") → row ⏳
Receive:    generation_stage_start (section, "Statistical Analysis")   → row ⏳
Receive:    generation_tool_call   (search_knowledge_base)             → feed row
Receive:    generation_stage_complete(section, "Objectives...")        → row ✅
Receive:    generation_stage_complete(section, "Statistical...", ⚠)   → row ⚠ (uncertain fields)

Receive:    generation_stage_start (consistency_review)    → Consistency step = ⏳
Receive:    generation_stage_complete(consistency_review)  → Consistency step = ✅

Receive:    generation_complete                → Success state, download button ✅
```

### New-doc — with questions (pipeline pauses)

```
Orchestrator tool: trigger_new_document_generation(data_hub_id)
(Pipeline broadcasts events to all user connections)

Receive:    generation_started
Receive:    generation_stage_start (planning)
Receive:    generation_job_status  ...
Receive:    generation_tool_call   ...
Receive:    generation_stage_complete(planning, questions_count=5)
Receive:    awaiting_user (questions=[...])    → SHOW BLOCKING MODAL

User fills in answers and clicks "Continue Generation"

Orchestrator tool: submit_generation_answers(job_id, answers)
            { "answers": {"0": "...", "1": "..."} }

(Pipeline broadcasts events to all user connections)
            (reconnect replay to receive remaining live events)

Receive:    generation_started                 → Progress panel resets
            ... (continues from section generation stage) ...
Receive:    generation_complete                → Success ✅
```

### Existing-doc — always pauses

```
Orchestrator tool: trigger_existing_document_update(data_hub_id)

Receive:    generation_job_status  (stage="initialising", pct=0)
Receive:    generation_stage_start (planning)
Receive:    generation_job_status  (status="planning", pct=5)
Receive:    generation_tool_call   ...
Receive:    generation_job_status  (status="paused_for_input", pct=20)
Receive:    generation_stage_complete(planning, replacements_proposed=3)
Receive:    generation_question (questions=[...])   → SHOW REPLACEMENT PANEL

User confirms / rejects each replacement and submits

Orchestrator tool: submit_generation_answers(job_id=8, answers={"objectives":"confirm","design":"reject",...})

Receive:    generation_complete (s3_key="...", sections_patched=[...])  → Success ✅
```

---

### Chat-driven validation (primary flow)

```
PAGE LOAD:
  Call:     GET /my-trials/chat/enter/{deliverable_id}/{section_id}
            (section_id = kscribe_validator_orchestrator virtual section)

USER INITIATES VALIDATION:
  Send:     my_trials_deliverables_send_chat { conversation_id, message: "Validate this protocol" }
  Receive:  THINKING → TEXT_DELTA (orchestrator asks user to attach documents from Data Hub) → done

USER ATTACHES DOCUMENT:
  Send:     my_trials_deliverables_send_chat { ..., message: "Validate this", data_hub_ids: [15] }
  Receive:  TOOL_CALL_START (trigger_validation) → TOOL_CALL_RESULT (job #12 started)
  Receive:  TEXT_DELTA ("Validation started! Job #12...") → done

  Meanwhile, validation_* events stream in parallel:
  Receive:  validation_started                   → Open validation progress panel
  Receive:  validation_stage_start (planning)    → Planning row = ⏳
  Receive:  validation_stage_complete (planning, tasks_count=4) → Planning = ✅
  Receive:  validation_stage_start (check_execution, total_checks=4) → Show 4 pending rows
  Receive:  validation_check_complete (structural_completeness, 3) → row ⚠ 3
  Receive:  validation_check_complete (content_quality, 0)          → row ✅
  Receive:  validation_check_complete (regulatory_alignment, 2)     → row ⚠ 2
  Receive:  validation_check_complete (internal_consistency, 0)     → row ✅
  Receive:  validation_stage_complete (check_execution, completed_checks=4)
  Receive:  validation_complete (total_findings=5, critical_count=1, overall_assessment="Needs revision")
              → Call GET /my-trials/validate/detail/{trial_id}/{deliverable_id}
              → Render findings report + findings table
```

### Validation — with questions (pipeline pauses)

```
Receive:  validation_started
Receive:  validation_stage_start (stage="validation_planning")
Receive:  validation_stage_complete (stage="validation_planning",
                                    tasks_count=3, questions_count=2)
Receive:  awaiting_user (questions=["Which ICH version?", "Phase II or III?"])
                                                 → SHOW BLOCKING MODAL

User answers in chat (or via PATCH /validate/answer/...)

Orchestrator tool: submit_validation_answers(job_id, answers)

Receive:  validation_started                     → Progress panel resets
Receive:  ... continues from check_execution ...
Receive:  validation_complete
```

---

## 10. Handling reconnects & page refresh

### Chat reconnect

If the user refreshes or navigates away **while the AI is streaming a response**, the in-flight events are buffered in Redis for 1 hour. On reconnect:

1. Connect to WebSocket.
2. Send `my_trials_deliverables_get_chat_status` with the `conversation_id`.
3. When Redis has cached history, the backend sends a single **`conversation_history`** message containing:
   - `messages[]` — full conversation history
   - `stream_events[]` — any buffered in-flight events; process these exactly as live stream events
   - `attached_files[]` — full file metadata for all currently attached files; use this to restore the attached files panel in the UI (see section 16)
4. The backend then always sends `conversation_status` as the final message. Use `can_send_message` and `status` to set the final UI state.

When Redis has expired (cold load), only any in-flight stream buffer events are sent individually, followed by `conversation_status`. Attached files are restored from the DB: `handler_get_conversation_status` reads `attached_data_hub_ids`/`attached_kb_ids` from `Conversation.chat_metadata`, rebuilds full metadata via `AttachedFilesService`, and re-warms the Redis meta cache — all transparently before the `conversation_history` message is sent.

The Redis buffer is automatically cleared after:
- The `commit_turn()` DB write completes (normal end-of-turn).
- Any error that aborts the streaming run.

---

### Document generation reconnect

If the user refreshes mid-generation, the chat conversation is restored normally via `GET /my-trials/chat/enter/{deliverable_id}/{section_id}`. The conversation history includes the orchestrator's messages about job status. The user can ask "What's the status?" and the orchestrator will call `check_generation_status` to report current pipeline state.

Pipeline progress events (`generation_*`) continue to broadcast via WebSocket as long as the pipeline is running — the user will see new events arrive after reconnecting.

---

## 11. Summary table

### Generation WebSocket messages

| Message type | When it arrives | UX Element | Blocking? |
|---|---|---|---|
| `generation_started` | Start of new-doc pipeline | Open progress panel | No |
| `generation_job_status` | Progress milestones | Animate progress bar + update status label | No |
| `generation_stage_start` | Start of each stage | Stage step → ⏳ in-progress | No |
| `generation_tool_call` | Each KB search or validation | Append row to live activity feed | No |
| `generation_stage_complete` (planning) | End of planning | Stage step → ✅, confidence badge, questions badge | No |
| `generation_stage_complete` (section) | One section done | Section row → ✅ or ⚠ with uncertain fields pill | No |
| `generation_stage_complete` (consistency) | End of review | Stage step → ✅ or ⚠ with issues count | No |
| `awaiting_user` | AI needs info (new-doc) | **Blocking questions modal** with one textarea per question | **Yes** |
| `generation_question` | AI proposes replacements (existing-doc) | **Blocking replacement confirmation panel** | **Yes** |
| `generation_complete` | Done ✅ | Success state + download button | No |
| `generation_error` | Pipeline failed ✗ | Error banner + retry button | No |

### Chat WebSocket messages

| Message type | Field to read | When it arrives | UX Element |
|---|---|---|---|
| `status` (processing) | `message` | Start of agent run | Show typing indicator |
| `THINKING_TEXT_MESSAGE_CONTENT` | `delta` | AI reasoning chunk | Append to thinking panel |
| `THINKING_END` | — | Thinking block complete | Mark thinking block done |
| `TOOL_CALL_START` | `toolCallName` | Before any tool (specialists + sub-agents) | Show relevant indicator — see label map in §6 |
| `TOOL_CALL_ARGS` | `delta` | Tool query chunks | Optional: show query building |
| `TOOL_CALL_RESULT` | `content` | Tool finished | Update indicator |
| `TEXT_DELTA` / `TEXT_MESSAGE_CONTENT` | `delta` | Response text chunk (orchestrator + specialist + sub-agent output) | Append to message bubble |
| `USAGE` | `usage` | Token counts | Optional debug display |
| `done` | `metadata` | Response finished (also follows `error`) | Render markdown, show chips + citations, enable input |
| `status` (complete) | `message` | End of agent run | Hide typing indicator |
| `error` | `message` | Agent failed | Show inline error; `done` follows immediately |
| `conversation_status` | `can_send_message`, `status` | Always the last reply to `get_chat_status` — follows any buffered events | Set spinner / input state |

### REST API quick reference

**Chat (used by both generate and validate pages)**

| Method | URL | Purpose |
|---|---|---|
| `GET` | `/my-trials/chat/enter/{deliverable_id}/{section_id}` | Open chat (get/create conversation + messages) |
| `GET` | `/my-trials/chat/history/{deliverable_id}/{section_id}` | List all conversations for section |
| `POST` | `/my-trials/chat/start/{deliverable_id}/{section_id}` | Force-start a new conversation |
| `GET` | `/my-trials/chat/detail/{deliverable_id}/{conversation_id}` | Load conversation history (paginated) |
| `POST` | `/my-trials/chat/messages/load-more` | Load earlier messages (scroll-up pagination) |
| `DELETE` | `/my-trials/chat/delete/{deliverable_id}/{conversation_id}` | Delete a conversation |

**Validate (REST-only routes — also available besides chat)**

| Method | URL | Purpose |
|---|---|---|
| `POST` | `/my-trials/validate/start/{trial_id}/{deliverable_id}` | Start validation (cancels any active job first) |
| `GET` | `/my-trials/validate/detail/{trial_id}/{deliverable_id}` | Get latest job with full `ValidationReport` |
| `GET` | `/my-trials/validate/status/{trial_id}/{deliverable_id}/{job_id}` | Get specific job status |
| `PATCH` | `/my-trials/validate/answer/{trial_id}/{deliverable_id}/{job_id}` | Submit answers to paused validation job |

---

## 12. Validate Page — How it works

The Validate page follows the same chat-first pattern as the Generate page. The `validator_orchestrator` drives the conversation and calls internal tools to trigger the pipeline.

### Chat entry point

| API | Purpose |
|-----|---------|
| `GET /my-trials/chat/enter/{deliverable_id}/{section_id}` | Page load — gets or creates conversation for the validate orchestrator |
| `my_trials_deliverables_send_chat` (WebSocket) | Send chat messages to the orchestrator |

The `section_id` corresponds to the virtual section with `section_uq_id = "kscribe_validator_orchestrator"` (section_type: `virtual`, agent: `validator_orchestrator`). Look up the integer `id` from the sections list for the deliverable and use that as `section_id`.

### Dual trigger modes

Unlike generation (chat-only), validation has **two ways to trigger**:

1. **Chat-driven (primary):** The user chats with `validator_orchestrator`. The orchestrator calls `trigger_validation` internally, then `validation_*` events stream via WebSocket.
2. **REST-direct (alternative):** Call `POST /my-trials/validate/start/{trial_id}/{deliverable_id}` directly. Useful for one-click validate buttons that bypass the chat preamble. Same `validation_*` events still arrive via WebSocket.

Both modes produce identical WebSocket events — the UX components are the same either way.

### Validation UX lifecycle

```
Page load
  → GET /chat/enter (validator orchestrator section)
  → Render chat history (Component I) — includes pipeline_event chips from prior validations
  → User chats / clicks "Validate" button

Validation running
  → validation_* WebSocket events stream in
  → Render Component P (progress panel) alongside chat

Validation done
  → validation_complete arrives
  → Call GET /validate/detail to fetch full findings report
  → Render Component Q (report banner) + Component R (findings table)
  → User can click any row to open Component S (detail drawer)
```

---

## 13. WebSocket Messages — Validation (what you receive)

Every validation event has these fields present on **every** message:

| Field | Type | Always present? | Description |
|-------|------|----------------|-------------|
| `type` | string | ✅ | Identifies the event |
| `action` | string | ✅ | Always `"my_trials_deliverables_validate"` |
| `job_id` | int | ✅ | The validation job being run |

Use `action === "my_trials_deliverables_validate"` to route these events to validation UX components and distinguish them from generation events.

---

### `validation_started`

Signals that a new validation job has begun.

```json
{
  "type": "validation_started",
  "action": "my_trials_deliverables_validate",
  "job_id": 12,
  "deliverable_id": 42,
  "document_count": 2
}
```

| Field | Description |
|-------|-------------|
| `deliverable_id` | The deliverable being validated |
| `document_count` | How many documents will be checked |

**UX:** Open the validation progress panel (Component P).

---

### `validation_stage_start`

Signals the start of a pipeline stage.

```json
{
  "type": "validation_stage_start",
  "action": "my_trials_deliverables_validate",
  "job_id": 12,
  "stage": "check_execution",
  "total_checks": 4
}
```

| `stage` value | What's happening | Extra fields |
|---|---|---|
| `"validation_planning"` | Planner is deciding which checks to run | — |
| `"check_execution"` | All check agents starting in parallel | `total_checks` (int) |

**UX:** Mark the relevant stage row as ⏳. When `stage="check_execution"`, render `total_checks` pending check rows.

---

### `validation_stage_complete`

Signals that a pipeline stage finished.

**Planning complete:**
```json
{
  "type": "validation_stage_complete",
  "action": "my_trials_deliverables_validate",
  "job_id": 12,
  "stage": "validation_planning",
  "tasks_count": 4,
  "questions_count": 0
}
```

| Field | Description |
|-------|-------------|
| `tasks_count` | Number of validation checks that will run |
| `questions_count` | If > 0, `awaiting_user` arrives immediately after (pipeline paused, must answer before checks run) |

**Check execution complete:**
```json
{
  "type": "validation_stage_complete",
  "action": "my_trials_deliverables_validate",
  "job_id": 12,
  "stage": "check_execution",
  "completed_checks": 4
}
```

**UX:** Mark the stage row ✅.

---

### `validation_check_complete`

Fired for each individual check that finishes. **Checks run in parallel — order is not guaranteed.**

```json
{
  "type": "validation_check_complete",
  "action": "my_trials_deliverables_validate",
  "job_id": 12,
  "check_type": "structural_completeness",
  "findings_count": 3
}
```

| `check_type` | What it checks |
|---|---|
| `"structural_completeness"` | Are all required sections present? |
| `"content_quality"` | Are sections adequately detailed? |
| `"regulatory_alignment"` | Do contents match ICH / FDA guidelines? |
| `"internal_consistency"` | Do sections contradict each other? |
| `"cross_document_consistency"` | Does this document match others in the deliverable? |

**UX:** Update the matching check row in Component P — show ✅ (0 findings) or ⚠ N (N findings).

---

### `awaiting_user` (validation context)

The same event type as generation, but with `action = "my_trials_deliverables_validate"`. Signals that the planner needs answers before checks can run.

```json
{
  "type": "awaiting_user",
  "action": "my_trials_deliverables_validate",
  "job_id": 12,
  "questions": [
    "Which version of ICH E6 should be used as the reference?",
    "Is this a Phase II or Phase III study?"
  ]
}
```

The pipeline will **not proceed** until answers are submitted. In chat-driven flow the user answers in chat. For REST-direct flow (or a dedicated modal), call `PATCH /my-trials/validate/answer/{trial_id}/{deliverable_id}/{job_id}` (see Component T).

**UX:** Open Component T (questions modal).

---

### `validation_complete`

All checks finished and the findings report has been synthesised.

```json
{
  "type": "validation_complete",
  "action": "my_trials_deliverables_validate",
  "job_id": 12,
  "deliverable_id": 42,
  "total_findings": 7,
  "critical_count": 1,
  "major_count": 3,
  "minor_count": 2,
  "informational_count": 1,
  "overall_assessment": "Needs revision"
}
```

| `overall_assessment` | Meaning |
|---|---|
| `"Ready for submission"` | No blocking issues found |
| `"Needs revision"` | Some issues require attention before submission |
| `"Major gaps — not submission-ready"` | Critical structural or regulatory gaps found |

**UX:** Close Component P. Call `GET /my-trials/validate/detail/{trial_id}/{deliverable_id}` to fetch the full `ValidationReport`. Render Component Q (report banner) + Component R (findings table).

---

### `validation_error`

The pipeline failed before completing.

```json
{
  "type": "validation_error",
  "action": "my_trials_deliverables_validate",
  "job_id": 12,
  "error": "All validation checks failed — no results to synthesize"
}
```

**UX:** Show an error banner. Allow the user to retry via chat or REST.

---

## 14. UX Component Spec — Validation

---

### Component P — Validation Progress Panel

**Opens on:** `validation_started`
**Updates on:** each `validation_stage_start`, `validation_stage_complete`, `validation_check_complete`
**Closes on:** `validation_complete` or `validation_error`

```
┌─────────────────────────────────────────────┐
│  Validating: Protocol v1 — Trial XYZ        │
│  ─────────────────────────────────────────  │
│  STAGES                                     │
│  ✅ Planning               4 checks planned │
│  ⏳ Running Checks                          │
│     ✅ Structural completeness   [ ⚠ 3 ]   │
│     ✅ Content quality           [   0 ]   │
│     ⏳ Regulatory alignment                 │
│     ○  Cross-document consistency           │
│  ○  Synthesis                               │
└─────────────────────────────────────────────┘
```

**Check row states:**

| Icon | State | Triggered by |
|------|-------|-------------|
| `○` | Not started | Initial render when `check_execution` stage starts |
| `⏳` | Running | Default state until `validation_check_complete` for this type |
| `✅` | Complete — no findings | `validation_check_complete` with `findings_count = 0` |
| `⚠ N` | Complete — N findings | `validation_check_complete` with `findings_count > 0` |

**Stage row states:**

| State | Triggered by |
|-------|-------------|
| `⏳` | `validation_stage_start` with matching `stage` |
| `✅` | `validation_stage_complete` with matching `stage` |

---

### Component Q — Findings Report Panel

**Triggered by:** `validation_complete`
**Data source:** `GET /my-trials/validate/detail/{trial_id}/{deliverable_id}` → `data.report`

Render the `overall_assessment` banner at the top, then the counts row, then Component R below it.

**Overall assessment banner:**

| `overall_assessment` | Banner color | Icon |
|---|---|---|
| `"Ready for submission"` | Green | ✅ |
| `"Needs revision"` | Amber | ⚠ |
| `"Major gaps — not submission-ready"` | Red | ✗ |

**Counts row:**

```
[ ✗ 1 Critical ]  [ ⚠ 3 Major ]  [ ○ 2 Minor ]  [ ℹ 1 Info ]
```

Source fields: `report.critical_count`, `report.major_count`, `report.minor_count`, `report.informational_count`.

**Full `data.report` shape (from REST response):**

```json
{
  "overall_assessment": "Needs revision",
  "total_findings": 7,
  "critical_count": 1,
  "major_count": 3,
  "minor_count": 2,
  "informational_count": 1,
  "documents_validated": ["Protocol v1.0 - Final.docx"],
  "synthesis_notes": "Validated 1 document(s) across 4 check(s).",
  "findings": [
    {
      "finding_id": "C-1",
      "severity": "critical",
      "check_type": "regulatory_alignment",
      "document_title": "Protocol v1.0 - Final.docx",
      "section": "Statistical Analysis Plan",
      "finding": "Section 9.2 references ICH E9(R1) but the alpha-spending approach described is not compliant with the addendum requirements.",
      "citation": "ICH E9(R1) §2.1",
      "recommendation": "Update the alpha-spending description to explicitly state the chosen function and its parameters per ICH E9(R1)."
    }
  ]
}
```

---

### Component R — Findings Table

A filterable, sortable table of all findings from `report.findings[]`.

**Columns:**

| Column | Source field | Rendering notes |
|--------|-------------|-----------------|
| ID | `finding_id` | e.g. `"C-1"`, `"M-2"` — prefix indicates severity |
| Severity | `severity` | Color-coded pill (see below) |
| Section | `section` | Plain text |
| Finding | `finding` | Truncated to 2 lines; expand icon |
| Check | `check_type` | Friendly label (see check_type table in §13) |
| Citation | `citation` | |

**Severity pill colors:**

| `severity` | Color |
|---|---|
| `"critical"` | Red |
| `"major"` | Amber |
| `"minor"` | Yellow |
| `"informational"` | Blue |

**Filters (multi-select):** Severity, Check type.

**On row click:** Open Component S (Finding Detail Drawer).

---

### Component S — Finding Detail Drawer

Opens on findings table row click. Slide-in drawer showing full detail for one finding.

```
┌─────────── C-1 — Critical ──────────────────┐
│                                             │
│  Check: Regulatory Alignment                │
│  Document: Protocol v1.0 - Final.docx       │
│  Section: Statistical Analysis Plan         │
│  Citation: ICH E9(R1) §2.1                  │
│                                             │
│  FINDING                                    │
│  Section 9.2 references ICH E9(R1) but the │
│  alpha-spending approach described is not   │
│  compliant with the addendum requirements.  │
│                                             │
│  RECOMMENDATION                             │
│  Update the alpha-spending description to   │
│  explicitly state the chosen function and   │
│  its parameters per ICH E9(R1).             │
│                                             │
│                               [ Close ]     │
└─────────────────────────────────────────────┘
```

**Fields to render:**

| Label | Source field |
|-------|-------------|
| ID — Severity | `finding_id` + `severity` |
| Check | `check_type` (friendly label) |
| Document | `document_title` |
| Section | `section` |
| Citation | `citation` |
| Finding | `finding` (full text) |
| Recommendation | `recommendation` |

---

### Component T — Questions Modal (validate)

Identical to Component E (generation questions modal), but triggered by `awaiting_user` with `action = "my_trials_deliverables_validate"`.

**Show modal when:** `awaiting_user` arrives and `action === "my_trials_deliverables_validate"`.

Render one labeled textarea per item in `questions[]`. Do not allow the user to dismiss without answering (validate pipeline cannot proceed otherwise).

**On submit (REST-direct flow):** Call `PATCH /my-trials/validate/answer/{trial_id}/{deliverable_id}/{job_id}`:

```json
{
  "answers": {
    "0": "ICH E6(R2)",
    "1": "Phase III"
  }
}
```

Keys are string-encoded indices matching the `questions[]` array order.

**On submit (chat-driven flow):** The user types answers in the chat input instead. The orchestrator collects answers and calls `submit_validation_answers` internally.

---

## 15. Validate — Full event sequences

### Chat-driven validation (primary flow)

```
PAGE LOAD
  ↓ GET /my-trials/chat/enter/{deliverable_id}/{section_id}
      section_id = kscribe_validator_orchestrator
  ↓ Render chat history (Component I)
      pipeline_event chips from prior runs appear inline

USER SENDS: "Validate this document" (attaches file from Data Hub)
  ↓ my_trials_deliverables_send_chat
  ← status (processing) → show typing indicator
  ← TOOL_CALL_START (trigger_validation)
  ← TOOL_CALL_RESULT (job started, job_id=12)
  ← TEXT_DELTA ("Validation started! I'll keep you updated…")
  ← done

  Meanwhile (streaming in parallel with chat):
  ← validation_started          → Open Component P
  ← validation_stage_start      (stage="validation_planning")   → Planning = ⏳
  ← validation_stage_complete   (stage="validation_planning",
                                  tasks_count=4, questions_count=0)  → Planning = ✅
  ← validation_stage_start      (stage="check_execution", total_checks=4)
                                 → Show 4 pending check rows
  ← validation_check_complete   (structural_completeness, 3)    → row ⚠ 3
  ← validation_check_complete   (content_quality, 0)            → row ✅
  ← validation_check_complete   (regulatory_alignment, 2)       → row ⚠ 2
  ← validation_check_complete   (internal_consistency, 0)       → row ✅
  ← validation_stage_complete   (stage="check_execution")       → Checks stage ✅
  ← validation_complete         (total_findings=5, critical_count=1, …)
      → Close Component P
      → GET /validate/detail → render Component Q + Component R
```

---

### Full pipeline event sequence (no questions)

```
validation_started
validation_stage_start        (stage="validation_planning")
validation_stage_complete     (stage="validation_planning",
                               tasks_count=4, questions_count=0)

validation_stage_start        (stage="check_execution", total_checks=4)

   [these arrive in parallel — order is not guaranteed]
   validation_check_complete  (check_type="structural_completeness",  findings_count=3)
   validation_check_complete  (check_type="content_quality",          findings_count=0)
   validation_check_complete  (check_type="regulatory_alignment",     findings_count=2)
   validation_check_complete  (check_type="internal_consistency",     findings_count=0)

validation_stage_complete     (stage="check_execution", completed_checks=4)
validation_complete           (total_findings=5, critical_count=1, overall_assessment="Needs revision")
```

---

### Validation with questions (pipeline pauses after planning)

```
validation_started
validation_stage_start        (stage="validation_planning")
validation_stage_complete     (stage="validation_planning",
                               tasks_count=3, questions_count=2)
awaiting_user                 (questions=["Which ICH version?", "Phase II or III?"])
    → SHOW Component T (blocking modal)

User answers (chat or PATCH /validate/answer/…)

validation_started            → Progress panel resets for new job
validation_stage_start        (stage="check_execution", total_checks=3)
   …check events…
validation_complete
```

---

### REST-direct validation (no chat preamble)

```
User clicks "Validate" button

  POST /my-trials/validate/start/{trial_id}/{deliverable_id}
  ← { job_id: 12, status: "queued" }

  WebSocket events stream exactly as above — validation_started through validation_complete
  Client handles events the same way regardless of trigger mode
```

---

## 16. Attached Files — Drag & Drop Context

Users can drag files (from the Data Hub or Knowledge Base) into the chat input to give the AI direct access to specific documents or clinical trials. Attached files persist across **all future turns** in that conversation — the user attaches once, the AI remembers.

---

### What can be attached

| Source | ID field | What it contains |
|--------|----------|-----------------|
| **Data Hub** (`MyTrialDataHub`) | `data_hub_ids` | Protocol drafts, CSRs, lab reports, any uploaded DOCX/PDF |
| **Knowledge Base** (`KnowledgeBase`) | `kb_ids` | Reference documents, published papers, or ClinicalTrials.gov entries |

---

### How to send: add `data_hub_ids` / `kb_ids` to the chat action

Include the IDs alongside the normal `my_trials_deliverables_send_chat` action. You may include them on the same message as the user's text, or on a dedicated "attach" message with an empty `message` string:

```json
{
  "action": "my_trials_deliverables_send_chat",
  "conversation_id": 123,
  "message": "Please use these documents as context.",
  "deliverable_id": 15,
  "section_id": 27,
  "data_hub_ids": [42],
  "kb_ids": [15, 23]
}
```

Both fields are **optional** and **additive** — they are merged with files already attached from previous turns. You don't need to re-send previously attached IDs.

---

### What the backend does on attach

1. Fetches title, summary, file type from DB for each ID.
2. Merges with any files already in the conversation scratchpad (`attached_files` key).
3. Registers a `search_attached_file(ref, query)` tool on the orchestrator for this turn.
4. Injects a summary of all attached files into the agent's dynamic instructions (file name, type, summary excerpt).
5. After the turn, persists IDs to `Conversation.chat_metadata` as `attached_data_hub_ids` / `attached_kb_ids` (durable DB backup).

**Overflow:** Max 10 files per conversation. When the limit is exceeded, the oldest files are evicted (FIFO).

---

### The `search_attached_file` tool

When the orchestrator wants to look for specific content in an attached file, it calls `search_attached_file`:

```
tool call:  search_attached_file("dh:42", "what is the primary endpoint?")
→ returns the top-N most relevant text chunks from that file (pgvector cosine similarity)
```

**On-demand embedding:** If the file has not been embedded before, the backend generates embeddings automatically (chunked pipeline: `text_to_embedding_items` → `embed_parallel`) before running the search. This only happens once per file — subsequent searches are instant.

---

### `AttachedFileInfo` object shape

This is the object shape inside the `attached_files[]` array (from `conversation_history` and from Redis / DB):

```json
{
  "ref": "dh:42",
  "title": "Phase 2 Dose-Finding Study Report",
  "file_type": "PDF",
  "summary": "A randomized, double-blind study evaluating three dose levels...",
  "source": "Data Hub",
  "nct_id": null,
  "phase": null,
  "status": null
}
```

For Knowledge Base clinical trials:

```json
{
  "ref": "kb:15",
  "title": "NCT04512345 — KEYNOTE-522",
  "file_type": "Clinical Trial",
  "summary": "Phase III study of pembrolizumab plus chemotherapy in TNBC...",
  "source": "Knowledge Base",
  "nct_id": "NCT04512345",
  "phase": "Phase 3",
  "status": "Completed"
}
```

| Field | Description |
|-------|-------------|
| `ref` | Stable identifier (`"dh:<id>"` or `"kb:<id>"`). Pass this to `search_attached_file`. |
| `title` | Human-readable file or trial name — use as the label in the attached files panel |
| `file_type` | `"PDF"`, `"DOCX"`, `"Clinical Trial"`, etc. — use for the icon/badge |
| `source` | `"Data Hub"` or `"Knowledge Base"` |
| `nct_id` | Non-null for ClinicalTrials.gov entries — link to `https://clinicaltrials.gov/study/{nct_id}` |
| `phase` | Trial phase (Clinical Trial items only) |
| `status` | Recruitment status (Clinical Trial items only) |

---

### Restoring attached files on reconnect / page load

When `conversation_history` arrives from `my_trials_deliverables_get_chat_status`, check `attached_files[]`:

```js
socket.on('message', (msg) => {
  if (msg.type === 'conversation_history') {
    renderMessages(msg.messages);
    if (msg.attached_files && msg.attached_files.length > 0) {
      restoreAttachedFilesPanel(msg.attached_files);   // show chips / badges
    }
  }
});
```

If `attached_files` is empty on a fresh REST `enter_chat` load but the conversation is known to have had files, they will arrive via the WebSocket `conversation_history` message instead — always wait for that before assuming no files are attached.

**Redis TTL expiry (after 7 days):** The backend automatically falls back to the DB (`attached_data_hub_ids` / `attached_kb_ids` from `Conversation.chat_metadata`), rebuilds full metadata, and re-warms Redis before sending the `conversation_history` message. The frontend receives the same `attached_files[]` either way.
