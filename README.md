# Order Status Agent on AgentCore Runtime (ch09)

A small order-status agent for an e-commerce shopper. It answers "where is my order?" and return-policy
questions by calling tools through a gateway registry, keeps 30 minutes of session memory, traces every tool
call, and reports cost per 1,000 sessions. All data is synthetic.

This is a teaching exercise for chapter 9. The code runs locally with no AWS credentials. It is not production code.

## Architecture and flow diagrams

Short forms. Full diagrams with notes are in [docs/architecture.md](docs/architecture.md), [docs/request-flow.md](docs/request-flow.md), [docs/agentic-flow.md](docs/agentic-flow.md) and [docs/mcp-agent-invocations.md](docs/mcp-agent-invocations.md).

Components:

```mermaid
flowchart LR
    Shopper["Shopper (X-Shopper-Id)"] --> API["app/main.py FastAPI"]
    API --> Agent["app/agent.py OrderStatusAgent"]
    Agent --> Gateway["_gateway registry (local stand-in)"]
    Gateway --> Tools["app/tools.py"]
    Tools --> Store["app/store.py Store"]
```

Request flow:

```mermaid
sequenceDiagram
    participant Client as Shopper client
    participant API as app/main.py
    participant Agent as OrderStatusAgent
    participant Store as Store
    Client->>API: POST /v1/sessions/session_id/messages
    API->>Store: verify shopper
    API->>Agent: handle(shopper_id, session_id, message)
    Agent->>Store: order lookup through gateway tools
    Agent-->>API: Reply with trace
    API-->>Client: 200 ReplyOut
```

Agentic flow:

```mermaid
stateDiagram-v2
    [*] --> Authenticate
    Authenticate --> Denied: shopper unknown
    Authenticate --> Classify: shopper ok
    Classify --> CallTools: order or policy intent
    Classify --> Compose: no tool
    CallTools --> Compose
    Compose --> Remember
    Remember --> [*]
    Denied --> [*]
```

MCP and agent tool invocations:

```mermaid
sequenceDiagram
    participant Agent as OrderStatusAgent
    participant Gateway as _gateway registry
    participant MCP as app/mcp_server.py (FastMCP)
    participant Tools as app/tools.py
    Agent->>Gateway: tool name and args
    Gateway->>Tools: allowed tools only
    MCP->>Tools: order.status (shopper_id, order_id)
    Tools-->>Agent: ownership-checked result
```

## Architecture

```
shopper (X-Shopper-Id set by gateway)
   │
   ▼
FastAPI (AgentCore Runtime container)  ──►  OrderStatusAgent (plain loop, app/agent.py)
                                              │ 1. authenticate shopper (deny by default)
                                              │ 2. recall session memory (30-minute TTL)
                                              │ 3. classify intent (OfflineModel | Bedrock)
                                              │ 4. plan <= max_steps tool calls
                                              ▼
                              gateway registry: get_order_status, get_return_policy
                                              │ each call traced: tool, outcome, latency
                                              ▼
                              Store: PostgreSQL (jsonb records) or in-memory (tests)
```

| File | Role |
|------|------|
| `app/agent.py` | The agent loop and the gateway registry (only two tool names can be called) |
| `app/tools.py` | Tool functions, ownership check, masking, session memory, traces, cost metrics |
| `app/llm.py` | Intent model: deterministic `OfflineModel`, Bedrock Converse adapter (not exercised) |
| `app/mcp_server.py` | FastMCP server with the same tools |
| `app/main.py` | REST API, Swagger UI at `/docs`, OpenAPI at `/openapi.json` |
| `app/store.py`, `app/seed.py`, `app/config.py` | Store protocol, synthetic shoppers/orders/policy, settings (`ORDERS_` prefix) |

Key rules:

- The shopper comes from the verified `X-Shopper-Id` header, never from the message body.
- An order is returned only when its `shopper_id` matches. A missing order and another shopper's order
  get the same answer (`404 not_found`), so ids cannot be probed.
- Failed tool calls are reported as errors ("could not check that order"), never as success.
- Replies, stored turns and traces are masked for card numbers, emails and phone numbers. Traces hold no shopper ids and no message text.
- No LangGraph: there is no approval gate, so a plain bounded loop is used. The agent cannot write to the order system.

