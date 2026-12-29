"""MCP server exposing the order-status tools (Model Context Protocol, official Python SDK / FastMCP).

Run over stdio for an MCP client:  python -m app.mcp_server
The shopper_id is the verified identity the host passes in; the model never chooses another shopper.
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from app import tools as order_tools
from app.config import get_settings
from app.store import Store, build_store

mcp = FastMCP("order-status")
_store: Store | None = None


def bind_store(store: Store) -> None:
    global _store
    _store = store


def _s() -> Store:
    global _store
    if _store is None:
        bind_store(build_store(get_settings().database_url))
    assert _store is not None
    return _store


@mcp.tool(name="order.status")
def order_status(shopper_id: str, order_id: str) -> dict[str, Any] | None:
    """Status, carrier, tracking and ETA of an order that belongs to the verified shopper (None if not theirs)."""
    return order_tools.get_order_status(_s(), shopper_id, order_id)


@mcp.tool(name="returns.policy")
def returns_policy() -> dict[str, Any] | None:
    """The current return window and refund rule."""
    return order_tools.get_return_policy(_s())


@mcp.tool(name="orders.list")
def orders_list(shopper_id: str) -> list[dict[str, Any]]:
    """Order ids and statuses for the verified shopper."""
    return order_tools.list_orders(_s(), shopper_id)


if __name__ == "__main__":
    mcp.run()
