"""Tools the agent may call. Plain Python; the agent, the REST API and the MCP server all use them.

Tools never accept a shopper from the model: the caller passes the shopper that the verified
identity (X-Shopper-Id header, set by the gateway) belongs to. Ownership is checked here,
so a shopper cannot read another shopper's order by guessing its id.
"""

from __future__ import annotations

import math
import re
from typing import Any

from app.store import Store

CARD_RE = re.compile(r"\b\d(?:[ -]?\d){12,18}\b")
EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
PHONE_RE = re.compile(r"\+?\d[\d \-()]{7,}\d")  # digit count checked in mask_sensitive, so dates survive
ORDER_RE = re.compile(r"\bORD-\d{4,8}\b")


def mask_sensitive(text: str) -> str:
    """Mask card numbers, emails and phone numbers before any reply, trace or stored text."""
    text = CARD_RE.sub(lambda m: "**** **** **** " + re.sub(r"\D", "", m.group(0))[-4:], text)
    text = EMAIL_RE.sub("[email masked]", text)
    text = PHONE_RE.sub(lambda m: "[phone masked]" if len(re.sub(r"\D", "", m.group(0))) >= 10 else m.group(0), text)
    return text


def find_order_id(text: str) -> str | None:
    match = ORDER_RE.search(text)
    return match.group(0) if match else None


def get_order_status(store: Store, shopper_id: str, order_id: str) -> dict[str, Any] | None:
    """Status of an order that belongs to the shopper. Missing and not-owned look the same (None)."""
    order = store.get("order", order_id)
    if order is None or order["shopper_id"] != shopper_id:
        return None
    return {"order_id": order["id"], "status": order["status"], "carrier": order["carrier"],
            "tracking": order["tracking"], "eta": order["eta"]}


def get_return_policy(store: Store) -> dict[str, Any] | None:
    policies = store.list("policy")
    return {"window_days": policies[0]["window_days"], "text": policies[0]["text"]} if policies else None


def get_shopper(store: Store, shopper_id: str) -> dict[str, Any] | None:
    shopper = store.get("shopper", shopper_id)
    return {"shopper_id": shopper["id"], "name": shopper["name"]} if shopper else None


def list_orders(store: Store, shopper_id: str) -> list[dict[str, Any]]:
    return [{"order_id": o["id"], "status": o["status"]} for o in store.list("order") if o["shopper_id"] == shopper_id]


# --- session memory (stands in for AgentCore Memory; 30-minute window) ---

def remember_turn(store: Store, session_id: str, role: str, text: str, now: float) -> dict[str, Any]:
    return store.put("turn", {"session_id": session_id, "role": role, "text": mask_sensitive(text), "at": now})


def recent_turns(store: Store, session_id: str, now: float, ttl_seconds: int, limit: int) -> list[dict[str, Any]]:
    """The last `limit` turns of a session that are still inside the TTL window."""
    turns = [t for t in store.list("turn") if t["session_id"] == session_id and now - t["at"] <= ttl_seconds]
    turns.sort(key=lambda t: t["at"])
    return turns[-limit:]


# --- observability records (no shopper ids, no message text) ---

def record_trace(store: Store, tool: str, outcome: str, latency_ms: float, now: float) -> dict[str, Any]:
    return store.put("trace", {"tool": tool, "outcome": outcome, "latency_ms": round(latency_ms, 3), "at": now})


def record_run(store: Store, session_id: str, latency_ms: float, tool_calls: int, now: float) -> dict[str, Any]:
    return store.put("run", {"session_id": session_id, "latency_ms": round(latency_ms, 3), "tool_calls": tool_calls, "at": now})


def p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1)  # nearest-rank method
    return round(ordered[index], 3)


def ops_metrics(store: Store, cost_model: float, cost_tool: float, cost_second: float) -> dict[str, Any]:
    """Aggregates only: call counts, p95 latency per tool, and cost per 1,000 sessions."""
    traces = store.list("trace")
    runs = store.list("run")
    per_tool: dict[str, dict[str, Any]] = {}
    for tool in sorted({t["tool"] for t in traces}):
        mine = [t for t in traces if t["tool"] == tool]
        per_tool[tool] = {
            "calls": len(mine),
            "errors": sum(1 for t in mine if t["outcome"] == "error"),
            "p95_ms": p95([t["latency_ms"] for t in mine]),
        }
    sessions = {r["session_id"] for r in runs}
    total_cost = 0.0
    total_seconds = sum(r["latency_ms"] for r in runs) / 1000
    if runs:
        total_cost = len(runs) * cost_model + sum(r["tool_calls"] for r in runs) * cost_tool + total_seconds * cost_second
    per_1000 = round(total_cost / len(sessions) * 1000, 4) if sessions else 0.0
    return {"sessions": len(sessions), "turns": len(runs), "tools": per_tool,
            "p95_turn_ms": p95([r["latency_ms"] for r in runs]), "cost_per_1000_sessions_usd": per_1000}
