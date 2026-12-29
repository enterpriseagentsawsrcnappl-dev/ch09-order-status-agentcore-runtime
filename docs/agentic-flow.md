# Agentic Flow: Order Status Agent Loop (ch09)

This state diagram is the agent's loop for one turn, taken from `OrderStatusAgent.handle`. The loop authenticates first and denies by default, plans at most `max_steps` tool calls, and only composes a reply from tool results it actually received. A failed tool moves the reply to a tool-error answer, never to success.

```mermaid
stateDiagram-v2
    [*] --> Authenticate
    Authenticate --> Denied: shopper unknown
    Authenticate --> RecallMemory: shopper ok
    RecallMemory --> Classify: turns loaded (30 minutes)
    Classify --> Plan: intent and order id
    Plan --> CallTools: order_status with order id, or return_policy
    Plan --> Compose: no tool planned
    CallTools --> Compose: outcome ok, not_found or error
    Compose --> Mask: reply text built
    Mask --> Remember: answer masked
    Remember --> [*]
    Denied --> [*]
```
