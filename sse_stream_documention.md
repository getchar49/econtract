# Server-Sent Events (SSE) Stream Protocol

The DeerFlow streaming chat endpoint uses standard Server-Sent Events (SSE) to deliver real-time updates as the AI agent processes the request, invokes tools, and generates its response. This allows for low latency and an interactive user experience.

---

## 📡 Endpoint

| Method | Path | Content-Type | Stream Type |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/chat/stream` | `application/json` | `text/event-stream` |

### Request Payload

The request payload accepts standard configuration parameters as well as per-request overrides to fine-tune agent behavior.

```json
{
  "message": "hãy cho tôi biết quy trình pccc và xuất file nhé",
  "bot_id": "agent-bot-123",
  "web_search_enabled": false,
  "message_id": "msg-unique-uuid-1",
  "answer_id": "ans-unique-uuid-2",
  "thread_id": "thread-unique-uuid-3",
  "org_id": "123",
  "token_authorization": "SGJtZ3ZsdDhmTTF4eGE4R0VSRHFNb0JZbkhOZVJ6VVV4SDROOXNlQURlST06QURNSU5JU1RSQVRPUjo2MzkxMzg0NTAyMTYzODMyNDI6VlA=;VP",
  "thinking_enabled": false,
  "plan_mode": true,
  "subagent_enabled": false,
  "recursion_limit": 100,
  "agent_name": null
}
```

#### Fields Description

*   `message` (String, Required): The user prompt.
*   `bot_id` (String, Required): ID of the bot executing the run / ID of the user.
*   `web_search_enabled` (Boolean, Default: `false`): Enables real-time web search.
*   `message_id` (String, Optional): Correlation ID for the incoming user message (returned as `request_id` in downstream frames).
*   `answer_id` (String, Optional): ID to bind to the target answer.
*   `thread_id` (String, Required): The thread identifier for persisting conversation state.
*   `org_id` (String, Optional): ID of the organization.
*   `token_authorization` (String, Optional): Token authorization.
*   `thinking_enabled` (Boolean, Default: `false`): Enables model reasoning/thinking path when supported.
*   `plan_mode` (Boolean, Default: `true`): Runs middleware with plan execution/Todo lists.
*   `subagent_enabled` (Boolean, Default: `false`): Allows the main agent to delegate subtasks to other subagents.
*   `recursion_limit` (Integer, Default: `100`): Maximum allowed graph execution steps (1 to 500).
*   `agent_name` (String, Optional): A specific agent layout or profile name. Always pass `null` or omit.

### Curl Command Example

```bash
curl -X 'POST' \
  'http://localhost:8001/api/chat/stream' \
  -H 'Content-Type: application/json' \
  -d '{
  "message": "hãy cho tôi biết quy trình pccc và xuất file nhé",
  "bot_id": "stringa525a1",
  "web_search_enabled": false,
  "message_id": "string",
  "answer_id": "string",
  "thread_id": "stringa525a3",
  "org_id": "123",
  "token_authorization": "SGJtZ3ZsdDhmTTF4eGE4R0VSRHFNb0JZbkhOZVJ6VVV4SDROOXNlQURlST06QURNSU5JU1RSQVRPUjo2MzkxMzg0NTAyMTYzODMyNDI6VlA=;VP",
  "thinking_enabled": false,
  "plan_mode": true,
  "subagent_enabled": false,
  "recursion_limit": 100,
  "agent_name": null
}'
```

---

## 🔌 Connection & Handshake

Upon opening the connection, the server immediately begins sending events formatted as:

```text
event: <event_name>
data: <json_string>
```

Every frame payload includes metadata correlation properties:
*   `request_id`: The transaction correlation ID, mapping to the `message_id` sent in the request.
*   `thread_id`: The ID of the conversation thread.

---

## 🎭 SSE Event Types

### 1. `message` (AI Response Delta)
Emitted continuously as the AI generates conversational text.

```json
// event: message
{
  "request_id": "req-123",
  "thread_id": "thread-456",
  "type": "ai",
  "content": "To ensure fire safety, you must follow these steps...",
  "id": "msg-789",
  "usage_metadata": {
    "input_tokens": 150,
    "output_tokens": 50,
    "total_tokens": 200
  }
}
```
> [!NOTE]
> `usage_metadata` can be `null` or omitted depending on the model and the chunk status.
> 
> If the agent requires user clarification and calls the `ask_clarification` tool, this event is **not** emitted. See [Special Case: `ask_clarification` Tool Call](#special-case-ask_clarification-tool-call) below.

### 2. `tool_call`
Fires when the agent requests execution of a backend tool.

```json
// event: tool_call
{
  "request_id": "req-123",
  "thread_id": "thread-456",
  "id": "msg-101",
  "tool_calls": [
    {
      "name": "present_files",
      "args": {
        "filepaths": [
          "/mnt/user-data/outputs/quy_trinh_pccc.docx"
        ]
      },
      "id": "call_koZMZ9mKrKGRdx2KICCAOWuy"
    }
  ]
}
```

#### Special Case: `ask_clarification` Tool Call

When the agent requires additional input or decisions from the user, it invokes the `ask_clarification` tool. In this case, the `tool_call` event contains the clarification request, and the stream immediately completes without emitting any preceding or concurrent `message` (AI Response Delta) event (i.e. `type: "ai"` content delta).

```json
// event: tool_call
{
  "request_id": "req-123",
  "thread_id": "thread-456",
  "id": "msg-102",
  "tool_calls": [
    {
      "name": "ask_clarification",
      "args": {
        "question": "Bạn muốn xuất file định dạng Word (.docx) hay PDF?",
        "clarification_type": "approach_choice",
        "context": "Tôi cần biết định dạng file bạn muốn lưu quy trình PCCC.",
        "options": [
          "Microsoft Word (.docx)",
          "Portable Document Format (.pdf)"
        ]
      },
      "id": "call_clarify_uuid"
    }
  ]
}
```

> [!IMPORTANT]
> Because `ask_clarification` interrupts agent execution to wait for user interaction, the server does **not** send any `message` (AI Response Delta) frame. The stream ends immediately after this tool call (followed by the `end` event).

### 3. `message` (Tool Result)
Emitted once the tool has completed execution, forwarding its response back to the stream.

> [!NOTE]
> - `message` events for the `web_fetch` tool are ignored and not emitted.
> - The `content` of the `message` event for the `bot_query` tool is truncated to a maximum of 200 characters followed by `...`.

```json
// event: message
{
  "request_id": "req-123",
  "thread_id": "thread-456",
  "type": "tool",
  "content": "File saved successfully at /mnt/user-data/outputs/quy_trinh_pccc.docx",
  "name": "present_files",
  "tool_call_id": "call_koZMZ9mKrKGRdx2KICCAOWuy",
  "id": "msg-102"
}
```

### 4. `values` (State Snapshot)
Emitted to update the user interface state. It supplies the updated thread title and the list of active generated artifacts (files). This event is emitted **exactly once** right before the `end` event.

```json
// event: values
{
  "request_id": "req-123",
  "thread_id": "thread-456",
  "title": "Quy trình PCCC",
  "artifacts": [
    "/mnt/user-data/outputs/quy_trinh_pccc.docx", 
    "/mnt/user-data/outputs/quy_trinh_pccc.md"
  ]
}
```

### 5. `end`
Fired exactly once upon successful completion of the stream. Contains the cumulative token consumption for the entire transaction.

```json
// event: end
{
  "request_id": "req-123",
  "thread_id": "thread-456",
  "usage": {
    "input_tokens": 520,
    "output_tokens": 120,
    "total_tokens": 640
  }
}
```

### 6. `error`
Fired in the event of a fatal or recoverable backend error.

```json
// event: error
{
  "request_id": "req-123",
  "message": "Failed to contact LLM provider. Connection timed out."
}
```

---

## 🎬 Example Stream Sequence

A full stream sequence looks like the following:

```text
event: message
data: {"request_id": "req-123", "thread_id": "thread-456", "type": "ai", "content": "I am preparing the requested fire safety procedures...", "id": "msg-1"}

