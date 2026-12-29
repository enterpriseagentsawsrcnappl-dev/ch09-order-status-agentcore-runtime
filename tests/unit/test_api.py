import pytest
from fastapi.testclient import TestClient

from app import main
from app.agent import OrderStatusAgent
from app.config import Settings
from app.llm import OfflineModel
from app.seed import seed
from app.store import MemoryStore

SHOPPER = {"X-Shopper-Id": "SHP-0001"}
OPERATOR = {"X-Operator-Role": "operator"}


@pytest.fixture
def client():
    store = MemoryStore()
    seed(store)
    settings = Settings(model_provider="offline")
    main._state.update(store=store, settings=settings, agent=OrderStatusAgent(store, OfflineModel(), settings))
    return TestClient(main.app)


def test_health_live_and_ready(client):
    assert client.get("/health/live").json() == {"status": "ok"}
    assert client.get("/health/ready").json()["store"] == "memory"


def test_missing_shopper_header_is_unauthenticated(client):
    r = client.post("/v1/sessions/s1/messages", json={"message": "where is ORD-5001"})
    assert r.status_code == 401 and r.json()["code"] == "unauthenticated"


def test_unknown_shopper_is_unauthenticated(client):
    r = client.get("/v1/orders", headers={"X-Shopper-Id": "SHP-9999"})
    assert r.status_code == 401


def test_message_returns_reply_with_tool_calls_and_trace(client):
    r = client.post("/v1/sessions/s1/messages", json={"message": "where is ORD-5001"}, headers=SHOPPER)
    body = r.json()
    assert r.status_code == 200 and body["handled"] is True and body["tool_calls"][0]["tool"] == "get_order_status"
    assert "trace" in body and body["session_id"] == "s1"


def test_empty_message_is_rejected_with_422(client):
    r = client.post("/v1/sessions/s1/messages", json={"message": ""}, headers=SHOPPER)
    assert r.status_code == 422


def test_session_history_shows_memory(client):
    client.post("/v1/sessions/s2/messages", json={"message": "where is ORD-5001"}, headers=SHOPPER)
    turns = client.get("/v1/sessions/s2/history", headers=SHOPPER).json()
    assert [t["role"] for t in turns] == ["user", "assistant"]


def test_orders_list_and_order_detail_for_the_owner(client):
    assert [o["order_id"] for o in client.get("/v1/orders", headers=SHOPPER).json()] == ["ORD-5001", "ORD-5002"]
    assert client.get("/v1/orders/ORD-5001", headers=SHOPPER).json()["carrier"] == "DemoExpress"


def test_another_shoppers_order_returns_404(client):
    r = client.get("/v1/orders/ORD-5003", headers=SHOPPER)
    assert r.status_code == 404 and r.json()["code"] == "not_found"
    assert client.get("/v1/orders/ORD-9999", headers=SHOPPER).json() == r.json()


def test_return_policy_endpoint(client):
    assert client.get("/v1/policy/returns").json()["window_days"] == 30


def test_metrics_require_the_operator_role(client):
    assert client.get("/v1/ops/metrics").status_code == 403
    assert client.get("/v1/ops/metrics", headers=OPERATOR).status_code == 200


def test_metrics_report_cost_per_1000_sessions(client):
    client.post("/v1/sessions/s3/messages", json={"message": "where is ORD-5001"}, headers=SHOPPER)
    body = client.get("/v1/ops/metrics", headers=OPERATOR).json()
    assert body["sessions"] == 1 and body["cost_per_1000_sessions_usd"] > 0
    assert body["tools"]["get_order_status"]["calls"] == 1


def test_openapi_documents_every_route(client):
    spec = client.get("/openapi.json").json()
    for path in ("/v1/sessions/{session_id}/messages", "/v1/orders", "/v1/orders/{order_id}",
                 "/v1/policy/returns", "/v1/ops/metrics", "/v1/sessions/{session_id}/history"):
        assert path in spec["paths"]
        assert "summary" in next(iter(spec["paths"][path].values()))
