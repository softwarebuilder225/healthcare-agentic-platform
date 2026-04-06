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

---

## 1. Overview

There are two generation flows:

| Flow | How pipeline starts | WebSocket action role | Pauses for input? |
|------|--------------------|-----------------------|-------------------|
| **New document** | REST API call | Replay state for reconnecting clients | Sometimes — if the AI needs clarifying info |
| **Patch existing document** | REST API call | Replay state for reconnecting clients | Always — user must confirm each proposed replacement |

> **Important:** Both flows are **started via REST**. The WebSocket actions (`my_trials_deliverables_generate_doc` and `my_trials_deliverables_generate_existing_doc`) are only for state restoration — they replay past events to a reconnecting client so the frontend can reconstruct the full UI state. They do not start a pipeline.

Live progress for both flows arrives as WebSocket push messages. There is no polling.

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

### 3.1 Generation actions

#### Reconnect / replay new-doc state *(call after connecting or reconnecting to WebSocket)*
```json
{
  "action": "my_trials_deliverables_generate_doc",
  "deliverable_id": 42
}
```
This action does **not** start a pipeline. It instructs the backend to replay all past events for the latest job on this deliverable — in the correct order — so the frontend can reconstruct the full UI state.

Send this immediately after connecting (or reconnecting) to the WebSocket whenever the user is on the generation page. The backend finds the latest job automatically; `job_id` is not needed.

> **To start the pipeline**, use the REST API: `POST /my-trials/generate/new/{trial_id}/{deliverable_id}` (enter) or `POST /my-trials/generate/new/start/{trial_id}/{deliverable_id}` (force new job).

#### Start an existing-document patch
```json
{
  "action": "my_trials_deliverables_generate_existing_doc",
  "deliverable_id": 42,
  "data_hub_id": 8
}
```
`data_hub_id` — the ID of the Data Hub record whose S3 document will be used as the existing DOCX to patch. The backend resolves the S3 key internally.

#### Submit answers to a paused new-doc job (`awaiting_user`)
```json
{
  "action": "my_trials_deliverables_generate_answer",
  "job_id": 7,
  "answers": {
    "0": "value for question at index 0",
    "1": "value for question at index 1",
    "2": "value for question at index 2"
  }
}
```
Keys are **string indices** (`"0"`, `"1"`, …) matching the position of each question in the `questions` array that arrived in the `awaiting_user` event.
Values are **free-text answers** from the user.

#### Submit confirm/reject answers to a paused existing-doc job (`generation_question`)
```json
{
  "action": "my_trials_deliverables_generate_existing_doc_answer",
  "job_id": 8,
  "answers": {
    "Section 11.1 DOSING": "confirm",
    "Section 7.0 OBJECTIVES": "reject"
  }
}
```
Keys are the **section labels from the question text** (i.e. the identifiers the AI uses in each question string).
Values are **`"confirm"`** or **`"reject"`** only.

> **Note:** These are two **separate** WebSocket actions — use `my_trials_deliverables_generate_answer` for new-doc and `my_trials_deliverables_generate_existing_doc_answer` for existing-doc.

---

### 3.2 Chat actions

#### Send a chat message (streaming)
```json
{
  "action": "my_trials_deliverables_send_chat",
  "conversation_id": 123,
  "message": "What are the study endpoints?",
  "deliverable_id": 15,
  "section_id": 27,
  "request_id": "req-abc-123",
  "metadata": {}
}
```
`conversation_id` — obtained from the REST `enter` or `start` API calls (see section 4.2).
`section_id` — the section the chat belongs to (from `section_list` table).
`request_id` — optional. If supplied, it is echoed on every streamed response chunk — useful for in-flight deduplication.

The backend streams multiple messages back in real time (see section 6).