event: tool_call
data: {"request_id": "req-123", "thread_id": "thread-456", "id": "msg-2", "tool_calls": [{"name": "present_files", "args": {"filepaths": ["/mnt/user-data/outputs/quy_trinh_pccc.docx"]}, "id": "call-1"}]}

event: message
data: {"request_id": "req-123", "thread_id": "thread-456", "type": "tool", "content": "File presented successfully.", "name": "present_files", "tool_call_id": "call-1", "id": "msg-3"}

event: message
data: {"request_id": "req-123", "thread_id": "thread-456", "type": "ai", "content": " I have created the document for you. Let me know if you need any adjustments.", "id": "msg-4"}

event: values
data: {"request_id": "req-123", "thread_id": "thread-456", "title": "Fire Safety Procedure", "artifacts": ["/mnt/user-data/outputs/quy_trinh_pccc.docx"]}

event: end
data: {"request_id": "req-123", "thread_id": "thread-456", "usage": {"input_tokens": 120, "output_tokens": 80, "total_tokens": 200}}
```

### Example Stream Sequence with `ask_clarification`

When the agent needs clarification, the stream does not emit any AI message content, only the `tool_call` event and the `end` event:

```text
event: tool_call
data: {"request_id": "req-123", "thread_id": "thread-456", "id": "msg-1", "tool_calls": [{"name": "ask_clarification", "args": {"question": "Bạn muốn xuất file định dạng Word (.docx) hay PDF?", "clarification_type": "approach_choice", "options": ["Microsoft Word (.docx)", "Portable Document Format (.pdf)"]}, "id": "call-clarify"}]}

event: end
data: {"request_id": "req-123", "thread_id": "thread-456", "usage": {"input_tokens": 150, "output_tokens": 40, "total_tokens": 190}}
```

---

## 🛠️ Infrastructure Considerations

*   **Nginx Buffering**: Nginx buffers SSE responses by default, which breaks live streaming. To bypass this, the endpoint automatically returns the header: `X-Accel-Buffering: no`.
*   **Cors & Cache**: Standard cache control headers are configured to prevent proxies and browsers from caching the stream: `Cache-Control: no-cache`.
