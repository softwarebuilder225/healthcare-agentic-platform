# WebSocket API — Test Reference

**Endpoint:** `ws://localhost:8001/ws`
**Auth:** Pass the `kitsa_access_token` cookie at connection time (Postman → Headers → Cookie).

---

## Actions You Can Send

### 1. Send Chat Message

Triggers the AI agent and streams response events back.

```json
{
    "action": "my_trials_deliverables_send_chat",
    "conversation_id": 23,
    "deliverable_id": 1,
    "section_id": 1,
    "message": "What are the study endpoints?"
}
```

Optional fields:
```json
{
    "action": "my_trials_deliverables_send_chat",
    "conversation_id": 123,
    "deliverable_id": 15,
    "section_id": 27,
    "message": "What are the study endpoints?",
    "request_id": "my-trace-id-001",
    "metadata": {}
}
```

**Requirements:**
- Conversation must be in `active` status — if `in_progress`, you'll get an error back
- All three IDs must exist and be accessible to the authenticated user

---

### 2. Get Conversation Status

Check status of a conversation. Also replays any buffered in-flight events
if the agent was mid-stream when you disconnected.

```json
{
    "action": "my_trials_deliverables_get_chat_status",
    "conversation_id": 123
}
```

---

### 3. Chat-Driven Document Generation (Primary Flow)

Send a chat message to the generate document orchestrator. The orchestrator
will guide you through the flow (new doc or existing doc update) and trigger
the pipeline via its internal tools.

```json
{
    "action": "my_trials_deliverables_send_chat",
    "conversation_id": 45,
    "deliverable_id": 15,
    "section_id": 99,
    "message": "Generate New Document"
}
```

The `section_id` is the virtual section for `generate_document_orchestrator`.
To attach files from the Data Hub, include `data_hub_ids`:

```json
{
    "action": "my_trials_deliverables_send_chat",
    "conversation_id": 45,
    "deliverable_id": 15,
    "section_id": 99,
    "message": "Ready to generate",
    "data_hub_ids": [8]
}
```

---

---

## Server → Client Messages

### Chat streaming events (action: `my_trials_deliverables_send_chat`)

| `type` | When | Key fields |
|---|---|---|
| `status` | Start and end of a turn | `message`: `"processing"` or `"complete"` |
| `error` | Validation / agent failure | `message`: error description |
| `RUN_STARTED` | Agent begins | — |
| `TEXT_MESSAGE_CONTENT` | Response text chunk | `delta` |
| `THINKING_TEXT_MESSAGE_CONTENT` | Thinking chunk (extended thinking models) | `delta` |
| `THINKING_END` | Thinking block finished | — |
| `TOOL_CALL_START` | Agent is calling a tool | `toolCallId`, `toolCallName`, `toolCallDisplayName` |
| `TOOL_CALL_ARGS` | Tool argument streaming | `toolCallId`, `delta` |
| `TOOL_CALL_RESULT` | Tool finished | `toolCallId`, `content`, `toolCallDisplayName` |
| `USAGE` | Token usage | `usage.output_tokens` |
| `RUN_FINISHED` | Agent turn complete | — |

All chat events also carry: `action`, `conversation_id`, `deliverable_id`, `section_id`

**Example TOOL_CALL_START:**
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

---

### Conversation status (action: `my_trials_deliverables_get_chat_status`)

If the conversation is idle, you'll receive a `conversation_status` message:

```json
{
    "type": "conversation_status",
    "action": "my_trials_deliverables_get_chat_status",
    "conversation_id": 123,
    "status": "active",
    "can_send_message": true,
    "time_in_current_status_seconds": 12,
    "is_stuck": false
}
```

`status` values: `initializing` | `in_progress` | `active` | `closed` | `archived`

Conversations stuck in `initializing` or `in_progress` for > 10 minutes are auto-reset to `active`.

If Redis has a cached history, you'll instead receive a `conversation_history` message (reconnect replay):

```json
{
    "type": "conversation_history",
    "action": "my_trials_deliverables_get_chat_status",
    "conversation_id": 123,
    "messages": [ /* last 50 conversation messages */ ],
    "has_more": false,
    "stream_events": [ /* in-flight chat events + active pipeline events, in order */ ]
}
```

`stream_events` combines the `ChatEventBuffer` (WS events from the current/last chat turn) and the `PipelineEventBuffer` (pipeline progress events for the active job, if any). This gives the reconnecting client a single ordered snapshot of everything that happened since it disconnected.

---

### Document generation pipeline events (broadcast by background pipelines)

| `type` | Meaning |
|---|---|
| `generation_started` | Job kicked off |
| `generation_stage_start` | A pipeline stage began (`stage`: `planning`, `section_generation`, etc.) |
| `generation_stage_complete` | Stage finished |
| `generation_job_status` | Progress update (`progress_pct`, `status`) |
| `awaiting_user` | Job paused — waiting for answers (new-doc planning) |
| `generation_question` | Job paused — proposed replacements for review (existing-doc planning) |
| `generation_complete` | Entire job done |
| `generation_error` | Something failed |

---

### Validation pipeline events (broadcast by background pipelines)

| `type` | Meaning |
|---|---|
| `validation_started` | Validation job kicked off |
| `validation_stage_start` | A pipeline stage began (`stage`: `planning`, `check_execution`, etc.) |
| `validation_stage_complete` | Stage finished |
| `validation_check_complete` | A single check finished (`check_type`, `section_type`, `passed`, `severity`) |
| `validation_complete` | Entire validation done (`total_checks`, `passed`, `failed`) |
| `validation_error` | Something failed |

---

## Quick Test Sequence in Postman

1. Connect to `ws://localhost:8001/ws` with the cookie header
2. Send `my_trials_deliverables_get_chat_status` → confirm `"can_send_message": true`
3. Send `my_trials_deliverables_send_chat` → watch streaming events
4. Send `my_trials_deliverables_get_chat_status` again after streaming stops → confirm back to `active`