#### Check conversation status / replay in-flight events
```json
{
  "action": "my_trials_deliverables_get_chat_status",
  "conversation_id": 123
}
```
Send this on page load / reconnect. The backend **always** responds with a `conversation_status` message as the final reply. If a streaming turn was in progress when you disconnected, the buffered AG-UI events are sent first (as normal `my_trials_deliverables_send_chat` events), then `conversation_status` follows:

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
- Process any events with `action: "my_trials_deliverables_send_chat"` exactly as live stream events (append to bubble, etc.).
- When `conversation_status` arrives, use `can_send_message` and `status` to set the UI state (show/hide spinner, enable/disable input).

`status`: `"active"` | `"in_progress"` | `"initializing"`.  
`can_send_message` — if `false`, the conversation is locked (AI is processing).  
`is_stuck` — if `true`, the conversation may be in a broken state; offer a "Reset" option.

---

## 4. REST API Reference

Use REST APIs to:
- Start a generation job without a live WebSocket (fire-and-forget, then poll or reconnect later)
- Load a previous job's status and steps when the page loads
- Manage chat conversations and message history

Base URL: `http://[host]`  Authentication: `kitsa_access_token` cookie (same as WebSocket).

---

### 4.1 Document Generation APIs

The generation API mirrors the chat API pattern: each flow has three operations — **enter** (page-load), **start** (force new job), and **detail** (load full history).

---

#### New-doc: Enter *(primary page-load call)*
```
POST /my-trials/generate/new/{trial_id}/{deliverable_id}
```
- If an active or completed job exists → returns it immediately (full `JobStatusResponse`)  
- If no job exists → creates a `PENDING` job, starts the pipeline, returns the new job state  

You never need to store `job_id` across sessions — this endpoint always returns the current job.

Response — **job exists (or just created):**
```json
{
  "status": "success",
  "data": {
    "job_id": 7,
    "job_type": "generate_new_doc",
    "status": "awaiting_user",
    "current_stage": "planning",
    "output_s3_key": null,
    "uploaded_s3_key": null,
    "questions_for_user": [
      "What is Drug X and its mechanism of action?",
      "What is the primary endpoint?"
    ],
    "error": null,
    "started_at": "2026-03-10T12:00:00+00:00",
    "completed_at": null,
    "steps": [
      {
        "id": 1,
        "stage": "planning",
        "step_name": "generation_planning",
        "step_index": 0,
        "status": "completed",
        "started_at": "2026-03-10T12:00:01+00:00",
        "completed_at": "2026-03-10T12:00:45+00:00",
        "uncertain_fields": [],
        "thinking_steps": [
          { "type": "thinking", "content": "The user wants to generate a Phase III protocol..." }
        ]
      },
      {
        "id": 2,
        "stage": "section_generate",
        "step_name": "objectives_endpoints",
        "step_index": 1,
        "status": "completed",
        "uncertain_fields": ["primary_endpoint", "sample_size_rationale"],
        "thinking_steps": [
          { "type": "thinking", "content": "For the Objectives section I need to..." }
        ]
      }
    ]
  }
}
```

**Page-load decision tree:**
```
POST /new/enter  →  data: null (never happens — auto-creates job)
                 →  status: "completed"     → show download button (output_s3_key set)
                 →  status: "awaiting_user" → show answer modal (questions_for_user)
                 →  status: "in_progress"   → open progress panel + connect WebSocket
                 →  status: "failed"        → show error state + "Regenerate" button
                 →  status: "cancelled"     → show "Regenerate" button
                 →  status: "pending"       → connect WebSocket (pipeline starting soon)
```

For active jobs (`pending`, `planning`, `in_progress`, `reviewing`): after this call, connect to WebSocket. The `steps[]` from REST give you history; WebSocket events stream live progress going forward.

---

#### New-doc: Force start *(regenerate — user explicitly clicking "Regenerate")*
```
POST /my-trials/generate/new/start/{trial_id}/{deliverable_id}
Content-Type: application/json

{ "data_hub_id": 8 }
```
`data_hub_id` — the Data Hub record whose S3 document is used as the DOCX template for the new generation.

Cancels any active job (marks it `"cancelled"`) and immediately creates a new `PENDING` job and fires the pipeline.

