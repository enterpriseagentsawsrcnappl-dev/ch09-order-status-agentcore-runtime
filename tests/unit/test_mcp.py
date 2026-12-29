import asyncio

from app import mcp_server
from app.seed import seed
from app.store import MemoryStore


def _tool_names():
    return {t.name for t in asyncio.run(mcp_server.mcp.list_tools())}


def test_mcp_server_exposes_the_three_order_tools():
    assert _tool_names() == {"order.status", "returns.policy", "orders.list"}


def test_mcp_order_status_call_uses_the_bound_store_and_checks_ownership():
    store = MemoryStore()
    seed(store)
    mcp_server.bind_store(store)
    owned = str(asyncio.run(mcp_server.mcp.call_tool("order.status", {"shopper_id": "SHP-0001", "order_id": "ORD-5001"})))
    foreign = str(asyncio.run(mcp_server.mcp.call_tool("order.status", {"shopper_id": "SHP-0002", "order_id": "ORD-5001"})))
    assert "DemoExpress" in owned
    assert "DemoExpress" not in foreign