## Endpoints

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| GET | `/health/live`, `/health/ready` | none | Probes |
| POST | `/v1/sessions/{session_id}/messages` | `X-Shopper-Id` | Shopper message, agent reply with tool calls and trace |
| GET | `/v1/sessions/{session_id}/history` | `X-Shopper-Id` | Session memory inside the 30-minute window |
| GET | `/v1/orders` | `X-Shopper-Id` | The shopper's orders |
| GET | `/v1/orders/{order_id}` | `X-Shopper-Id` | One order (404 if not theirs) |
| GET | `/v1/policy/returns` | none | Return window and refund rule |
| GET | `/v1/ops/metrics` | `X-Operator-Role: operator` | Call counts, error counts, p95 latency, cost per 1,000 sessions |

Errors use `{"code", "message"}`. Interactive docs: http://localhost:19009/docs.

## MCP tools

Run over stdio with `python -m app.mcp_server`.

| Tool | Arguments | Returns |
|------|-----------|---------|
| `order.status` | `shopper_id`, `order_id` | Order status, or None if the order is not the shopper's |
| `returns.policy` | none | Return window and text |
| `orders.list` | `shopper_id` | Order ids and statuses |

## Run with Docker Compose

```
docker compose up --build
curl -H "X-Shopper-Id: SHP-0001" http://localhost:19009/v1/orders
curl -X POST -H "X-Shopper-Id: SHP-0001" -H "Content-Type: application/json" \
     -d '{"message":"Where is ORD-5001?"}' http://localhost:19009/v1/sessions/demo-1/messages
docker compose down
```

Ports: API `19009`, PostgreSQL `25009`. Synthetic shoppers: `SHP-0001` (owns ORD-5001 and ORD-5002), `SHP-0002` (owns ORD-5003).

### Verified results (Docker Compose, this machine)

- `GET /health/live` returned `{"status":"ok"}`.
- `GET /health/ready` reported `"store":"postgres"`.
- `POST /v1/sessions/demo-1/messages` as SHP-0001 for "Where is ORD-5001?" returned `intent: order_status`, `handled: true`, one `get_order_status` call with outcome `ok`, and the status text.
- `GET /v1/orders/ORD-5001` as SHP-0002 returned HTTP 404.

## Tests

```
python -m pytest -q tests/unit --cov=app --cov-report=term
```

Measured: **42 passed**, line coverage **91%** of `app/` (the Bedrock adapter and the PostgresStore are the
uncovered parts; the PostgresStore is exercised by the Compose check above).

Tests are named after the acceptance criteria and safety rules. They include:
`test_shopper_cannot_see_another_shoppers_order`, `test_every_tool_call_is_traced_with_latency_and_outcome`,
`test_memory_expires_after_thirty_minutes`, `test_unauthenticated_shopper_sees_no_order_and_no_tool_runs`,
`test_metrics_report_cost_per_1000_sessions`, `test_agent_cannot_call_a_tool_outside_the_gateway`,
`test_failed_tool_is_reported_as_an_error_not_as_success`, and the masking tests.

## Not exercised

- **AgentCore Runtime:** the code is a container that could be hosted there. No deployment was made.
- **AgentCore Gateway:** the gateway is a local registry (`_gateway` in `app/agent.py`) with the same two tool names. No AWS gateway is called.
- **AgentCore Memory:** session memory is a 30-minute TTL implemented in the app and stored in the Store. AgentCore Memory is not called.
- **AgentCore Identity:** the shopper header and the operator header are local stand-ins. No token validation.
- **AWS Lambda** tool backends, **CloudWatch** and **AgentCore Observability**: not called. Traces are stored in the app's Store, not sent to an observability console.
- **Amazon Bedrock** (`BedrockModel`, `ORDERS_MODEL_PROVIDER=bedrock`): not called by any test.
- **Acceptance criteria that need AWS or load:** p95 under 3 seconds at 50 concurrent sessions (not load-tested); traces visible in the observability console (not checked); runtime cost per 1,000 sessions is an estimate from illustrative unit prices in `app/config.py`, not from a bill.
- **Scale to zero** (FR5) and **bounded timeouts/retries**: not implemented; tools are local calls.
- Production readiness is not claimed from local tests.