Response:
```json
{
  "status": "success",
  "message": "New generation job started",
  "data": { "job_id": 9, "deliverable_id": 42, "data_hub_id": 8 }
}
```
After this call, connect to WebSocket using the returned `job_id`, or call the enter endpoint on next page load.

---

#### New-doc: Detail *(load full history without triggering pipeline)*
```
GET /my-trials/generate/new/detail/{trial_id}/{deliverable_id}
```
Returns the latest new-doc job + full step history (including `thinking_steps`).  
Returns `data: null` if no job exists.

Use this when you want a read-only snapshot without risking auto-creation (e.g. summary panels, analytics views).

---

#### Existing-doc: Enter *(primary page-load call)*
```
POST /my-trials/generate/existing/{trial_id}/{deliverable_id}
```
- If a job exists → returns it (active or completed)  
- If no job exists → returns `data: null` (user needs to upload a file first)  

Unlike new-doc, no job is auto-created here because a Data Hub record (`data_hub_id`) pointing to the file to patch is required before the pipeline can start.

Response — **no job yet:**
```json
{
  "status": "success",
  "message": "No existing-doc job found for this deliverable",
  "data": null
}
```
Show the file-upload screen. Once the user uploads, call `POST /existing/start`.

Response — **job exists:** same `JobStatusResponse` shape as new-doc above, with `job_type: "patch_existing_doc"`.

---

#### Existing-doc: Force start *(upload + start)*
```
POST /my-trials/generate/existing/start/{trial_id}/{deliverable_id}
Content-Type: application/json

{ "data_hub_id": 8 }
```
`data_hub_id` — the Data Hub record whose S3 document is the existing DOCX to patch. The backend resolves the S3 key internally.

Cancels any active patch job, creates a new one with the uploaded file, and fires the pipeline.

Response:
```json
{
  "status": "success",
  "message": "Existing-doc patch pipeline started",
  "data": { "job_id": 8, "deliverable_id": 42, "data_hub_id": 8 }
}
```

---

#### Existing-doc: Detail *(load full history)*
```
GET /my-trials/generate/existing/detail/{trial_id}/{deliverable_id}
```
Same as new-doc detail — read-only snapshot of the latest patch job.

---

#### Get job status by ID *(when `job_id` is already known)*
```
GET /my-trials/generate/status/{trial_id}/{deliverable_id}/{job_id}
```
Same `JobStatusResponse` shape as the enter/detail endpoints above. Use this to poll a specific job (e.g. after submitting answers).

**`status` field values:**

| `status` | UI state |
|---|---|
| `"pending"` | Spinner — job created but not started yet |
| `"planning"` | Progress panel open, planning step ⏳ |
| `"in_progress"` | Progress panel open, sections being generated |
| `"reviewing"` | Progress panel open, consistency review ⏳ |
| `"awaiting_user"` | Show blocking modal — `questions_for_user` contains the questions |
| `"completed"` | Success state — `output_s3_key` is ready for download |
| `"failed"` | Error state — `error` contains the message |
| `"cancelled"` | Job was cancelled (e.g. by a force-start) — show "Regenerate" button |

**`steps[]` fields:**

| Field | Description |
|---|---|
| `stage` | `"planning"` / `"section_generate"` / `"consistency_review"` / `"template_patch"` |
| `step_name` | Section type name (e.g. `"objectives_endpoints"`) or `"generation_planning"` |
| `status` | `"pending"` / `"in_progress"` / `"completed"` / `"failed"` |
| `uncertain_fields` | List of field names that will be yellow-highlighted in the DOCX |
| `thinking_steps` | Array of `{type: "thinking", content: "..."}` objects — the AI's reasoning for this step |

`thinking_steps` is what lets you reconstruct the "what the AI did" history panel after a page refresh.

---

