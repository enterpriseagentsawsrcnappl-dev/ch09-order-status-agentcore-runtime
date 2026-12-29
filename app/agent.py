"""Order status agent: one turn of conversation on AgentCore Runtime (a plain function-calling loop).

Loop: authenticate -> recall session memory -> classify intent -> plan tool calls (bounded)
-> call tools through the gateway registry, tracing each call -> compose reply -> mask -> remember.
The agent never widens its own access: the shopper comes from the verified identity, and every
order lookup is checked against that shopper. No LangGraph: there is no approval gate in this design.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable

from app.config import Settings
from app.llm import ChatModel
from app.store import Store
from app.tools import (
    find_order_id, get_order_status, get_return_policy, get_shopper, mask_sensitive,
    record_run, record_trace, recent_turns, remember_turn,
)


@dataclass
class Reply:
    session_id: str
    answer: str
    intent: str
    handled: bool
    reason: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    trace: list[str] = field(default_factory=list)


class OrderStatusAgent:
    def __init__(self, store: Store, model: ChatModel, settings: Settings, clock: Callable[[], float] = time.time) -> None:
        self._store = store
        self._model = model
        self._settings = settings
        self._clock = clock

    # The "gateway" registry: the only tool names the agent can call.
    def _gateway(self, tool: str, shopper_id: str, args: dict[str, Any]) -> Any:
        if tool == "get_order_status":
            return get_order_status(self._store, shopper_id, args["order_id"])
        if tool == "get_return_policy":
            return get_return_policy(self._store)
        raise KeyError(f"tool not allowed: {tool}")

    def handle(self, shopper_id: str, session_id: str, message: str) -> Reply:
        started = time.perf_counter()
        now = self._clock()
        trace: list[str] = []
        calls: list[dict[str, Any]] = []

        if get_shopper(self._store, shopper_id) is None:
            trace.append("auth:denied")
            return Reply(session_id, "Please sign in to see order details.", "other", False, "not authenticated", [], trace)
        trace.append("auth:ok")

        history = recent_turns(self._store, session_id, now, self._settings.session_ttl_minutes * 60,
                               self._settings.memory_turns)
        trace.append(f"memory:{len(history)}")

        intent = self._model.classify(message)
        trace.append(f"intent:{intent}")
        order_id = find_order_id(message) or self._order_from_memory(history)

        queue = self._plan(intent, order_id)
        results: dict[str, Any] = {}
        for tool, args in queue[: self._settings.max_steps]:
            outcome, result, latency = self._call(tool, shopper_id, args, now)
            calls.append({"tool": tool, "outcome": outcome, "latency_ms": latency})
            trace.append(f"tool:{tool}:{outcome}")
            results[tool] = (outcome, result)

        answer, reason = self._compose(intent, order_id, results)
        answer = mask_sensitive(answer)
        remember_turn(self._store, session_id, "user", message, now)
        remember_turn(self._store, session_id, "assistant", answer, now)
        latency_ms = (time.perf_counter() - started) * 1000
        record_run(self._store, session_id, latency_ms, len(calls), now)
        return Reply(session_id, answer, intent, reason != "tool error", reason, calls, trace)

    def _order_from_memory(self, history: list[dict[str, Any]]) -> str | None:
        for turn in reversed(history):
            if turn["role"] == "user" and find_order_id(turn["text"]):
                return find_order_id(turn["text"])
        return None

    @staticmethod
    def _plan(intent: str, order_id: str | None) -> list[tuple[str, dict[str, Any]]]:
        if intent == "order_status" and order_id:
            return [("get_order_status", {"order_id": order_id})]
        if intent == "return_policy":
            return [("get_return_policy", {})]
        return []

    def _call(self, tool: str, shopper_id: str, args: dict[str, Any], now: float) -> tuple[str, Any, float]:
        started = time.perf_counter()
        try:
            result = self._gateway(tool, shopper_id, args)
            outcome = "ok" if result is not None else "not_found"
        except Exception:  # a failed tool is reported as an error, never as success
            result, outcome = None, "error"
        latency = round((time.perf_counter() - started) * 1000, 3)
        record_trace(self._store, tool, outcome, latency, now)
        return outcome, result, latency

    @staticmethod
    def _compose(intent: str, order_id: str | None, results: dict[str, Any]) -> tuple[str, str]:
        if intent == "order_status":
            if order_id is None:
                return "Please share your order number, for example ORD-5001.", "order id needed"
            outcome, order = results.get("get_order_status", ("error", None))  # a tool that did not run is not success
            if outcome == "error":
                return "We could not check that order right now. Please try again shortly.", "tool error"
            if order is None:
                # Missing and not-owned orders get the same answer, so ids cannot be probed.
                return "We could not find that order on your account.", "order not found"
            return (f"Order {order['order_id']} is {order['status']}. Carrier: {order['carrier'] or 'not yet assigned'}. "
                    f"Tracking: {order['tracking'] or 'not yet available'}. Expected by {order['eta']}."), "answered from order service"
        if intent == "return_policy":
            outcome, policy = results.get("get_return_policy", ("error", None))
            if outcome == "error":
                return "The return policy is unavailable right now. Please try again shortly.", "tool error"
            return f"{policy['text']} The return window is {policy['window_days']} days.", "answered from policy"
        return "I can help with order status and our return policy.", "out of scope"
