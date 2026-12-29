# Architecture: Order Status Agent (ch09)

This diagram shows the components of the order-status agent and how they relate. The FastAPI app is the container that AgentCore Runtime would host, and the agent reaches its two tools through a local gateway registry. The gateway, memory and identity boxes are local stand-ins; no AWS service is called.

```mermaid
flowchart LR
    Shopper["Shopper (X-Shopper-Id set by gateway)"] --> API["app/main.py FastAPI routes"]
    API --> Agent["app/agent.py OrderStatusAgent"]
    Agent --> Gateway["_gateway registry (AgentCore Gateway stand-in)"]
    Gateway --> Tools["app/tools.py order and policy tools"]
    Agent --> Model["app/llm.py ChatModel (OfflineModel or Bedrock)"]
    Agent --> Memory["app/tools.py session memory (AgentCore Memory stand-in)"]
    Tools --> Store["app/store.py Store (PostgreSQL or in-memory)"]
    Memory --> Store
    MCP["app/mcp_server.py FastMCP tools"] --> Tools
    Ops["GET /v1/ops/metrics (operator)"] --> API
```
