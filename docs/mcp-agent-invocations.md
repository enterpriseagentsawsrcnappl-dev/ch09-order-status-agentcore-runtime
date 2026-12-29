# MCP and Agent Tool Invocations (ch09)

This sequence shows the two ways a tool is invoked: the agent calls the gateway registry, which allows only two tool names, and an MCP client calls the FastMCP server over stdio. Both paths end in the same ownership-checked tool functions in `app/tools.py`. Missing and not-owned orders return the same empty result, so order ids cannot be probed.

```mermaid
sequenceDiagram
    participant Agent as OrderStatusAgent
    participant Gateway as _gateway registry
    participant MCPClient as MCP client (stdio)
    participant MCP as app/mcp_server.py
    participant Tools as app/tools.py
    participant Store as Store
    Agent->>Gateway: call tool name with args
    alt tool name not in allow list
        Gateway-->>Agent: KeyError (tool not allowed)
        Agent->>Agent: record outcome error
    else get_order_status or get_return_policy
        Gateway->>Tools: run tool
        Tools->>Store: read record
        Store-->>Tools: record or None
        Tools-->>Gateway: result or None
        Gateway-->>Agent: result, outcome ok or not_found
    end
    MCPClient->>MCP: order.status (shopper_id, order_id)
    MCP->>Tools: get_order_status(store, shopper_id, order_id)
    Tools->>Store: read order, check shopper_id
    Store-->>Tools: order or None
    Tools-->>MCPClient: status, or None if not theirs
```
