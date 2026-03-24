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

### 3. Replay New-Doc Generation

Catch up on a document generation job after reconnecting.
The job must have been started via the REST API first.

```json
{
    "action": "my_trials_deliverables_generate_doc",
    "deliverable_id": 15,
    "job_id": 42
}
```

---

### 4. Replay Existing-Doc Generation

```json
{
    "action": "my_trials_deliverables_generate_existing_doc",
    "deliverable_id": 15,
    "job_id": 42
}
```

---

### 5. Submit Answers — New-Doc Job

Submit user answers when a new-doc job is paused waiting for input.

```json
{
    "action": "my_trials_deliverables_generate_answer",
    "job_id": 42,
    "answers": {
        "0": "confirmed",
        "1": "skip",
        "full_protocol_objectives_endpoints": "replace"
    }
}
```

---

### 6. Submit Answers — Existing-Doc Job

Confirm or reject each section when an existing-doc job is paused.

```json
{
    "action": "my_trials_deliverables_generate_existing_doc_answer",
    "job_id": 42,
    "answers": {
        "full_protocol_objectives_endpoints": "confirm",
        "full_protocol_study_design": "reject"
    }
}
```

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

---

### Document generation events (action: `my_trials_deliverables_generate_doc`)

| `type` | Meaning |
|---|---|
| `generation_started` | Job kicked off |
| `generation_stage_start` | A pipeline stage began (`stage`: `planning`, `section_generation`, etc.) |
| `generation_stage_complete` | Stage finished |
| `generation_job_status` | Progress update (`progress_pct`, `status`) |
| `awaiting_user` | Job paused — waiting for answers |
| `generation_complete` | Entire job done |
| `error` | Something failed |

---

## Quick Test Sequence in Postman

1. Connect to `ws://localhost:8001/ws` with the cookie header
2. Send `my_trials_deliverables_get_chat_status` → confirm `"can_send_message": true`
3. Send `my_trials_deliverables_send_chat` → watch streaming events
4. Send `my_trials_deliverables_get_chat_status` again after streaming stops → confirm back to `active`