#### Submit answers to a paused job
```
PATCH /my-trials/generate/answer/{trial_id}/{deliverable_id}/{job_id}
Content-Type: application/json

{
  "answers": {
    "0": "Drug X is a HER2-targeted monoclonal antibody...",
    "1": "The primary endpoint is progression-free survival at 12 months."
  }
}
```
Response:
```json
{ "status": "success", "message": "Answers submitted; pipeline resuming", "data": { "job_id": 7 } }
```
The pipeline resumes as a background task. Connect (or re-connect) to the WebSocket to receive live progress events from that point.

---

### 4.2 Chat REST APIs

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

The pipeline will not move forward until you send back `my_trials_deliverables_generate_answer` with answers for all questions.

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

Send back answers using **`my_trials_deliverables_generate_existing_doc_answer`** (not `my_trials_deliverables_generate_answer`) with `"confirm"` or `"reject"` as values, keyed by the section label from each question string.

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

**On submit**, send:
```json
{
  "action": "my_trials_deliverables_generate_answer",
  "job_id": 7,
  "answers": {
    "0": "<user's answer to question 0>",
    "1": "<user's answer to question 1>",
    "2": "<user's answer to question 2>"
  }
}
```
Keys are the zero-based string index of each question.

**On Cancel:** Do not send anything. The job stays paused in the database. The user can resume later by re-opening the generation panel (reconnect logic in section 7 handles this).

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

**On submit**, send:
```json
{
  "action": "my_trials_deliverables_generate_existing_doc_answer",
  "job_id": 8,
  "answers": {
    "Section 11.1 DOSING": "confirm",
    "Section 7.0 OBJECTIVES": "reject"
  }
}
```
Keys are the section labels extracted from each question string; values are `"confirm"` or `"reject"`.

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

**Try Again** calls `POST /my-trials/generate/new/start/{trial_id}/{deliverable_id}` (or the `/existing/start` variant), which cancels the failed job and immediately starts a fresh one.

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

### New-doc — happy path (no questions)

```
You call:   REST POST /my-trials/generate/new/{trial_id}/{deliverable_id}
            (pipeline starts in background)

You send:   my_trials_deliverables_generate_doc { deliverable_id }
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
You call:   REST POST /my-trials/generate/new/{trial_id}/{deliverable_id}
You send:   my_trials_deliverables_generate_doc { deliverable_id }

Receive:    generation_started
Receive:    generation_stage_start (planning)
Receive:    generation_job_status  ...
Receive:    generation_tool_call   ...
Receive:    generation_stage_complete(planning, questions_count=5)
Receive:    awaiting_user (questions=[...])    → SHOW BLOCKING MODAL

User fills in answers and clicks "Continue Generation"

You call:   REST PATCH /my-trials/generate/answer/{trial_id}/{deliverable_id}/{job_id}
            { "answers": {"0": "...", "1": "..."} }

You send:   my_trials_deliverables_generate_doc { deliverable_id }
            (reconnect replay to receive remaining live events)

Receive:    generation_started                 → Progress panel resets
            ... (continues from section generation stage) ...
Receive:    generation_complete                → Success ✅
```

### Existing-doc — always pauses

```
You send:   my_trials_deliverables_generate_existing_doc

Receive:    generation_job_status  (stage="initialising", pct=0)
Receive:    generation_stage_start (planning)
Receive:    generation_job_status  (status="planning", pct=5)
Receive:    generation_tool_call   ...
Receive:    generation_job_status  (status="paused_for_input", pct=20)
Receive:    generation_stage_complete(planning, replacements_proposed=3)
Receive:    generation_question (questions=[...])   → SHOW REPLACEMENT PANEL

User confirms / rejects each replacement and submits

You send:   my_trials_deliverables_generate_existing_doc_answer (job_id=8, answers={"Section 11.1 DOSING":"confirm","Section 7.0 OBJECTIVES":"reject",...})

Receive:    generation_complete (s3_key="...", sections_patched=[...])  → Success ✅
```

---

## 10. Handling reconnects & page refresh

### Chat reconnect

If the user refreshes or navigates away **while the AI is streaming a response**, the in-flight events are buffered in Redis for 1 hour. On reconnect:

1. Connect to WebSocket.
2. Send `my_trials_deliverables_get_chat_status` with the `conversation_id`.
3. The backend sends any buffered events first (tagged `action: "my_trials_deliverables_send_chat"`), then always sends `conversation_status` last.
4. Process the buffered events exactly as live stream events. Use `conversation_status.can_send_message` to decide final UI state.

The Redis buffer is automatically cleared after:
- The `commit_turn()` DB write completes (normal end-of-turn).
- Any error that aborts the streaming run.

---

### Document generation reconnect

The WebSocket is closed on navigation. If the user refreshes mid-generation:

1. On mount, call the **enter** endpoint — no stored `job_id` required:
   ```
   POST /my-trials/generate/new/{trial_id}/{deliverable_id}
   ```
   (or `POST /existing/{...}` for the patch flow)
2. Act based on `status` in the response:
   *(See table below)*
3. For active new-doc jobs (`in_progress`, `planning`, `reviewing`, `pending`, `awaiting_user`) — after connecting to the WebSocket, send the replay action:
   ```json
   { "action": "my_trials_deliverables_generate_doc", "deliverable_id": 42 }
   ```
   The backend reads the DB and re-emits every past event in sequence (`generation_started` → planning → sections → review → current state). This reconstructs the full progress panel UI without any stored local state.



| `status` from REST | Action |
|---|---|
| `data: null` | No job yet — show initial screen (only possible for existing-doc enter). |
| `"awaiting_user"` | Re-show the questions modal. Questions are in `questions_for_user`. |
| `"in_progress"` or `"planning"` | Show "Generation is still running…" — reconnect to the WebSocket and continue listening. |
| `"reviewing"` | Same as above. |
| `"completed"` | Skip to success state. Show the download button with `output_s3_key`. |
| `"failed"` | Show the error state + "Try Again" button. |
| `"cancelled"` | Show "Regenerate" button. |
| `"pending"` | Connect to WebSocket — pipeline starting soon. |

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

| Method | URL | Purpose |
|---|---|---|
| `POST` | `/my-trials/generate/new/{trial_id}/{deliverable_id}` | Enter new-doc flow (page-load; auto-creates + starts if no job) |
| `POST` | `/my-trials/generate/new/start/{trial_id}/{deliverable_id}` | Force-start new-doc (cancel active → create new; body: `{"data_hub_id": int}`) |
| `GET` | `/my-trials/generate/new/detail/{trial_id}/{deliverable_id}` | Load latest new-doc job + full history (read-only) |
| `POST` | `/my-trials/generate/existing/{trial_id}/{deliverable_id}` | Enter existing-doc flow (returns job or null) |
| `POST` | `/my-trials/generate/existing/start/{trial_id}/{deliverable_id}` | Force-start existing-doc (body: `{"data_hub_id": int}`) |
| `GET` | `/my-trials/generate/existing/detail/{trial_id}/{deliverable_id}` | Load latest existing-doc job + full history (read-only) |
| `GET` | `/my-trials/generate/status/{trial_id}/{deliverable_id}/{job_id}` | Poll a specific job by ID |
| `PATCH` | `/my-trials/generate/answer/{trial_id}/{deliverable_id}/{job_id}` | Submit answers to paused job |
| `GET` | `/my-trials/chat/enter/{deliverable_id}/{section_id}` | Open chat (get/create conversation + messages) |
| `GET` | `/my-trials/chat/history/{deliverable_id}/{section_id}` | List all conversations for section |
| `POST` | `/my-trials/chat/start/{deliverable_id}/{section_id}` | Force-start a new conversation |
| `GET` | `/my-trials/chat/detail/{deliverable_id}/{conversation_id}` | Load conversation history (paginated) |
| `POST` | `/my-trials/chat/messages/load-more` | Load earlier messages (scroll-up pagination) |
| `DELETE` | `/my-trials/chat/delete/{deliverable_id}/{conversation_id}` | Delete a conversation |
