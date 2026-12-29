"""HTTP API for the order-status agent. Swagger UI is served at /docs, OpenAPI at /openapi.json.

The same process is the container that AgentCore Runtime would host; deployment to AWS is not exercised here.
"""

from __future__ import annotations

import time
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app import mcp_server
from app.agent import OrderStatusAgent
from app.config import Settings, get_settings
from app.llm import build_model
from app.seed import seed
from app.store import Store, build_store
from app.tools import get_order_status, get_return_policy, get_shopper, list_orders, ops_metrics, recent_turns

app = FastAPI(
    title="Order Status Agent on AgentCore Runtime (ch09)",
    version="0.1.0",
    description="Answers shopper order-status and return-policy questions through a gateway of tools, keeps 30 minutes "
                "of session memory, traces every tool call, and reports cost per 1,000 sessions. "
                "PRD: PRD-CH09-ORDER-STATUS-AGENTCORE-RUNTIME.",
)


class MessageIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000, description="The shopper's message.",
                         examples=["Where is order ORD-5001?"])


class ToolCallOut(BaseModel):
    tool: str
    outcome: str
    latency_ms: float


class ReplyOut(BaseModel):
    session_id: str
    answer: str = Field(description="Masked answer text.")
    intent: str
    handled: bool
    reason: str
    tool_calls: list[ToolCallOut]
    trace: list[str] = Field(description="Ordered steps the agent took (ids are not personal data; no names or contact details).")


class OrderOut(BaseModel):
    order_id: str
    status: str
    carrier: str | None
    tracking: str | None
    eta: str


class OrderSummaryOut(BaseModel):
    order_id: str
    status: str


class PolicyOut(BaseModel):
    window_days: int
    text: str


class TurnOut(BaseModel):
    role: str
    text: str
    at: float


class MetricsOut(BaseModel):
    sessions: int
    turns: int
    tools: dict[str, dict[str, Any]]
    p95_turn_ms: float
    cost_per_1000_sessions_usd: float


class ErrorOut(BaseModel):
    code: str
    message: str


_state: dict[str, Any] = {}


def get_store() -> Store:
    return _state["store"]


def get_agent() -> OrderStatusAgent:
    return _state["agent"]


def get_settings_dep() -> Settings:
    return _state["settings"]


def get_shopper_id(request: Request) -> str:
    """The verified shopper comes from the X-Shopper-Id header set by the gateway, never from the body."""
    shopper_id = request.headers.get("X-Shopper-Id")
    if not shopper_id:
        raise HTTPException(status_code=401, detail={"code": "unauthenticated", "message": "X-Shopper-Id header is required"})
    if get_shopper(get_store(), shopper_id) is None:
        raise HTTPException(status_code=401, detail={"code": "unauthenticated", "message": "unknown shopper"})
    return shopper_id


def require_operator(request: Request) -> None:
    """Operations access. Stand-in for AgentCore Identity; the real check is the IAM role of the operator."""
    if request.headers.get("X-Operator-Role") != "operator":
        raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "operator role required"})


@app.on_event("startup")
def startup() -> None:
    settings: Settings = get_settings()
    store = build_store(settings.database_url)
    seed(store)
    _state["settings"] = settings
    _state["store"] = store
    _state["agent"] = OrderStatusAgent(store, build_model(settings), settings)
    mcp_server.bind_store(store)


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail if isinstance(exc.detail, dict) else {"code": "error", "message": str(exc.detail)}
    return JSONResponse(status_code=exc.status_code, content=detail)


@app.get("/health/live", tags=["health"], summary="Liveness probe")
def live() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"], summary="Readiness probe")
def ready() -> dict[str, Any]:
    settings = get_settings()
    return {"status": "ok", "model": settings.model_provider, "store": "postgres" if settings.database_url else "memory"}


@app.post("/v1/sessions/{session_id}/messages", response_model=ReplyOut, tags=["conversations"],
          summary="Send a shopper message in a session and get the agent's reply",
          responses={401: {"model": ErrorOut}})
def send_message(session_id: str, body: MessageIn, shopper_id: str = Depends(get_shopper_id)) -> ReplyOut:
    reply = get_agent().handle(shopper_id, session_id, body.message)
    return ReplyOut(
        session_id=reply.session_id, answer=reply.answer, intent=reply.intent, handled=reply.handled,
        reason=reply.reason, tool_calls=[ToolCallOut(**c) for c in reply.tool_calls], trace=reply.trace,
    )


@app.get("/v1/sessions/{session_id}/history", response_model=list[TurnOut], tags=["conversations"],
         summary="Session memory: the turns still inside the 30-minute window",
         responses={401: {"model": ErrorOut}})
def history(session_id: str, shopper_id: str = Depends(get_shopper_id), store: Store = Depends(get_store),
            settings: Settings = Depends(get_settings_dep)) -> list[TurnOut]:
    turns = recent_turns(store, session_id, time.time(), settings.session_ttl_minutes * 60, 50)
    return [TurnOut(role=t["role"], text=t["text"], at=t["at"]) for t in turns]


@app.get("/v1/orders", response_model=list[OrderSummaryOut], tags=["orders"],
         summary="List the verified shopper's orders", responses={401: {"model": ErrorOut}})
def orders(shopper_id: str = Depends(get_shopper_id), store: Store = Depends(get_store)) -> list[OrderSummaryOut]:
    return [OrderSummaryOut(**o) for o in list_orders(store, shopper_id)]


@app.get("/v1/orders/{order_id}", response_model=OrderOut, tags=["orders"],
         summary="Status of one of the verified shopper's orders",
         responses={401: {"model": ErrorOut}, 404: {"model": ErrorOut}})
def order(order_id: str, shopper_id: str = Depends(get_shopper_id), store: Store = Depends(get_store)) -> OrderOut:
    found = get_order_status(store, shopper_id, order_id)
    if found is None:
        # Not found and not owned get the same response, so order ids cannot be probed.
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "order not found"})
    return OrderOut(**found)


@app.get("/v1/policy/returns", response_model=PolicyOut, tags=["policy"],
         summary="Current return policy", responses={404: {"model": ErrorOut}})
def returns(store: Store = Depends(get_store)) -> PolicyOut:
    policy = get_return_policy(store)
    if policy is None:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "no policy"})
    return PolicyOut(**policy)


@app.get("/v1/ops/metrics", response_model=MetricsOut, tags=["operations"],
         summary="Tool-call traces, p95 latency and cost per 1,000 sessions (aggregates only)",
         responses={403: {"model": ErrorOut}})
def metrics(request: Request, store: Store = Depends(get_store), settings: Settings = Depends(get_settings_dep)) -> MetricsOut:
    require_operator(request)
    return MetricsOut(**ops_metrics(store, settings.cost_per_model_call_usd, settings.cost_per_tool_call_usd,
                                    settings.cost_per_runtime_second_usd))
