# Request Flow: One Shopper Message (ch09)

This sequence follows one message from the shopper through the REST route, the agent loop, the gateway tools and the store, and back as a reply. Every tool call is traced, and the reply is masked before it is stored and returned. The authenticated shopper comes only from the X-Shopper-Id header.

```mermaid
sequenceDiagram
    participant Client as Shopper client
    participant API as app/main.py
    participant Agent as OrderStatusAgent
    participant Tools as app/tools.py
    participant Model as ChatModel
    participant Gateway as _gateway registry
    participant Store as Store
    Client->>API: POST /v1/sessions/session_id/messages with X-Shopper-Id
    API->>Store: get_shopper (verify header)
    API->>Agent: handle(shopper_id, session_id, message)
    Agent->>Tools: recent_turns (30-minute window)
    Agent->>Model: classify(message)
    Model-->>Agent: intent
    Agent->>Gateway: get_order_status or get_return_policy
    Gateway->>Tools: order or policy lookup
    Tools->>Store: read order (shopper_id must match)
    Store-->>Tools: record or None
    Tools-->>Agent: result, traced with outcome and latency
    Agent->>Tools: mask_sensitive, remember_turn, record_run
    Agent-->>API: Reply
    API-->>Client: 200 ReplyOut (answer, intent, tool_calls, trace)
```
